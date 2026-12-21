"""Authoritative General Ledger financial reporting service.

Produces Profit & Loss, Balance Sheet, Trial Balance, Direct-Method Cash Flow,
General Ledger, and Customer/Supplier Receivable & Payable reports (including
Ageing and Statements) without fabricating balancing entries or mutating data.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import cast, func

from app.models import (
    ChartAccountType,
    ChartOfAccount,
    Customer,
    CustomerPayment,
    Expense,
    FinancialAccount,
    FinancialAccountType,
    Item,
    JournalEntry,
    JournalEntryLine,
    PaymentAllocation,
    Purchase,
    ReferenceType,
    ReturnDocument,
    Sale,
    SaleItem,
    Supplier,
    SupplierPayment,
    db,
)
from app.models.base import MONEY_PRECISION
from app.services.accounting_service import AccountingService, ZERO
from app.services.uom_service import money
from app.utils.validators import overdue_info, parse_date_value, parse_int


def _is_sales_income_account(account: ChartOfAccount) -> bool:
    code = (account.account_code or "").strip()
    name = (account.account_name or "").lower()
    return code.startswith("40") or "sales" in name


def _is_other_expense_account(account: ChartOfAccount) -> bool:
    code = (account.account_code or "").strip()
    name = (account.account_name or "").lower()
    return (
        code.startswith(("7", "8", "9"))
        or "other expense" in name
        or "non-operating" in name
        or "interest expense" in name
        or "loss" in name
    )


def _is_investing_account(account: ChartOfAccount) -> bool:
    code = (account.account_code or "").strip()
    name = (account.account_name or "").lower()
    return account.account_type == ChartAccountType.ASSET and (
        code.startswith("15")
        or any(word in name for word in ("fixed asset", "equipment", "machinery", "vehicle", "property", "building"))
    )


def _is_financing_account(account: ChartOfAccount) -> bool:
    code = (account.account_code or "").strip()
    name = (account.account_name or "").lower()
    if account.account_type == ChartAccountType.EQUITY:
        return True
    if account.account_type == ChartAccountType.LIABILITY and (
        code.startswith(("21", "25")) or any(word in name for word in ("loan", "debt", "borrowing"))
    ):
        return True
    return False


def _cash_bank_chart_ids() -> set[int]:
    ids = {
        fa.chart_account_id
        for fa in FinancialAccount.query.filter(
            FinancialAccount.account_type.in_([FinancialAccountType.CASH, FinancialAccountType.BANK])
        ).all()
    }
    for acc in ChartOfAccount.query.filter(ChartOfAccount.account_code.in_(["1000", "1010"])).all():
        ids.add(acc.id)
    return ids


def _unallocated_advances_as_of(kind: str, as_of: date | None = None) -> tuple[Decimal, dict[int, Decimal]]:
    """Compute exact unallocated payment advances per party as of a date."""
    payment_model = CustomerPayment if kind == "customer" else SupplierPayment
    party_field = "customer_id" if kind == "customer" else "supplier_id"
    invoice_field = "sale_id" if kind == "customer" else "purchase_id"
    alloc_fk = (
        PaymentAllocation.customer_payment_id
        if kind == "customer"
        else PaymentAllocation.supplier_payment_id
    )

    payments_query = payment_model.query
    if as_of is not None:
        payments_query = payments_query.filter(func.date(payment_model.payment_date) <= as_of)

    per_party: dict[int, Decimal] = defaultdict(lambda: ZERO)
    for payment in payments_query.all():
        # Skip payments cancelled on or before as_of.
        if payment.cancelled_at is not None:
            if as_of is None or payment.cancelled_at.date() <= as_of:
                continue
        alloc_query = db.session.query(func.coalesce(func.sum(PaymentAllocation.amount), 0)).filter(
            alloc_fk == payment.id
        )
        if as_of is not None:
            alloc_query = alloc_query.filter(func.date(PaymentAllocation.created_at) <= as_of)
        allocated = money(alloc_query.scalar() or ZERO)
        if payment.source_journal_id is None and getattr(payment, invoice_field):
            allocated = money(payment.amount)
        unallocated = money(money(payment.amount) - allocated)
        if unallocated > ZERO:
            pid = getattr(payment, party_field)
            per_party[pid] = money(per_party[pid] + unallocated)

    total = money(sum(per_party.values(), ZERO))
    return total, dict(per_party)


class FinancialReportService:
    # ------------------------------------------------------------------
    # 1. Profit & Loss Statement
    # ------------------------------------------------------------------
    @staticmethod
    def profit_and_loss(date_from: date | None = None, date_to: date | None = None) -> dict:
        line_query = (
            db.session.query(
                ChartOfAccount.id,
                ChartOfAccount.account_code,
                ChartOfAccount.account_name,
                ChartOfAccount.account_type,
                func.coalesce(func.sum(JournalEntryLine.debit_amount), 0).label("debit"),
                func.coalesce(func.sum(JournalEntryLine.credit_amount), 0).label("credit"),
            )
            .join(JournalEntryLine, JournalEntryLine.account_id == ChartOfAccount.id)
            .join(JournalEntry, JournalEntry.id == JournalEntryLine.journal_entry_id)
            .filter(
                ChartOfAccount.account_type.in_(
                    [ChartAccountType.INCOME, ChartAccountType.COGS, ChartAccountType.EXPENSE]
                )
            )
        )
        if date_from is not None:
            line_query = line_query.filter(JournalEntry.entry_date >= date_from)
        if date_to is not None:
            line_query = line_query.filter(JournalEntry.entry_date <= date_to)

        grouped = (
            line_query.group_by(
                ChartOfAccount.id,
                ChartOfAccount.account_code,
                ChartOfAccount.account_name,
                ChartOfAccount.account_type,
            )
            .order_by(ChartOfAccount.account_code.asc())
            .all()
        )

        # Legacy unposted records fallback (never double-counted with posted journals)
        legacy_sales_q = db.session.query(func.coalesce(func.sum(Sale.total_amount), 0)).filter(
            Sale.sale_status == "completed", ~Sale.journal_entries.any()
        )
        legacy_cogs_q = (
            db.session.query(
                cast(
                    func.coalesce(func.sum(func.round(SaleItem.quantity * SaleItem.unit_cost_snapshot, 2)), 0),
                    MONEY_PRECISION,
                )
            )
            .join(Sale, Sale.id == SaleItem.sale_id)
            .filter(Sale.sale_status == "completed", ~Sale.journal_entries.any())
        )
        legacy_exp_q = db.session.query(func.coalesce(func.sum(Expense.amount), 0)).filter(
            ~Expense.journal_entries.any(), Expense.status == "posted"
        )
        for boundary, lower in ((date_from, True), (date_to, False)):
            if boundary is not None:
                sale_day = func.date(Sale.sale_date)
                legacy_sales_q = legacy_sales_q.filter(sale_day >= boundary if lower else sale_day <= boundary)
                legacy_cogs_q = legacy_cogs_q.filter(sale_day >= boundary if lower else sale_day <= boundary)
                legacy_exp_q = legacy_exp_q.filter(
                    Expense.expense_date >= boundary if lower else Expense.expense_date <= boundary
                )

        net_sales = money(legacy_sales_q.scalar() or ZERO)
        other_income = ZERO
        total_cogs = money(legacy_cogs_q.scalar() or ZERO)
        operating_expenses = money(legacy_exp_q.scalar() or ZERO)
        other_expenses = ZERO

        sales_accounts = []
        other_income_accounts = []
        cogs_accounts = []
        operating_expense_accounts = []
        other_expense_accounts = []

        for row in grouped:
            account_stub = ChartOfAccount(
                id=row.id,
                account_code=row.account_code,
                account_name=row.account_name,
                account_type=row.account_type,
            )
            debit = money(row.debit)
            credit = money(row.credit)
            if row.account_type == ChartAccountType.INCOME:
                net_amt = money(credit - debit)
                item = {
                    "account_id": row.id,
                    "account_code": row.account_code,
                    "account_name": row.account_name,
                    "amount": str(net_amt),
                }
                if _is_sales_income_account(account_stub):
                    net_sales = money(net_sales + net_amt)
                    if net_amt != ZERO:
                        sales_accounts.append(item)
                else:
                    other_income = money(other_income + net_amt)
                    if net_amt != ZERO:
                        other_income_accounts.append(item)
            elif row.account_type == ChartAccountType.COGS:
                net_amt = money(debit - credit)
                total_cogs = money(total_cogs + net_amt)
                if net_amt != ZERO:
                    cogs_accounts.append(
                        {
                            "account_id": row.id,
                            "account_code": row.account_code,
                            "account_name": row.account_name,
                            "amount": str(net_amt),
                        }
                    )
            elif row.account_type == ChartAccountType.EXPENSE:
                net_amt = money(debit - credit)
                item = {
                    "account_id": row.id,
                    "account_code": row.account_code,
                    "account_name": row.account_name,
                    "amount": str(net_amt),
                }
                if _is_other_expense_account(account_stub):
                    other_expenses = money(other_expenses + net_amt)
                    if net_amt != ZERO:
                        other_expense_accounts.append(item)
                else:
                    operating_expenses = money(operating_expenses + net_amt)
                    if net_amt != ZERO:
                        operating_expense_accounts.append(item)

        # Compute actual Sales Returns (posted in period) and Sales Discounts (on completed non-voided sales in period)
        # without double-counting against GL net_sales (which already reflects discounts & returns).
        sales_returns = ZERO
        for doc in ReturnDocument.query.filter_by(kind="sales").all():
            if doc.journal_id:
                j = db.session.get(JournalEntry, doc.journal_id)
                if j and (date_from is None or j.entry_date >= date_from) and (date_to is None or j.entry_date <= date_to):
                    sales_returns = money(sales_returns + money(doc.amount))
            if doc.reversal_id:
                rj = db.session.get(JournalEntry, doc.reversal_id)
                if rj and (date_from is None or rj.entry_date >= date_from) and (date_to is None or rj.entry_date <= date_to):
                    sales_returns = money(sales_returns - money(doc.amount))

        sales_discounts = ZERO
        completed_sales = Sale.query.filter(
            Sale.sale_status == "completed", Sale.discount_amount > 0
        ).all()
        for sale in completed_sales:
            # Use effective accounting posting date if posted, else sale_date.
            eff_date = sale.sale_date.date()
            if sale.journal_entries:
                non_rev = [j for j in sale.journal_entries if j.reversed_entry_id is None]
                if non_rev:
                    eff_date = sorted(non_rev, key=lambda x: x.id)[-1].entry_date
            if (date_from is None or eff_date >= date_from) and (date_to is None or eff_date <= date_to):
                sales_discounts = money(sales_discounts + money(sale.discount_amount))

        sales_returns_and_discounts = money(sales_returns + sales_discounts)
        gross_sales = money(net_sales + sales_returns_and_discounts)
        gross_profit = money(net_sales - total_cogs)
        net_other = money(other_income - other_expenses)
        net_profit = money(gross_profit - operating_expenses + net_other)
        total_revenue = money(net_sales + other_income)
        total_expenses = money(operating_expenses + other_expenses)

        return {
            "date_from": date_from.isoformat() if date_from else None,
            "date_to": date_to.isoformat() if date_to else None,
            "gross_sales": str(gross_sales),
            "sales_returns": str(sales_returns),
            "sales_discounts": str(sales_discounts),
            "sales_returns_and_discounts": str(sales_returns_and_discounts),
            "net_sales": str(net_sales),
            "total_revenue": str(total_revenue),
            "total_cogs": str(total_cogs),
            "gross_profit": str(gross_profit),
            "operating_expenses": str(operating_expenses),
            "other_income": str(other_income),
            "other_expenses": str(other_expenses),
            "net_other": str(net_other),
            "total_expenses": str(total_expenses),
            "net_profit": str(net_profit),
            "breakdown": {
                "sales_accounts": sales_accounts,
                "cogs_accounts": cogs_accounts,
                "operating_expense_accounts": operating_expense_accounts,
                "other_income_accounts": other_income_accounts,
                "other_expense_accounts": other_expense_accounts,
            },
        }

    # ------------------------------------------------------------------
    # 2. Balance Sheet (as of selected date)
    # ------------------------------------------------------------------
    @staticmethod
    def balance_sheet(as_of: date | None = None) -> dict:
        cutoff = as_of or date.today()
        cash_ids = _cash_bank_chart_ids()

        rows = (
            db.session.query(
                ChartOfAccount.id,
                ChartOfAccount.account_code,
                ChartOfAccount.account_name,
                ChartOfAccount.account_type,
                func.coalesce(func.sum(JournalEntryLine.debit_amount), 0).label("debit"),
                func.coalesce(func.sum(JournalEntryLine.credit_amount), 0).label("credit"),
            )
            .join(JournalEntryLine, JournalEntryLine.account_id == ChartOfAccount.id)
            .join(JournalEntry, JournalEntry.id == JournalEntryLine.journal_entry_id)
            .filter(JournalEntry.entry_date <= cutoff)
            .group_by(
                ChartOfAccount.id,
                ChartOfAccount.account_code,
                ChartOfAccount.account_name,
                ChartOfAccount.account_type,
            )
            .order_by(ChartOfAccount.account_code.asc())
            .all()
        )

        cash_and_bank = ZERO
        ar_net_gl = ZERO
        inventory_gl = ZERO
        other_assets = ZERO

        ap_net_gl = ZERO
        other_liabilities = ZERO

        owner_capital = ZERO
        opening_balance_equity = ZERO
        retained_earnings = ZERO
        owner_drawings = ZERO
        other_equity = ZERO

        cum_income = ZERO
        cum_cogs = ZERO
        cum_expenses = ZERO

        cash_accounts_detail = []
        other_assets_detail = []
        other_liabilities_detail = []
        equity_detail = []

        for row in rows:
            dr = money(row.debit)
            cr = money(row.credit)
            dr_net = money(dr - cr)
            cr_net = money(cr - dr)
            code = (row.account_code or "").strip()

            if row.account_type == ChartAccountType.ASSET:
                if row.id in cash_ids:
                    cash_and_bank = money(cash_and_bank + dr_net)
                    if dr_net != ZERO:
                        cash_accounts_detail.append(
                            {
                                "account_id": row.id,
                                "account_code": code,
                                "account_name": row.account_name,
                                "balance": str(dr_net),
                            }
                        )
                elif code == "1100":
                    ar_net_gl = money(ar_net_gl + dr_net)
                elif code == "1200":
                    inventory_gl = money(inventory_gl + dr_net)
                else:
                    other_assets = money(other_assets + dr_net)
                    if dr_net != ZERO:
                        other_assets_detail.append(
                            {
                                "account_id": row.id,
                                "account_code": code,
                                "account_name": row.account_name,
                                "balance": str(dr_net),
                            }
                        )
            elif row.account_type == ChartAccountType.LIABILITY:
                if code == "2000":
                    ap_net_gl = money(ap_net_gl + cr_net)
                else:
                    other_liabilities = money(other_liabilities + cr_net)
                    if cr_net != ZERO:
                        other_liabilities_detail.append(
                            {
                                "account_id": row.id,
                                "account_code": code,
                                "account_name": row.account_name,
                                "balance": str(cr_net),
                            }
                        )
            elif row.account_type == ChartAccountType.EQUITY:
                if code == "3100":
                    retained_earnings = money(retained_earnings + cr_net)
                elif code == "3200" or "drawing" in (row.account_name or "").lower():
                    # Drawings reduce equity (debit-normal contra-equity).
                    owner_drawings = money(owner_drawings + dr_net)
                elif code == "3300":
                    opening_balance_equity = money(opening_balance_equity + cr_net)
                    owner_capital = money(owner_capital + cr_net)
                elif code == "3000":
                    owner_capital = money(owner_capital + cr_net)
                else:
                    other_equity = money(other_equity + cr_net)
                    owner_capital = money(owner_capital + cr_net)
                if cr_net != ZERO:
                    equity_detail.append(
                        {
                            "account_id": row.id,
                            "account_code": code,
                            "account_name": row.account_name,
                            "balance": str(cr_net),
                        }
                    )
            elif row.account_type == ChartAccountType.INCOME:
                cum_income = money(cum_income + cr_net)
            elif row.account_type == ChartAccountType.COGS:
                cum_cogs = money(cum_cogs + dr_net)
            elif row.account_type == ChartAccountType.EXPENSE:
                cum_expenses = money(cum_expenses + dr_net)

        # Gross up Customer Advances (Liability) & Supplier Advances (Asset) symmetrically
        # against AR (1100) and AP (2000) without creating artificial balancing entries.
        customer_advances, _ = _unallocated_advances_as_of("customer", cutoff)
        supplier_advances, _ = _unallocated_advances_as_of("supplier", cutoff)

        customer_receivables = money(ar_net_gl + customer_advances)
        supplier_payables = money(ap_net_gl + supplier_advances)

        current_period_profit_loss = money(cum_income - cum_cogs - cum_expenses)

        total_assets = money(
            cash_and_bank + customer_receivables + inventory_gl + supplier_advances + other_assets
        )
        total_liabilities = money(supplier_payables + customer_advances + other_liabilities)
        total_equity = money(
            owner_capital + retained_earnings + current_period_profit_loss - owner_drawings
        )
        liabilities_and_equity = money(total_liabilities + total_equity)
        difference = money(total_assets - liabilities_and_equity)

        # Subledger inventory check (current live stock when as_of >= today)
        subledger_inventory = money(
            sum((money(item.stock_quantity * item.average_cost) for item in Item.query.all()), ZERO)
        )
        reconciliation_notes = []
        if cutoff >= date.today() and subledger_inventory != inventory_gl:
            reconciliation_notes.append(
                f"Inventory GL ({inventory_gl}) differs from item stock valuation ({subledger_inventory}) by {money(inventory_gl - subledger_inventory)}."
            )
        unposted_fa = [
            fa
            for fa in FinancialAccount.query.all()
            if fa.opening_journal_id is None and money(fa.opening_balance) != ZERO
        ]
        if unposted_fa:
            reconciliation_notes.append(
                f"{len(unposted_fa)} Cash/Bank account(s) have historical opening balances not posted in the General Ledger."
            )

        return {
            "as_of": cutoff.isoformat(),
            "assets": {
                "cash_and_bank": str(cash_and_bank),
                "customer_receivables": str(customer_receivables),
                "inventory_value": str(inventory_gl),
                "supplier_advances": str(supplier_advances),
                "other_assets": str(other_assets),
                "total_assets": str(total_assets),
                "details": {
                    "cash_accounts": cash_accounts_detail,
                    "other_assets": other_assets_detail,
                },
            },
            "liabilities": {
                "supplier_payables": str(supplier_payables),
                "customer_advances": str(customer_advances),
                "other_liabilities": str(other_liabilities),
                "total_liabilities": str(total_liabilities),
                "details": {
                    "other_liabilities": other_liabilities_detail,
                },
            },
            "equity": {
                "owner_capital": str(owner_capital),
                "opening_balance_equity": str(opening_balance_equity),
                "retained_earnings": str(retained_earnings),
                "current_period_profit_loss": str(current_period_profit_loss),
                "owner_drawings": str(owner_drawings),
                "total_equity": str(total_equity),
                "details": equity_detail,
            },
            "liabilities_and_equity": str(liabilities_and_equity),
            "difference": str(difference),
            "is_balanced": difference == ZERO,
            "inventory_reconciliation": {
                "gl_inventory_value": str(inventory_gl),
                "subledger_inventory_value": str(subledger_inventory),
                "difference": str(money(inventory_gl - subledger_inventory)),
            },
            "reconciliation_notes": reconciliation_notes,
        }

    # ------------------------------------------------------------------
    # 3. Trial Balance
    # ------------------------------------------------------------------
    @staticmethod
    def trial_balance(
        date_from: date | None = None,
        date_to: date | None = None,
        include_zero: bool = False,
    ) -> dict:
        accounts = ChartOfAccount.query.order_by(ChartOfAccount.account_code.asc()).all()

        opening_map: dict[int, Decimal] = defaultdict(lambda: ZERO)
        if date_from is not None:
            open_rows = (
                db.session.query(
                    JournalEntryLine.account_id,
                    func.coalesce(func.sum(JournalEntryLine.debit_amount - JournalEntryLine.credit_amount), 0),
                )
                .join(JournalEntry, JournalEntry.id == JournalEntryLine.journal_entry_id)
                .filter(JournalEntry.entry_date < date_from)
                .group_by(JournalEntryLine.account_id)
                .all()
            )
            for acc_id, net in open_rows:
                opening_map[acc_id] = money(net)

        period_q = db.session.query(
            JournalEntryLine.account_id,
            func.coalesce(func.sum(JournalEntryLine.debit_amount), 0),
            func.coalesce(func.sum(JournalEntryLine.credit_amount), 0),
        ).join(JournalEntry, JournalEntry.id == JournalEntryLine.journal_entry_id)
        if date_from is not None:
            period_q = period_q.filter(JournalEntry.entry_date >= date_from)
        if date_to is not None:
            period_q = period_q.filter(JournalEntry.entry_date <= date_to)
        period_map = {
            acc_id: (money(dr), money(cr))
            for acc_id, dr, cr in period_q.group_by(JournalEntryLine.account_id).all()
        }

        rows = []
        tot_open_dr = ZERO
        tot_open_cr = ZERO
        tot_per_dr = ZERO
        tot_per_cr = ZERO
        tot_close_dr = ZERO
        tot_close_cr = ZERO

        for acc in accounts:
            opening_net = opening_map.get(acc.id, ZERO)
            per_dr, per_cr = period_map.get(acc.id, (ZERO, ZERO))
            closing_net = money(opening_net + per_dr - per_cr)

            if not include_zero and opening_net == ZERO and per_dr == ZERO and per_cr == ZERO and closing_net == ZERO:
                continue

            open_dr = opening_net if opening_net > ZERO else ZERO
            open_cr = -opening_net if opening_net < ZERO else ZERO
            close_dr = closing_net if closing_net > ZERO else ZERO
            close_cr = -closing_net if closing_net < ZERO else ZERO

            tot_open_dr = money(tot_open_dr + open_dr)
            tot_open_cr = money(tot_open_cr + open_cr)
            tot_per_dr = money(tot_per_dr + per_dr)
            tot_per_cr = money(tot_per_cr + per_cr)
            tot_close_dr = money(tot_close_dr + close_dr)
            tot_close_cr = money(tot_close_cr + close_cr)

            rows.append(
                {
                    "account_id": acc.id,
                    "account_code": acc.account_code,
                    "account_name": acc.account_name,
                    "account_type": acc.account_type.value,
                    "opening_balance": str(opening_net),
                    "opening_debit": str(open_dr),
                    "opening_credit": str(open_cr),
                    "period_debit": str(per_dr),
                    "period_credit": str(per_cr),
                    "closing_debit": str(close_dr),
                    "closing_credit": str(close_cr),
                }
            )

        imbalance = money(tot_close_dr - tot_close_cr)
        period_imbalance = money(tot_per_dr - tot_per_cr)

        return {
            "date_from": date_from.isoformat() if date_from else None,
            "date_to": date_to.isoformat() if date_to else None,
            "rows": rows,
            "totals": {
                "opening_debit": str(tot_open_dr),
                "opening_credit": str(tot_open_cr),
                "period_debit": str(tot_per_dr),
                "period_credit": str(tot_per_cr),
                "closing_debit": str(tot_close_dr),
                "closing_credit": str(tot_close_cr),
                "imbalance": str(imbalance),
                "period_imbalance": str(period_imbalance),
                "is_balanced": imbalance == ZERO and period_imbalance == ZERO,
            },
        }

    # ------------------------------------------------------------------
    # 4. Direct-Method Cash Flow Statement
    # ------------------------------------------------------------------
    @staticmethod
    def cash_flow(date_from: date | None = None, date_to: date | None = None) -> dict:
        cash_ids = _cash_bank_chart_ids()

        opening_cash = ZERO
        if date_from is not None and cash_ids:
            opening_cash = money(
                db.session.query(
                    func.coalesce(func.sum(JournalEntryLine.debit_amount - JournalEntryLine.credit_amount), 0)
                )
                .join(JournalEntry, JournalEntry.id == JournalEntryLine.journal_entry_id)
                .filter(
                    JournalEntryLine.account_id.in_(cash_ids),
                    JournalEntry.entry_date < date_from,
                )
                .scalar()
                or ZERO
            )

        entries_q = JournalEntry.query.filter(
            JournalEntry.lines.any(JournalEntryLine.account_id.in_(cash_ids))
        ) if cash_ids else JournalEntry.query.filter(False)
        if date_from is not None:
            entries_q = entries_q.filter(JournalEntry.entry_date >= date_from)
        if date_to is not None:
            entries_q = entries_q.filter(JournalEntry.entry_date <= date_to)
        entries = entries_q.order_by(JournalEntry.entry_date.asc(), JournalEntry.id.asc()).all()

        operating_buckets: dict[str, Decimal] = defaultdict(lambda: ZERO)
        investing_buckets: dict[str, Decimal] = defaultdict(lambda: ZERO)
        financing_buckets: dict[str, Decimal] = defaultdict(lambda: ZERO)

        internal_transfers_count = 0
        internal_transfers_volume = ZERO

        for entry in entries:
            cash_in = ZERO
            cash_out = ZERO
            non_cash_accounts: list[ChartOfAccount] = []
            for line in entry.lines:
                if line.account_id in cash_ids:
                    cash_in = money(cash_in + money(line.debit_amount))
                    cash_out = money(cash_out + money(line.credit_amount))
                elif line.account:
                    non_cash_accounts.append(line.account)

            net_cash = money(cash_in - cash_out)
            if net_cash == ZERO:
                # Internal Cash <-> Bank or Bank <-> Bank transfer (excluded from consolidated flows).
                if cash_in > ZERO:
                    internal_transfers_count += 1
                    internal_transfers_volume = money(internal_transfers_volume + cash_in)
                continue

            op = (entry.operation_type or "").lower()

            # Financing activities
            if op == "owner_investment":
                financing_buckets["Owner investments (capital)"] = money(
                    financing_buckets["Owner investments (capital)"] + net_cash
                )
            elif op == "owner_withdrawal":
                financing_buckets["Owner withdrawals (drawings)"] = money(
                    financing_buckets["Owner withdrawals (drawings)"] + net_cash
                )
            elif op == "opening_balance":
                financing_buckets["Opening Cash/Bank balances posted"] = money(
                    financing_buckets["Opening Cash/Bank balances posted"] + net_cash
                )
            elif entry.reference_type == ReferenceType.SALE or entry.sale_id:
                label = "Cash received from cash sales & returns"
                operating_buckets[label] = money(operating_buckets[label] + net_cash)
            elif entry.reference_type == ReferenceType.CUSTOMER_PAYMENT or entry.customer_payment_id:
                label = "Cash received from customers"
                operating_buckets[label] = money(operating_buckets[label] + net_cash)
            elif entry.reference_type == ReferenceType.PURCHASE or entry.purchase_id:
                label = "Cash paid for inventory purchases & returns"
                operating_buckets[label] = money(operating_buckets[label] + net_cash)
            elif entry.reference_type == ReferenceType.SUPPLIER_PAYMENT or entry.supplier_payment_id:
                label = "Cash paid to suppliers"
                operating_buckets[label] = money(operating_buckets[label] + net_cash)
            elif entry.reference_type == ReferenceType.EXPENSE or entry.expense_id:
                label = "Cash paid for operating expenses"
                operating_buckets[label] = money(operating_buckets[label] + net_cash)
            elif any(_is_investing_account(acc) for acc in non_cash_accounts):
                label = "Fixed assets / investing cash movements"
                investing_buckets[label] = money(investing_buckets[label] + net_cash)
            elif any(_is_financing_account(acc) for acc in non_cash_accounts):
                label = "Equity / debt financing movements"
                financing_buckets[label] = money(financing_buckets[label] + net_cash)
            else:
                label = "Other operating cash movements"
                operating_buckets[label] = money(operating_buckets[label] + net_cash)

        def _format_section(buckets: dict[str, Decimal]) -> tuple[list[dict], Decimal]:
            items = [
                {"label": label, "amount": str(amt)}
                for label, amt in buckets.items()
                if amt != ZERO
            ]
            total = money(sum(buckets.values(), ZERO))
            return items, total

        op_items, op_net = _format_section(operating_buckets)
        inv_items, inv_net = _format_section(investing_buckets)
        fin_items, fin_net = _format_section(financing_buckets)

        net_cash_movement = money(op_net + inv_net + fin_net)
        closing_cash = money(opening_cash + net_cash_movement)

        ledger_q = (
            db.session.query(
                func.coalesce(func.sum(JournalEntryLine.debit_amount - JournalEntryLine.credit_amount), 0)
            )
            .join(JournalEntry, JournalEntry.id == JournalEntryLine.journal_entry_id)
            .filter(JournalEntryLine.account_id.in_(cash_ids))
        ) if cash_ids else None
        if ledger_q is not None and date_to is not None:
            ledger_q = ledger_q.filter(JournalEntry.entry_date <= date_to)
        closing_ledger_cash = money(ledger_q.scalar() or ZERO) if ledger_q is not None else ZERO

        # Per Cash/Bank account closing breakdown from GL
        account_breakdown = []
        for fa in FinancialAccount.query.filter(
            FinancialAccount.account_type.in_([FinancialAccountType.CASH, FinancialAccountType.BANK])
        ).order_by(FinancialAccount.id.asc()).all():
            gl_bal = AccountingService.chart_account_net_balance(fa.chart_account_id, as_of=date_to)
            account_breakdown.append(
                {
                    "id": fa.id,
                    "account_name": fa.account_name,
                    "account_type": fa.account_type.value,
                    "gl_balance": str(gl_bal),
                    "stored_current_balance": str(money(fa.current_balance)),
                    "has_unposted_opening": fa.opening_journal_id is None and money(fa.opening_balance) != ZERO,
                }
            )

        return {
            "date_from": date_from.isoformat() if date_from else None,
            "date_to": date_to.isoformat() if date_to else None,
            "opening_cash": str(opening_cash),
            "operating": {"items": op_items, "net": str(op_net)},
            "investing": {"items": inv_items, "net": str(inv_net)},
            "financing": {"items": fin_items, "net": str(fin_net)},
            "net_cash_movement": str(net_cash_movement),
            "closing_cash": str(closing_cash),
            "cash_ledger_balance": str(closing_ledger_cash),
            "reconciliation_difference": str(money(closing_cash - closing_ledger_cash)),
            "is_reconciled": closing_cash == closing_ledger_cash,
            "internal_transfers_excluded": {
                "count": internal_transfers_count,
                "volume": str(internal_transfers_volume),
            },
            "accounts": account_breakdown,
        }

    # ------------------------------------------------------------------
    # 5. General Ledger Report (Filterable across all or one account)
    # ------------------------------------------------------------------
    @staticmethod
    def general_ledger_report(args) -> tuple[list[dict], dict]:
        date_from = parse_date_value(args["date_from"], "date_from") if args.get("date_from") else None
        date_to = parse_date_value(args["date_to"], "date_to") if args.get("date_to") else None
        if date_from and date_to and date_from > date_to:
            raise ValueError("From date cannot be after To date.")

        account_id = parse_int(args["account_id"], "account_id") if args.get("account_id") else None
        tx_type_filter = (args.get("transaction_type") or "").strip().lower()
        search = (args.get("search") or args.get("q") or "").strip().lower()

        opening_balance = ZERO
        if account_id is not None and date_from is not None:
            opening_balance = money(
                db.session.query(
                    func.coalesce(func.sum(JournalEntryLine.debit_amount - JournalEntryLine.credit_amount), 0)
                )
                .join(JournalEntry, JournalEntry.id == JournalEntryLine.journal_entry_id)
                .filter(
                    JournalEntryLine.account_id == account_id,
                    JournalEntry.entry_date < date_from,
                )
                .scalar()
                or ZERO
            )

        opening_by_account = {}
        if date_from:
            opening_by_account = dict(db.session.query(JournalEntryLine.account_id,
                func.sum(JournalEntryLine.debit_amount - JournalEntryLine.credit_amount)).join(JournalEntry).filter(
                    JournalEntry.entry_date < date_from).group_by(JournalEntryLine.account_id).all())
        if account_id is None:
            opening_balance = money(sum(opening_by_account.values(), ZERO))
        query = (
            db.session.query(JournalEntryLine, JournalEntry, ChartOfAccount)
            .join(JournalEntry, JournalEntry.id == JournalEntryLine.journal_entry_id)
            .join(ChartOfAccount, ChartOfAccount.id == JournalEntryLine.account_id)
        )
        if account_id is not None:
            query = query.filter(JournalEntryLine.account_id == account_id)
        if date_from is not None:
            query = query.filter(JournalEntry.entry_date >= date_from)
        if date_to is not None:
            query = query.filter(JournalEntry.entry_date <= date_to)

        raw = query.order_by(
            JournalEntry.entry_date.asc(),
            JournalEntry.id.asc(),
            JournalEntryLine.id.asc(),
        ).all()

        # Precompute return documents by journal_id / reversal_id for source linking
        return_by_journal = {}
        for doc in ReturnDocument.query.all():
            if doc.journal_id:
                return_by_journal[doc.journal_id] = doc
            if doc.reversal_id:
                return_by_journal[doc.reversal_id] = doc

        running_by_account: dict[int, Decimal] = defaultdict(lambda: ZERO)
        running_by_account.update(opening_by_account)
        if account_id is not None:
            running_by_account[account_id] = opening_balance

        rows = []
        total_debit = ZERO
        total_credit = ZERO

        for line, entry, chart in raw:
            tx_type, tx_label = AccountingService._transaction_type_meta(entry)
            dr = money(line.debit_amount)
            cr = money(line.credit_amount)
            running_by_account[chart.id] = money(running_by_account[chart.id] + dr - cr)

            # Determine reference and source link
            reference = f"JE-{entry.id:05d}"
            source_type = None
            source_id = None
            source_url = None

            ret_doc = return_by_journal.get(entry.id)
            if ret_doc:
                reference = ret_doc.reference
                source_type = "return"
                source_id = ret_doc.id
                source_url = f"/bills/{ret_doc.sale_id}" if ret_doc.sale_id else "/purchases"
            elif entry.sale:
                reference = entry.sale.invoice_number
                source_type = "sale"
                source_id = entry.sale.id
                source_url = f"/bills/{entry.sale.id}"
            elif entry.purchase:
                reference = entry.purchase.invoice_number or f"PUR-{entry.purchase.id}"
                source_type = "purchase"
                source_id = entry.purchase.id
                source_url = "/purchases"
            elif entry.expense:
                reference = entry.expense.reference_number or f"EXP-{entry.expense.id}"
                source_type = "expense"
                source_id = entry.expense.id
                source_url = "/expenses"
            elif entry.customer_payment:
                reference = entry.customer_payment.reference_number or f"CPAY-{entry.customer_payment.id}"
                source_type = "customer_payment"
                source_id = entry.customer_payment.id
                source_url = f"/accounts/general-ledger/{entry.customer_payment.customer_id}?type=customer"
            elif entry.supplier_payment:
                reference = entry.supplier_payment.reference_number or f"SPAY-{entry.supplier_payment.id}"
                source_type = "supplier_payment"
                source_id = entry.supplier_payment.id
                source_url = f"/accounts/general-ledger/{entry.supplier_payment.supplier_id}?type=supplier"

            if tx_type_filter and tx_type != tx_type_filter:
                continue

            desc = entry.description or line.line_description or tx_label
            if search:
                haystack = f"{entry.entry_date} {reference} {desc} {chart.account_code} {chart.account_name} {tx_label} {dr} {cr}".lower()
                if search not in haystack:
                    continue

            total_debit = money(total_debit + dr)
            total_credit = money(total_credit + cr)

            rows.append(
                {
                    "id": line.id,
                    "journal_entry_id": entry.id,
                    "date": entry.entry_date.isoformat(),
                    "reference": reference,
                    "description": desc,
                    "line_description": line.line_description,
                    "account_id": chart.id,
                    "account_code": chart.account_code,
                    "account_name": chart.account_name,
                    "transaction_type": tx_type,
                    "transaction_type_label": tx_label,
                    "debit": str(dr),
                    "credit": str(cr),
                    "running_balance": str(running_by_account[chart.id]),
                    "reversed_entry_id": entry.reversed_entry_id,
                    "source_type": source_type,
                    "source_id": source_id,
                    "source_url": source_url,
                }
            )

        # Latest first for listing display while preserving true chronological running balances.
        rows.reverse()

        closing_balance = (
            str(running_by_account[account_id])
            if account_id is not None
            else str(money(sum(running_by_account.values(), ZERO)))
        )

        summary = {
            "records": len(rows),
            "opening_balance": str(opening_balance),
            "total_debit": str(total_debit),
            "total_credit": str(total_credit),
            "closing_balance": closing_balance,
        }
        return rows, summary

    # ------------------------------------------------------------------
    # 6. Customer & Supplier Summary, Ageing & Statements
    # ------------------------------------------------------------------
    @staticmethod
    def party_report(kind: str, as_of: date | None = None, search: str = "") -> dict:
        if kind not in ("customer", "supplier"):
            raise ValueError("kind must be 'customer' or 'supplier'.")

        cutoff = as_of or date.today()
        is_cust = kind == "customer"
        party_model = Customer if is_cust else Supplier
        inv_model = Sale if is_cust else Purchase
        party_fk = inv_model.customer_id if is_cust else inv_model.supplier_id
        status_col = inv_model.sale_status if is_cust else inv_model.purchase_status
        date_col = inv_model.sale_date if is_cust else inv_model.purchase_date
        control_code = "1100" if is_cust else "2000"

        total_advances, advances_by_party = _unallocated_advances_as_of(kind, cutoff)

        # Completed invoices with remaining balance_due
        invoices = (
            inv_model.query.filter(
                status_col == "completed",
                party_fk.isnot(None),
                func.date(date_col) <= cutoff,
            )
            .order_by(inv_model.id.asc())
            .all()
        )
        inv_by_party: dict[int, list] = defaultdict(list)
        for inv in invoices:
            inv_by_party[getattr(inv, "customer_id" if is_cust else "supplier_id")].append(inv)

        # For historical as_of dates (< today), reconstruct unpaid invoice balances as of cutoff
        # by adding back allocations/returns posted strictly after cutoff.
        is_historical = cutoff < date.today()
        alloc_after_by_inv: dict[int, Decimal] = defaultdict(lambda: ZERO)
        returns_after_by_inv: dict[int, Decimal] = defaultdict(lambda: ZERO)
        if is_historical:
            pay_model = CustomerPayment if is_cust else SupplierPayment
            alloc_pay_fk = (
                PaymentAllocation.customer_payment_id
                if is_cust
                else PaymentAllocation.supplier_payment_id
            )
            alloc_inv_fk = PaymentAllocation.sale_id if is_cust else PaymentAllocation.purchase_id
            for inv_id, amt in (
                db.session.query(alloc_inv_fk, func.coalesce(func.sum(PaymentAllocation.amount), 0))
                .join(pay_model, pay_model.id == alloc_pay_fk)
                .filter(
                    alloc_inv_fk.isnot(None),
                    pay_model.cancelled_at.is_(None),
                    func.date(pay_model.payment_date) > cutoff,
                )
                .group_by(alloc_inv_fk)
                .all()
            ):
                alloc_after_by_inv[inv_id] = money(amt)
            for doc in ReturnDocument.query.filter_by(
                kind="sales" if is_cust else "purchases", status="completed"
            ).all():
                if doc.journal_id and doc.due_applied:
                    j = db.session.get(JournalEntry, doc.journal_id)
                    if j and j.entry_date > cutoff:
                        target_id = doc.sale_id if is_cust else doc.purchase_id
                        if target_id:
                            returns_after_by_inv[target_id] = money(
                                returns_after_by_inv[target_id] + money(doc.due_applied)
                            )

        term = (search or "").strip().lower()
        parties = party_model.query.filter_by(is_active=True).order_by(party_model.id.asc()).all()

        rows = []
        tot_opening = ZERO
        tot_outstanding_invoices = ZERO
        tot_advances_filtered = ZERO
        tot_net_balance = ZERO
        all_party_subledger = ZERO
        bucket_totals = {
            "not_yet_due": ZERO,
            "days_1_30": ZERO,
            "days_31_60": ZERO,
            "days_61_90": ZERO,
            "over_90": ZERO,
        }

        all_parties = party_model.query.order_by(party_model.id.asc()).all()
        due_date_invoice_count = 0
        legacy_invoice_date_count = 0
        for party in all_parties:
            name = party.full_name if is_cust else party.supplier_name
            party_invs = inv_by_party.get(party.id, [])
            outstanding_inv = ZERO
            buckets = {
                "not_yet_due": ZERO,
                "days_1_30": ZERO,
                "days_31_60": ZERO,
                "days_61_90": ZERO,
                "over_90": ZERO,
            }
            open_count = 0
            party_overdue_count = 0
            party_max_overdue_days = 0
            for inv in party_invs:
                due = money(
                    money(inv.balance_due)
                    + alloc_after_by_inv.get(inv.id, ZERO)
                    + returns_after_by_inv.get(inv.id, ZERO)
                )
                if due <= ZERO:
                    continue
                open_count += 1
                outstanding_inv = money(outstanding_inv + due)
                inv_day = (inv.sale_date if is_cust else inv.purchase_date).date()
                if inv.due_date is not None:
                    due_date_invoice_count += 1
                    age = (cutoff - inv.due_date).days
                    if age > 0:
                        party_overdue_count += 1
                        party_max_overdue_days = max(party_max_overdue_days, age)
                else:
                    legacy_invoice_date_count += 1
                    age = (cutoff - inv_day).days
                if age <= 0:
                    buckets["not_yet_due"] = money(buckets["not_yet_due"] + due)
                elif age <= 30:
                    buckets["days_1_30"] = money(buckets["days_1_30"] + due)
                elif age <= 60:
                    buckets["days_31_60"] = money(buckets["days_31_60"] + due)
                elif age <= 90:
                    buckets["days_61_90"] = money(buckets["days_61_90"] + due)
                else:
                    buckets["over_90"] = money(buckets["over_90"] + due)

            advance = money(advances_by_party.get(party.id, ZERO))
            opening_bal = money(party.opening_balance)
            if is_historical and not party.legacy_balance_migrated:
                # Only count opening balance if posted on or before cutoff
                open_included = opening_bal
                if party.opening_journal_id:
                    oj = db.session.get(JournalEntry, party.opening_journal_id)
                    if oj and oj.entry_date > cutoff:
                        open_included = ZERO
                net_bal = money(open_included + outstanding_inv - advance)
            else:
                net_bal = money(party.current_balance)

            all_party_subledger = money(all_party_subledger + net_bal)

            if not party.is_active:
                continue
            if term and term not in name.lower() and term not in (party.phone or "").lower():
                continue

            tot_opening = money(tot_opening + opening_bal)
            tot_outstanding_invoices = money(tot_outstanding_invoices + outstanding_inv)
            tot_advances_filtered = money(tot_advances_filtered + advance)
            tot_net_balance = money(tot_net_balance + net_bal)
            for key in bucket_totals:
                bucket_totals[key] = money(bucket_totals[key] + buckets[key])

            rows.append(
                {
                    "id": party.id,
                    "party_name": name,
                    "phone": party.phone,
                    "opening_balance": str(opening_bal),
                    "outstanding_invoices": str(outstanding_inv),
                    "unallocated_advances": str(advance),
                    "net_balance": str(net_bal),
                    "open_invoice_count": open_count,
                    "overdue_invoice_count": party_overdue_count,
                    "max_overdue_days": party_max_overdue_days,
                    "not_yet_due": str(buckets["not_yet_due"]),
                    "days_1_30": str(buckets["days_1_30"]),
                    "days_31_60": str(buckets["days_31_60"]),
                    "days_61_90": str(buckets["days_61_90"]),
                    "over_90": str(buckets["over_90"]),
                }
            )

        # GL Control Account Reconciliation (across all parties)
        control_chart = ChartOfAccount.query.filter_by(account_code=control_code).first()
        gl_net = AccountingService.chart_account_net_balance(control_chart.id, as_of=cutoff) if control_chart else ZERO
        gl_control_balance = gl_net if is_cust else money(-gl_net)
        control_diff = money(all_party_subledger - gl_control_balance)

        if legacy_invoice_date_count == 0:
            ageing_basis = "due_date"
            limitation_note = None
        elif due_date_invoice_count == 0:
            ageing_basis = "invoice_date"
            limitation_note = (
                "Legacy open invoices without stored due dates are aged from invoice posting date "
                "(0 days = Not Yet Due / Current, 1-30, 31-60, 61-90, Over 90 days) without inventing due dates."
            )
        else:
            ageing_basis = "mixed"
            limitation_note = (
                f"{due_date_invoice_count} open invoice(s) use actual due dates; "
                f"{legacy_invoice_date_count} legacy open invoice(s) without due dates use invoice posting dates without inventing due dates."
            )

        return {
            "kind": kind,
            "as_of": cutoff.isoformat(),
            "ageing_basis": ageing_basis,
            "due_date_invoice_count": due_date_invoice_count,
            "legacy_invoice_date_count": legacy_invoice_date_count,
            "due_date_limitation": limitation_note,
            "rows": rows,
            "summary": {
                "records": len(rows),
                "opening_balance": str(tot_opening),
                "outstanding_invoices": str(tot_outstanding_invoices),
                "unallocated_advances": str(tot_advances_filtered),
                "net_balance": str(tot_net_balance),
                "not_yet_due": str(bucket_totals["not_yet_due"]),
                "days_1_30": str(bucket_totals["days_1_30"]),
                "days_31_60": str(bucket_totals["days_31_60"]),
                "days_61_90": str(bucket_totals["days_61_90"]),
                "over_90": str(bucket_totals["over_90"]),
            },
            "reconciliation": {
                "control_account_code": control_code,
                "gl_control_balance": str(gl_control_balance),
                "subledger_balance": str(all_party_subledger),
                "total_unallocated_advances": str(total_advances),
                "difference": str(control_diff),
                "is_reconciled": control_diff == ZERO,
            },
        }

    @staticmethod
    def party_statement(
        kind: str,
        party_id: int,
        date_from: date | None = None,
        date_to: date | None = None,
    ) -> dict:
        if kind not in ("customer", "supplier"):
            raise ValueError("kind must be 'customer' or 'supplier'.")
        is_cust = kind == "customer"
        party_model = Customer if is_cust else Supplier
        party = db.session.get(party_model, party_id)
        if not party:
            raise LookupError(f"{kind.title()} not found.")

        inv_model = Sale if is_cust else Purchase
        pay_model = CustomerPayment if is_cust else SupplierPayment
        party_fk_name = "customer_id" if is_cust else "supplier_id"
        status_field = "sale_status" if is_cust else "purchase_status"

        events: list[tuple[date, int, int, dict]] = []

        # Opening balance entry (chronologically first)
        opening_bal = money(party.opening_balance)
        if opening_bal != ZERO:
            events.append(
                (
                    date.min,
                    0,
                    0,
                    {
                        "date": "Opening",
                        "reference": "OPENING",
                        "description": "Opening Balance",
                        "type": "opening_balance",
                        "debit": opening_bal if is_cust else ZERO,
                        "credit": ZERO if is_cust else opening_bal,
                    },
                )
            )

        # Completed invoices + initial payment at invoice
        from app.services.payment_service import PaymentService

        payments = (
            pay_model.query.filter_by(**{party_fk_name: party.id})
            .order_by(pay_model.payment_date.asc(), pay_model.id.asc())
            .all()
        )
        linked_by_inv = PaymentService.linked_amounts(kind, payments)

        invoices = (
            inv_model.query.filter_by(**{party_fk_name: party.id})
            .filter(getattr(inv_model, status_field) == "completed")
            .order_by(inv_model.id.asc())
            .all()
        )
        for inv in invoices:
            inv_date = (inv.sale_date if is_cust else inv.purchase_date).date()
            inv_ref = inv.invoice_number or f"#{inv.id}"
            total_amt = money(inv.total_amount)
            events.append(
                (
                    inv_date,
                    10,
                    inv.id,
                    {
                        "date": inv_date.isoformat(),
                        "reference": inv_ref,
                        "description": f"{'Sale Invoice' if is_cust else 'Purchase Invoice'} {inv_ref}",
                        "type": "sale" if is_cust else "purchase",
                        "debit": total_amt if is_cust else ZERO,
                        "credit": ZERO if is_cust else total_amt,
                    },
                )
            )
            init_paid = money(money(inv.paid_amount) - linked_by_inv.get(inv.id, ZERO))
            if init_paid > ZERO:
                events.append(
                    (
                        inv_date,
                        11,
                        inv.id,
                        {
                            "date": inv_date.isoformat(),
                            "reference": inv_ref,
                            "description": f"Payment at {'Sale' if is_cust else 'Purchase'} {inv_ref}",
                            "type": "invoice_payment",
                            "debit": ZERO if is_cust else init_paid,
                            "credit": init_paid if is_cust else ZERO,
                        },
                    )
                )

        # Returns applied to outstanding balance
        for doc in ReturnDocument.query.filter_by(kind="sales" if is_cust else "purchases").all():
            if doc.snapshot.get("party_id") != party.id or not doc.due_applied:
                continue
            due_app = money(doc.due_applied)
            if doc.journal_id:
                j = db.session.get(JournalEntry, doc.journal_id)
                jdate = j.entry_date if j else date.today()
                events.append(
                    (
                        jdate,
                        15,
                        doc.id,
                        {
                            "date": jdate.isoformat(),
                            "reference": doc.reference,
                            "description": f"Return {doc.reference}",
                            "type": "return",
                            "debit": ZERO if is_cust else due_app,
                            "credit": due_app if is_cust else ZERO,
                        },
                    )
                )
            if doc.reversal_id:
                rj = db.session.get(JournalEntry, doc.reversal_id)
                rdate = rj.entry_date if rj else date.today()
                events.append(
                    (
                        rdate,
                        16,
                        doc.id,
                        {
                            "date": rdate.isoformat(),
                            "reference": doc.reference,
                            "description": f"Cancelled Return {doc.reference}",
                            "type": "return_reversal",
                            "debit": due_app if is_cust else ZERO,
                            "credit": ZERO if is_cust else due_app,
                        },
                    )
                )

        # Payments & payment reversals
        for payment in payments:
            pdate = payment.payment_date.date()
            pref = payment.reference_number or f"{'CPAY' if is_cust else 'SPAY'}-{payment.id}"
            amt = money(payment.amount)
            events.append(
                (
                    pdate,
                    20,
                    payment.id,
                    {
                        "date": pdate.isoformat(),
                        "reference": pref,
                        "description": f"{'Payment Received' if is_cust else 'Payment Made'} ({payment.account.account_name if payment.account else ''})",
                        "type": f"{kind}_payment",
                        "debit": ZERO if is_cust else amt,
                        "credit": amt if is_cust else ZERO,
                    },
                )
            )
            if payment.cancelled_at:
                cdate = payment.cancelled_at.date()
                events.append(
                    (
                        cdate,
                        21,
                        payment.id,
                        {
                            "date": cdate.isoformat(),
                            "reference": pref,
                            "description": f"Payment Reversal: {payment.cancellation_reason or ''}",
                            "type": f"{kind}_payment_reversal",
                            "debit": amt if is_cust else ZERO,
                            "credit": ZERO if is_cust else amt,
                        },
                    )
                )

        events.sort(key=lambda item: (item[0], item[1], item[2]))

        period_opening = ZERO
        statement_rows = []
        running = ZERO
        period_debit = ZERO
        period_credit = ZERO

        for ev_date, _seq, _sid, data in events:
            dr = data["debit"]
            cr = data["credit"]
            delta = money(dr - cr) if is_cust else money(cr - dr)

            if date_from is not None and ev_date != date.min and ev_date < date_from:
                period_opening = money(period_opening + delta)
                running = period_opening
                continue
            if date_from is not None and ev_date == date.min:
                period_opening = money(period_opening + delta)
                running = period_opening
                continue
            if date_to is not None and ev_date != date.min and ev_date > date_to:
                continue

            running = money(running + delta)
            period_debit = money(period_debit + dr)
            period_credit = money(period_credit + cr)
            statement_rows.append(
                {
                    "date": data["date"],
                    "reference": data["reference"],
                    "description": data["description"],
                    "type": data["type"],
                    "debit": str(dr),
                    "credit": str(cr),
                    "balance": str(running),
                }
            )

        _, adv_map = _unallocated_advances_as_of(kind, date_to)
        unallocated_advance = money(adv_map.get(party.id, ZERO))
        open_invoices = [
            {
                "id": inv.id,
                "invoice_number": inv.invoice_number or f"#{inv.id}",
                "date": (inv.sale_date if is_cust else inv.purchase_date).date().isoformat(),
                **overdue_info(inv.due_date, inv.balance_due, is_completed=True, as_of=date_to),
                "total_amount": str(money(inv.total_amount)),
                "paid_amount": str(money(inv.paid_amount)),
                "balance_due": str(money(inv.balance_due)),
                "payment_status": inv.payment_status.value,
            }
            for inv in invoices
            if money(inv.balance_due) > ZERO
        ]

        return {
            "kind": kind,
            "party": {
                "id": party.id,
                "name": party.full_name if is_cust else party.supplier_name,
                "phone": party.phone,
                "email": party.email,
                "opening_balance": str(opening_bal),
                "current_balance": str(money(party.current_balance)),
                "unallocated_advances": str(unallocated_advance),
            },
            "date_from": date_from.isoformat() if date_from else None,
            "date_to": date_to.isoformat() if date_to else None,
            "period_opening_balance": str(period_opening),
            "period_debit": str(period_debit),
            "period_credit": str(period_credit),
            "closing_balance": str(running),
            "entries": statement_rows,
            "open_invoices": open_invoices,
        }

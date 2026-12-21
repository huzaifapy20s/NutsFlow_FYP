from datetime import date, timedelta
from decimal import Decimal as D
from unittest.mock import patch
import unittest

from flask_jwt_extended import create_access_token

from app.models import (
    AccountingCommand,
    AccountingPeriod,
    ChartAccountType,
    ChartOfAccount,
    Customer,
    FinancialAccount,
    FinancialAccountType,
    JournalEntry,
    JournalEntryLine,
    Purchase,
    Sale,
    Supplier,
    db,
)
from app.services.accounting_service import AccountingService
from app.services.expense_service import ExpenseService
from app.services.payment_service import PaymentService
from app.services.purchase_service import PurchaseService
from app.services.report_service import ReportService
from app.services.sale_service import SaleService
import test_uom


class AccountingFoundationTests(unittest.TestCase):
    config_class = test_uom.TestConfig
    setUp = test_uom.CommerceTests.setUp
    tearDown = test_uom.CommerceTests.tearDown
    purchase = test_uom.CommerceTests.purchase
    sale = test_uom.CommerceTests.sale
    assert_balanced = test_uom.CommerceTests.assert_balanced

    def headers(self, role="admin"):
        token = create_access_token(
            identity=str(self.user_id), additional_claims={"role": role}
        )
        return {"Authorization": f"Bearer {token}"}

    def create_bank(self, code="1010", name="Bank Account", opening="0.00"):
        chart = ChartOfAccount(
            account_code=code,
            account_name=name,
            account_type=ChartAccountType.ASSET,
            is_active=True,
        )
        db.session.add(chart)
        db.session.flush()
        bank = FinancialAccount(
            account_name=name,
            account_type=FinancialAccountType.BANK,
            chart_account_id=chart.id,
            opening_balance=D(opening),
            current_balance=D(opening),
        )
        db.session.add(bank)
        db.session.flush()
        if D(opening) > 0:
            AccountingService.create_opening_balance_entry(
                entity_type="financial_account",
                entity=bank,
                amount=D(opening),
                entry_date=date.today(),
                created_by_id=self.user_id,
            )
        db.session.commit()
        return bank

    def reconcile_cash_fixture(self):
        """Post opening balance GL entry for setUp's Cash fixture so full reconciliation is clean."""
        AccountingService.post_opening_balance(
            {
                "entity_type": "financial_account",
                "entity_id": self.cash.id,
                "amount": str(self.cash.opening_balance),
                "confirm_legacy_unposted": True,
            },
            self.user_id,
        )

    def test_manual_journal_rejects_auto_offset_unbalanced_and_precision_errors(self):
        client = self.app.test_client()
        expense_acc = ChartOfAccount.query.filter_by(account_code="6000").one()
        capital = ChartOfAccount.query.filter_by(account_code="3000").one()

        # Legacy single-sided payload must be rejected (no automatic Capital/Retained Earnings offset).
        before_count = JournalEntry.query.count()
        resp = client.post(
            "/api/accounts/general-journal-entry",
            headers=self.headers(),
            json={
                "ledger_type": "chart",
                "account_id": expense_acc.id,
                "side": "debit",
                "amount": "100.00",
                "description": "Single sided attempt",
            },
        )
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(JournalEntry.query.count(), before_count)
        self.assertEqual(AccountingService.chart_account_net_balance(capital.id), D("0.00"))

        # Unbalanced multi-line entry rejected.
        resp = client.post(
            "/api/accounts/general-journal-entry",
            headers=self.headers(),
            json={
                "description": "Unbalanced entry",
                "lines": [
                    {"account_id": expense_acc.id, "debit_amount": "100.00", "credit_amount": "0.00"},
                    {"account_id": capital.id, "debit_amount": "0.00", "credit_amount": "99.99"},
                ],
            },
        )
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(JournalEntry.query.count(), before_count)

        # Excessive decimal precision (>2 decimals) rejected without silent rounding.
        resp = client.post(
            "/api/accounts/general-journal-entry",
            headers=self.headers(),
            json={
                "description": "Precision error",
                "debit_account_id": expense_acc.id,
                "credit_account_id": capital.id,
                "amount": "10.125",
            },
        )
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(JournalEntry.query.count(), before_count)

        # Valid explicit balanced manual adjustment succeeds and updates GL accurately.
        accrued = ChartOfAccount(
            account_code="2200",
            account_name="Accrued Expenses",
            account_type=ChartAccountType.LIABILITY,
            is_active=True,
        )
        db.session.add(accrued)
        db.session.commit()

        resp = client.post(
            "/api/accounts/general-journal-entry",
            headers=self.headers(),
            json={
                "request_key": "adj-accrual-1",
                "operation_type": "adjustment",
                "description": "Month-end utility accrual",
                "debit_account_id": expense_acc.id,
                "credit_account_id": accrued.id,
                "amount": "250.50",
            },
        )
        self.assertEqual(resp.status_code, 201, resp.get_json())
        self.assertEqual(AccountingService.chart_account_net_balance(expense_acc.id), D("250.50"))
        self.assertEqual(AccountingService.chart_account_net_balance(accrued.id), D("-250.50"))
        self.assertEqual(D(ReportService.get_profit_loss_report()["total_expenses"]), D("250.50"))
        self.assert_balanced()

        # Idempotent replay with same request_key posts only once.
        count_after = JournalEntry.query.count()
        replay = client.post(
            "/api/accounts/general-journal-entry",
            headers=self.headers(),
            json={
                "request_key": "adj-accrual-1",
                "operation_type": "adjustment",
                "description": "Month-end utility accrual",
                "debit_account_id": expense_acc.id,
                "credit_account_id": accrued.id,
                "amount": "250.50",
            },
        )
        self.assertEqual(replay.status_code, 201)
        self.assertEqual(replay.get_json()["data"]["id"], resp.get_json()["data"]["id"])
        self.assertEqual(JournalEntry.query.count(), count_after)

    def test_manual_journal_blocks_ar_ap_bypass_and_requires_explicit_cash_bank(self):
        client = self.app.test_client()
        ar = ChartOfAccount.query.filter_by(account_code="1100").one()
        ap = ChartOfAccount.query.filter_by(account_code="2000").one()
        expense_acc = ChartOfAccount.query.filter_by(account_code="6000").one()

        # Cannot bypass customer/supplier settlement controls via AR/AP or party ledger_type.
        for payload in (
            {"ledger_type": "customer", "entity_id": self.customer.id, "side": "debit", "amount": "50", "description": "bypass"},
            {"ledger_type": "supplier", "entity_id": self.supplier.id, "side": "credit", "amount": "50", "description": "bypass"},
            {"debit_account_id": ar.id, "credit_account_id": expense_acc.id, "amount": "50", "description": "ar bypass"},
            {"debit_account_id": expense_acc.id, "credit_account_id": ap.id, "amount": "50", "description": "ap bypass"},
        ):
            resp = client.post("/api/accounts/general-journal-entry", headers=self.headers(), json=payload)
            self.assertEqual(resp.status_code, 400, payload)

        # Posting to Cash chart account without explicit financial_account_id is rejected.
        resp = client.post(
            "/api/accounts/general-journal-entry",
            headers=self.headers(),
            json={
                "description": "Missing explicit cash account",
                "debit_account_id": expense_acc.id,
                "credit_account_id": self.cash.chart_account_id,
                "amount": "50.00",
            },
        )
        self.assertEqual(resp.status_code, 400)

        # Insufficient balance on Cash credit is strictly rejected (NEVER clamped to 0!).
        self.cash.current_balance = D("40.00")
        db.session.commit()
        resp = client.post(
            "/api/accounts/general-journal-entry",
            headers=self.headers(),
            json={
                "description": "Overdraw attempt",
                "lines": [
                    {"account_id": expense_acc.id, "debit_amount": "100.00", "credit_amount": "0.00"},
                    {
                        "account_id": self.cash.chart_account_id,
                        "debit_amount": "0.00",
                        "credit_amount": "100.00",
                        "financial_account_id": self.cash.id,
                    },
                ],
            },
        )
        self.assertEqual(resp.status_code, 400)
        db.session.expire_all()
        self.assertEqual(db.session.get(FinancialAccount, self.cash.id).current_balance, D("40.00"))
        self.assertEqual(JournalEntry.query.count(), 0)

    def test_opening_balance_preservation_and_no_duplicate_posting(self):
        client = self.app.test_client()
        self.reconcile_cash_fixture()

        # 1. Create financial account with opening balance via API -> posts GL opening entry.
        bank_chart = ChartOfAccount(
            account_code="1010",
            account_name="HBL Main",
            account_type=ChartAccountType.ASSET,
            is_active=True,
        )
        db.session.add(bank_chart)
        db.session.commit()

        fa_resp = client.post(
            "/api/accounts/financial-accounts",
            headers=self.headers(),
            json={
                "account_name": "HBL Main",
                "account_type": "bank",
                "chart_account_id": bank_chart.id,
                "opening_balance": "5000.00",
            },
        )
        self.assertEqual(fa_resp.status_code, 201, fa_resp.get_json())
        fa_data = fa_resp.get_json()["data"]
        self.assertIsNotNone(fa_data["opening_journal_id"])
        self.assertEqual(AccountingService.chart_account_net_balance(bank_chart.id), D("5000.00"))

        # Duplicate opening balance posting is rejected.
        dup_resp = client.post(
            "/api/accounts/opening-balances",
            headers=self.headers(),
            json={"entity_type": "financial_account", "entity_id": fa_data["id"], "amount": "5000.00"},
        )
        self.assertEqual(dup_resp.status_code, 400)

        # 2. Create customer with opening balance -> GL 1100 posted; payments & sales do NOT overwrite opening_balance!
        cust_resp = client.post(
            "/api/customers",
            headers=self.headers(),
            json={
                "full_name": "Ali Traders",
                "phone": "03001234567",
                "email": "ali@example.com",
                "address": "Lahore",
                "opening_balance": "1500.00",
            },
        )
        self.assertEqual(cust_resp.status_code, 201, cust_resp.get_json())
        cust_id = cust_resp.get_json()["data"]["id"]
        customer = db.session.get(Customer, cust_id)
        self.assertEqual(customer.opening_balance, D("1500.00"))
        self.assertEqual(customer.current_balance, D("1500.00"))
        self.assertIsNotNone(customer.opening_journal_id)
        # No bogus FinancialAccount created for customer!
        self.assertIsNone(
            FinancialAccount.query.filter(FinancialAccount.account_name.like(f"Customer {cust_id}:%")).first()
        )

        # Create supplier with opening balance -> GL 2000 posted.
        supp_resp = client.post(
            "/api/suppliers",
            headers=self.headers(),
            json={
                "supplier_name": "Khyber Dry Fruits",
                "opening_balance": "2000.00",
            },
        )
        self.assertEqual(supp_resp.status_code, 201, supp_resp.get_json())
        supp_id = supp_resp.get_json()["data"]["id"]
        supplier = db.session.get(Supplier, supp_id)
        self.assertEqual(supplier.opening_balance, D("2000.00"))
        self.assertEqual(supplier.current_balance, D("2000.00"))
        self.assertIsNotNone(supplier.opening_journal_id)

        # Credit purchase + credit sale + customer payment + supplier payment must NOT overwrite opening_balance!
        purchase = self.purchase(supplier_id=supp_id)
        sale = self.sale(customer_id=cust_id)

        PaymentService.create(
            "customer",
            {
                "request_key": "cust-pay-opening-test",
                "customer_id": cust_id,
                "account_id": self.cash.id,
                "payment_date": date.today().isoformat(),
                "amount": "500.00",
                "allocations": [{"invoice_id": sale["id"], "amount": "300.00"}],
                "allow_advance": True,
            },
            self.user_id,
        )
        PaymentService.create(
            "supplier",
            {
                "request_key": "supp-pay-opening-test",
                "supplier_id": supp_id,
                "account_id": self.cash.id,
                "payment_date": date.today().isoformat(),
                "amount": "1000.00",
                "allocations": [{"invoice_id": purchase["id"], "amount": "1000.00"}],
            },
            self.user_id,
        )

        db.session.expire_all()
        customer = db.session.get(Customer, cust_id)
        supplier = db.session.get(Supplier, supp_id)
        self.assertEqual(customer.opening_balance, D("1500.00"))
        self.assertEqual(customer.current_balance, D("1300.00"))
        self.assertEqual(supplier.opening_balance, D("2000.00"))
        self.assertEqual(supplier.current_balance, D("91000.00"))

        # Editing customer/supplier opening_balance via PUT is rejected; editing metadata with unchanged opening_balance succeeds.
        bad_put = client.put(
            f"/api/customers/{cust_id}",
            headers=self.headers(),
            json={"full_name": "Ali Traders", "opening_balance": "999.00"},
        )
        self.assertEqual(bad_put.status_code, 400)
        ok_put = client.put(
            f"/api/customers/{cust_id}",
            headers=self.headers(),
            json={"full_name": "Ali Traders Updated", "opening_balance": "1500.00"},
        )
        self.assertEqual(ok_put.status_code, 200)

        # Customer & Supplier ledgers match current_balance & preserve opening_balance.
        cust_ledger = client.get(f"/api/accounts/customer-ledger/{cust_id}", headers=self.headers()).get_json()["data"]
        self.assertEqual(D(cust_ledger["account"]["opening_balance"]), D("1500.00"))
        self.assertEqual(D(cust_ledger["account"]["current_balance"]), D("1300.00"))
        self.assertEqual(D(cust_ledger["closing_balance"]), D("1300.00"))

        supp_ledger = client.get(f"/api/accounts/supplier-ledger/{supp_id}", headers=self.headers()).get_json()["data"]
        self.assertEqual(D(supp_ledger["account"]["opening_balance"]), D("2000.00"))
        self.assertEqual(D(supp_ledger["account"]["current_balance"]), D("91000.00"))
        self.assertEqual(D(supp_ledger["closing_balance"]), D("91000.00"))

        # Full ledger reconciliation passes with zero discrepancies!
        report = client.get("/api/accounts/reconciliation", headers=self.headers()).get_json()["data"]
        self.assertTrue(report["is_reconciled"], report["discrepancies"])
        self.assertEqual(report["discrepancy_count"], 0)
        self.assert_balanced()

        # Dashboard summary receivables/payables match account summary & GL.
        dashboard = ReportService.get_dashboard_summary()
        acc_summary = client.get("/api/accounts/summary", headers=self.headers()).get_json()["data"]
        self.assertEqual(D(dashboard["total_receivables"]), D(acc_summary["receivables"]))
        self.assertEqual(D(dashboard["total_payables"]), D(acc_summary["payables"]))
        self.assertEqual(D(dashboard["total_receivables"]), D("1300.00"))
        self.assertEqual(D(dashboard["total_payables"]), D("91000.00"))

    def test_cash_bank_and_bank_to_bank_transfers_have_zero_profit_impact(self):
        client = self.app.test_client()
        self.reconcile_cash_fixture()
        bank_a = self.create_bank("1010", "Bank A", "1000.00")
        bank_b = self.create_bank("1020", "Bank B", "500.00")

        profit_before = ReportService.get_profit_loss_report()
        cash_before = self.cash.current_balance

        # Cash -> Bank A
        r1 = client.post(
            "/api/accounts/transfers",
            headers=self.headers(),
            json={
                "request_key": "tr-1",
                "from_account_id": self.cash.id,
                "to_account_id": bank_a.id,
                "amount": "2500.00",
                "description": "Cash deposit to Bank A",
            },
        )
        self.assertEqual(r1.status_code, 201, r1.get_json())

        # Bank A -> Bank B
        r2 = client.post(
            "/api/accounts/transfers",
            headers=self.headers(),
            json={
                "request_key": "tr-2",
                "from_account_id": bank_a.id,
                "to_account_id": bank_b.id,
                "amount": "1500.00",
                "description": "Inter-bank transfer",
            },
        )
        self.assertEqual(r2.status_code, 201, r2.get_json())

        # Bank B -> Cash
        r3 = client.post(
            "/api/accounts/transfers",
            headers=self.headers(),
            json={
                "request_key": "tr-3",
                "from_account_id": bank_b.id,
                "to_account_id": self.cash.id,
                "amount": "400.00",
                "description": "Cash withdrawal for register",
            },
        )
        self.assertEqual(r3.status_code, 201, r3.get_json())

        db.session.expire_all()
        self.assertEqual(db.session.get(FinancialAccount, self.cash.id).current_balance, cash_before - D("2100.00"))
        self.assertEqual(db.session.get(FinancialAccount, bank_a.id).current_balance, D("2000.00"))
        self.assertEqual(db.session.get(FinancialAccount, bank_b.id).current_balance, D("1600.00"))

        # Zero profit impact!
        self.assertEqual(ReportService.get_profit_loss_report(), profit_before)
        self.assertTrue(AccountingService.reconcile_ledger()["is_reconciled"])
        self.assert_balanced()

        # Insufficient balance transfer rejected atomically (no clamping).
        bad = client.post(
            "/api/accounts/transfers",
            headers=self.headers(),
            json={
                "from_account_id": bank_b.id,
                "to_account_id": bank_a.id,
                "amount": "5000.00",
            },
        )
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(db.session.get(FinancialAccount, bank_b.id).current_balance, D("1600.00"))
        self.assertEqual(db.session.get(FinancialAccount, bank_a.id).current_balance, D("2000.00"))

        # Same-account transfer rejected.
        same = client.post(
            "/api/accounts/transfers",
            headers=self.headers(),
            json={"from_account_id": bank_a.id, "to_account_id": bank_a.id, "amount": "10.00"},
        )
        self.assertEqual(same.status_code, 400)

    def test_owner_investment_and_withdrawal_do_not_affect_revenue_or_expenses(self):
        client = self.app.test_client()
        self.reconcile_cash_fixture()
        bank = self.create_bank("1010", "Owner Bank", "100.00")

        profit_before = ReportService.get_profit_loss_report()

        # Owner investment -> increases Cash/Bank & Capital (3000), NOT Sales Revenue.
        inv = client.post(
            "/api/accounts/owner-investment",
            headers=self.headers(),
            json={
                "request_key": "owner-inv-1",
                "account_id": bank.id,
                "amount": "50000.00",
                "description": "Capital injection",
            },
        )
        self.assertEqual(inv.status_code, 201, inv.get_json())
        self.assertEqual(db.session.get(FinancialAccount, bank.id).current_balance, D("50100.00"))
        self.assertEqual(ReportService.get_profit_loss_report(), profit_before)

        # Owner investment cannot credit a Sales Revenue account.
        revenue = ChartOfAccount.query.filter_by(account_code="4000").one()
        bad_inv = client.post(
            "/api/accounts/owner-investment",
            headers=self.headers(),
            json={"account_id": bank.id, "equity_account_id": revenue.id, "amount": "100.00"},
        )
        self.assertEqual(bad_inv.status_code, 400)

        # Owner withdrawal -> debits Owner Drawings (3200 Equity), NOT Operating Expenses.
        wd = client.post(
            "/api/accounts/owner-withdrawal",
            headers=self.headers(),
            json={
                "request_key": "owner-wd-1",
                "account_id": bank.id,
                "amount": "10000.00",
                "description": "Personal drawings",
            },
        )
        self.assertEqual(wd.status_code, 201, wd.get_json())
        self.assertEqual(db.session.get(FinancialAccount, bank.id).current_balance, D("40100.00"))
        self.assertEqual(ReportService.get_profit_loss_report(), profit_before)

        # Owner withdrawal cannot debit an Expense account and rejects insufficient funds.
        expense_acc = ChartOfAccount.query.filter_by(account_code="6000").one()
        bad_wd_acc = client.post(
            "/api/accounts/owner-withdrawal",
            headers=self.headers(),
            json={"account_id": bank.id, "equity_account_id": expense_acc.id, "amount": "100.00"},
        )
        self.assertEqual(bad_wd_acc.status_code, 400)

        bad_wd_funds = client.post(
            "/api/accounts/owner-withdrawal",
            headers=self.headers(),
            json={"account_id": bank.id, "amount": "99999.00"},
        )
        self.assertEqual(bad_wd_funds.status_code, 400)
        self.assertEqual(db.session.get(FinancialAccount, bank.id).current_balance, D("40100.00"))

        self.assertTrue(AccountingService.reconcile_ledger()["is_reconciled"])
        self.assert_balanced()

    def test_linked_reversals_preserve_original_and_prevent_double_reversal(self):
        client = self.app.test_client()
        self.reconcile_cash_fixture()
        bank = self.create_bank("1010", "Bank Rev", "500.00")

        transfer = client.post(
            "/api/accounts/transfers",
            headers=self.headers(),
            json={
                "request_key": "rev-tr-1",
                "from_account_id": self.cash.id,
                "to_account_id": bank.id,
                "amount": "300.00",
                "description": "Accidental transfer",
            },
        ).get_json()["data"]
        entry_id = transfer["id"]
        self.assertEqual(db.session.get(FinancialAccount, bank.id).current_balance, D("800.00"))

        # Reverse the transfer.
        rev = client.post(
            f"/api/accounts/journal-entries/{entry_id}/reverse",
            headers=self.headers(),
            json={"request_key": "rev-action-1", "reason": "Wrong destination account"},
        )
        self.assertEqual(rev.status_code, 201, rev.get_json())
        rev_data = rev.get_json()["data"]
        self.assertEqual(rev_data["reversed_entry_id"], entry_id)
        self.assertIsNotNone(db.session.get(JournalEntry, entry_id))
        self.assertEqual(db.session.get(FinancialAccount, bank.id).current_balance, D("500.00"))

        # Second reversal of same entry is rejected.
        dup_rev = client.post(
            f"/api/accounts/journal-entries/{entry_id}/reverse",
            headers=self.headers(),
            json={"request_key": "rev-action-2", "reason": "Double reverse attempt"},
        )
        self.assertEqual(dup_rev.status_code, 400)

        # Reversing a reversal entry is rejected.
        rev_of_rev = client.post(
            f"/api/accounts/journal-entries/{rev_data['id']}/reverse",
            headers=self.headers(),
            json={"reason": "Reverse reversal"},
        )
        self.assertEqual(rev_of_rev.status_code, 400)

        # Module-managed journal entry (Purchase) cannot be directly reversed via generic reversal.
        purchase = self.purchase()
        purchase_entry = JournalEntry.query.filter_by(purchase_id=purchase["id"]).one()
        mod_rev = client.post(
            f"/api/accounts/journal-entries/{purchase_entry.id}/reverse",
            headers=self.headers(),
            json={"reason": "Direct module reversal bypass"},
        )
        self.assertEqual(mod_rev.status_code, 400)

        self.assertTrue(AccountingService.reconcile_ledger()["is_reconciled"])
        self.assert_balanced()

    def test_accounting_periods_block_posting_into_closed_periods(self):
        client = self.app.test_client()
        today = date.today()
        period_resp = client.post(
            "/api/accounts/periods",
            headers=self.headers(),
            json={
                "name": "Current Month",
                "start_date": (today - timedelta(days=5)).isoformat(),
                "end_date": today.isoformat(),
                "is_closed": True,
            },
        )
        self.assertEqual(period_resp.status_code, 201, period_resp.get_json())
        period_id = period_resp.get_json()["data"]["id"]

        # Closed period blocks purchases, expenses, owner investment, and transfers dated in that period.
        with self.assertRaisesRegex(ValueError, "closed"):
            self.purchase()

        expense_acc = ChartOfAccount.query.filter_by(account_code="6000").one()
        with self.assertRaisesRegex(ValueError, "closed"):
            ExpenseService.create_expense(
                {
                    "expense_date": today.isoformat(),
                    "expense_category_account_id": expense_acc.id,
                    "paid_from_account_id": self.cash.id,
                    "amount": "50.00",
                    "description": "Blocked expense",
                },
                self.user_id,
            )

        inv_resp = client.post(
            "/api/accounts/owner-investment",
            headers=self.headers(),
            json={"account_id": self.cash.id, "amount": "100.00", "entry_date": today.isoformat()},
        )
        self.assertEqual(inv_resp.status_code, 400)
        self.assertEqual(JournalEntry.query.count(), 0)

        # Reopen period requires a reason; once provided, postings succeed again.
        reopen_missing = client.post(f"/api/accounts/periods/{period_id}/reopen", headers=self.headers(), json={})
        self.assertEqual(reopen_missing.status_code, 400)
        reopen = client.post(
            f"/api/accounts/periods/{period_id}/reopen",
            headers=self.headers(),
            json={"reason": "Authorized reopen for accounting adjustment"},
        )
        self.assertEqual(reopen.status_code, 200)
        self.purchase()
        self.assertEqual(Purchase.query.count(), 1)
        self.assert_balanced()

    def test_reconciliation_reports_discrepancies_without_mutating_data(self):
        # Set up a deliberate cached mismatch and an unposted legacy opening balance.
        self.cash.current_balance = D("999000.00")
        db.session.commit()

        journal_count_before = JournalEntry.query.count()
        cash_before = self.cash.current_balance

        report = AccountingService.reconcile_ledger()
        self.assertFalse(report["is_reconciled"])
        types = {item["type"] for item in report["discrepancies"]}
        self.assertIn("unposted_financial_opening_balance", types)
        self.assertIn("financial_account_balance_mismatch", types)

        # Read-only guarantee: no journals fabricated and no balances silently modified.
        db.session.expire_all()
        self.assertEqual(JournalEntry.query.count(), journal_count_before)
        self.assertEqual(db.session.get(FinancialAccount, self.cash.id).current_balance, cash_before)

    def test_transaction_rollback_and_staff_permission_enforcement(self):
        client = self.app.test_client()
        bank = self.create_bank("1010", "Bank Rollback", "100.00")

        # Staff users are denied write access to accounting operations and reconciliation.
        for path in (
            "/api/accounts/transfers",
            "/api/accounts/owner-investment",
            "/api/accounts/owner-withdrawal",
            "/api/accounts/opening-balances",
            "/api/accounts/periods",
        ):
            resp = client.post(path, headers=self.headers("staff"), json={})
            self.assertEqual(resp.status_code, 403, path)
        self.assertEqual(
            client.get("/api/accounts/reconciliation", headers=self.headers("staff")).status_code,
            403,
        )

        # Forced posting failure rolls back cash/bank balances and command idempotency cleanly.
        cash_before = self.cash.current_balance
        bank_before = bank.current_balance
        cmd_before = AccountingCommand.query.count()
        with patch.object(AccountingService, "create_journal_entry", side_effect=RuntimeError("db failure")):
            with self.assertRaises(RuntimeError):
                AccountingService.post_cash_bank_transfer(
                    {
                        "request_key": "rollback-tr-1",
                        "from_account_id": self.cash.id,
                        "to_account_id": bank.id,
                        "amount": "500.00",
                    },
                    self.user_id,
                )
        db.session.expire_all()
        self.assertEqual(db.session.get(FinancialAccount, self.cash.id).current_balance, cash_before)
        self.assertEqual(db.session.get(FinancialAccount, bank.id).current_balance, bank_before)
        self.assertEqual(AccountingCommand.query.count(), cmd_before)

    def test_accounts_ui_overview_advances_financial_crud_and_transactions_api(self):
        client = self.app.test_client()
        self.reconcile_cash_fixture()

        # 1. Auto-create dedicated chart account when creating a new Bank account with opening balance.
        create_fa = client.post(
            "/api/accounts/financial-accounts",
            headers=self.headers(),
            json={
                "account_name": "Meezan Bank",
                "account_type": "bank",
                "bank_name": "Meezan",
                "account_number": "PK12-001",
                "opening_balance": "10000.00",
                "auto_create_chart_account": True,
            },
        )
        self.assertEqual(create_fa.status_code, 201, create_fa.get_json())
        bank_id = create_fa.get_json()["data"]["id"]

        # Permitted metadata edit succeeds; direct current_balance or opening_balance edit is rejected.
        ok_edit = client.put(
            f"/api/accounts/financial-accounts/{bank_id}",
            headers=self.headers(),
            json={"account_name": "Meezan Shop Bank", "bank_name": "Meezan Bank Ltd", "is_active": True},
        )
        self.assertEqual(ok_edit.status_code, 200, ok_edit.get_json())
        self.assertEqual(ok_edit.get_json()["data"]["account_name"], "Meezan Shop Bank")

        bad_bal_edit = client.put(
            f"/api/accounts/financial-accounts/{bank_id}",
            headers=self.headers(),
            json={"current_balance": "999999.00"},
        )
        self.assertEqual(bad_bal_edit.status_code, 400)
        bad_open_edit = client.put(
            f"/api/accounts/financial-accounts/{bank_id}",
            headers=self.headers(),
            json={"opening_balance": "500.00"},
        )
        self.assertEqual(bad_open_edit.status_code, 400)

        # No permanent DELETE endpoint for financial accounts.
        del_resp = client.delete(f"/api/accounts/financial-accounts/{bank_id}", headers=self.headers())
        self.assertEqual(del_resp.status_code, 405)

        # 2. Record customer advance, supplier advance, transfer, and owner equity ops.
        PaymentService.create(
            "customer",
            {
                "request_key": "ui-cust-adv",
                "customer_id": self.customer.id,
                "account_id": self.cash.id,
                "payment_date": date.today().isoformat(),
                "amount": "350.00",
                "allow_advance": True,
            },
            self.user_id,
        )
        PaymentService.create(
            "supplier",
            {
                "request_key": "ui-supp-adv",
                "supplier_id": self.supplier.id,
                "account_id": bank_id,
                "payment_date": date.today().isoformat(),
                "amount": "450.00",
                "allow_advance": True,
            },
            self.user_id,
        )
        tr = client.post(
            "/api/accounts/transfers",
            headers=self.headers(),
            json={
                "request_key": "ui-tr-1",
                "from_account_id": self.cash.id,
                "to_account_id": bank_id,
                "amount": "1000.00",
                "description": "Evening bank deposit",
            },
        ).get_json()["data"]

        # 3. Accounts summary returns separated Cash, Bank, Receivables, Payables, and Advances.
        summary = client.get("/api/accounts/summary", headers=self.headers()).get_json()["data"]
        self.assertEqual(D(summary["cash_balance"]), D("999350.00"))
        self.assertEqual(D(summary["bank_balance"]), D("10550.00"))
        self.assertEqual(D(summary["customer_advances"]), D("350.00"))
        self.assertEqual(D(summary["supplier_advances"]), D("450.00"))

        # Customer & Supplier listing include advance_balance separately.
        cust_rows = client.get("/api/customers", headers=self.headers()).get_json()["data"]
        self.assertEqual(D(cust_rows[0]["advance_balance"]), D("350.00"))
        supp_rows = client.get("/api/suppliers", headers=self.headers()).get_json()["data"]
        self.assertEqual(D(supp_rows[0]["advance_balance"]), D("450.00"))

        # 4. Transactions API supports filtering, pagination (<= 10 per page), detail & audit, and reversal.
        tx_list = client.get(
            "/api/accounts/transactions",
            query_string={"transaction_type": "cash_transfer", "account_id": bank_id, "per_page": 100},
            headers=self.headers(),
        ).get_json()
        self.assertEqual(tx_list["pagination"]["per_page"], 10)
        self.assertEqual(len(tx_list["data"]), 1)
        self.assertEqual(tx_list["data"][0]["id"], tr["id"])
        self.assertTrue(tx_list["data"][0]["can_reverse"])

        detail = client.get(
            f"/api/accounts/journal-entries/{tr['id']}", headers=self.headers()
        ).get_json()["data"]
        self.assertEqual(detail["status"], "posted")
        self.assertEqual(len(detail["lines"]), 2)
        self.assertEqual(len(detail["audit"]), 1)

        # Reverse via existing endpoint and confirm audit trail updates while original stays preserved.
        rev = client.post(
            f"/api/accounts/journal-entries/{tr['id']}/reverse",
            headers=self.headers(),
            json={"request_key": "ui-rev-1", "reason": "Wrong deposit bank"},
        )
        self.assertEqual(rev.status_code, 201)
        detail_after = client.get(
            f"/api/accounts/journal-entries/{tr['id']}", headers=self.headers()
        ).get_json()["data"]
        self.assertEqual(detail_after["status"], "reversed")
        self.assertFalse(detail_after["can_reverse"])
        self.assertEqual(len(detail_after["audit"]), 2)
        self.assertTrue(AccountingService.reconcile_ledger()["is_reconciled"])
        self.assert_balanced()


if __name__ == "__main__":
    unittest.main()

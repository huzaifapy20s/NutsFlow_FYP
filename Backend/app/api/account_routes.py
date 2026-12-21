from __future__ import annotations

from datetime import date, datetime, time
from decimal import Decimal

from flask import Blueprint, make_response, request
from flask_jwt_extended import get_jwt, get_jwt_identity, jwt_required, verify_jwt_in_request
from sqlalchemy.exc import IntegrityError

from app.auth.decorators import role_required
from app.models import (
    ChartAccountType,
    ChartOfAccount,
    Customer,
    FinancialAccount,
    FinancialAccountType,
    JournalEntry,
    JournalEntryLine,
    Purchase,
    ReferenceType,
    Sale,
    Supplier,
    db,
)
from app.services.accounting_service import (
    AccountingService,
    SYSTEM_ACCOUNT_CODES,
    strict_money,
)
from app.services.listing_service import account_summary, listing_response
from app.services.transaction_service import acquire_commerce_lock
from app.utils.api_response import error_response, success_response
from app.utils.pagination import ledger_response, paginate_records
from app.utils.validators import parse_int

account_bp = Blueprint("account_bp", __name__)

_MONEY_ZERO = Decimal("0.00")


@account_bp.get("/summary")
@jwt_required()
def get_account_summary():
    return success_response(account_summary())


def _money(value) -> Decimal:
    if value is None:
        return _MONEY_ZERO
    return Decimal(str(value)).quantize(Decimal("0.01"))


def _manual_line_tag(entity_type: str, entity_id: int) -> str:
    return f"manual_gje:{entity_type}:{entity_id}"


def _as_sort_datetime(value) -> datetime:
    if isinstance(value, datetime):
        return value.replace(tzinfo=None)
    if isinstance(value, date):
        return datetime.combine(value, time.min)
    return datetime.min


def _display_date(value) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


def _ledger_sort_value(primary_value, fallback_value=None) -> datetime:
    return _as_sort_datetime(primary_value or fallback_value)


def _append_ledger_row(
    rows: list[dict],
    *,
    sort_at,
    sequence: int,
    source_id: int | None,
    date_value,
    description: str,
    reference_type: str,
    reference_id: int | None,
    debit,
    credit,
) -> None:
    rows.append(
        {
            "sort_key": (_as_sort_datetime(sort_at), int(sequence), int(source_id or 0)),
            "date": _display_date(date_value),
            "description": description,
            "reference_type": reference_type,
            "reference_id": reference_id,
            "debit": str(_money(debit)),
            "credit": str(_money(credit)),
        }
    )


def _cors_preflight_response():
    response = make_response("", 204)
    origin = request.headers.get("Origin")
    if origin:
        response.headers["Access-Control-Allow-Origin"] = origin
        response.headers["Vary"] = "Origin"
    else:
        response.headers["Access-Control-Allow-Origin"] = "*"
    response.headers["Access-Control-Allow-Credentials"] = "true"
    response.headers["Access-Control-Allow-Headers"] = "Authorization, Content-Type"
    response.headers["Access-Control-Allow-Methods"] = "POST, OPTIONS"
    return response


def _execute_accounting(action, *args, message: str = "Accounting operation completed.", status: int = 200):
    try:
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            raise ValueError("Expected a JSON object.")
        result = action(*args, payload, int(get_jwt_identity()))
        return success_response(result, message, status)
    except PermissionError as exc:
        return error_response(str(exc), 403)
    except (TypeError, ValueError) as exc:
        return error_response(str(exc), 400)
    except LookupError as exc:
        return error_response(str(exc), 404)
    except IntegrityError:
        db.session.rollback()
        return error_response(
            "Concurrent or duplicate accounting request. Retry with the same request_key.",
            409,
        )
    except Exception:
        db.session.rollback()
        return error_response("Accounting operation failed; no changes were saved.", 500)


@account_bp.get("/chart-of-accounts")
@jwt_required()
def list_chart_of_accounts():
    if request.args.get("lookup") != "true":
        return listing_response("chart")
    accounts = ChartOfAccount.query.order_by(ChartOfAccount.account_code.asc()).all()
    return success_response(
        [
            {
                "id": account.id,
                "account_code": account.account_code,
                "account_name": account.account_name,
                "account_type": account.account_type.value,
                "parent_account_id": account.parent_account_id,
                "is_active": account.is_active,
            }
            for account in accounts
        ],
        "Chart of accounts fetched successfully.",
    )


@account_bp.post("/chart-of-accounts")
@jwt_required()
@role_required("admin")
def create_chart_of_account():
    try:
        payload = request.get_json() or {}
        account = ChartOfAccount(
            account_code=payload["account_code"].strip(),
            account_name=payload["account_name"].strip(),
            account_type=payload["account_type"],
            parent_account_id=payload.get("parent_account_id"),
        )
        db.session.add(account)
        db.session.commit()
        return success_response({"id": account.id}, "Chart account created successfully.", 201)
    except KeyError as exc:
        db.session.rollback()
        return error_response(f"Missing required field: {exc.args[0]}", 400)
    except Exception:
        db.session.rollback()
        return error_response("Failed to create chart account.", 500)


@account_bp.get("/financial-accounts")
@jwt_required()
def list_financial_accounts():
    if request.args.get("lookup") != "true":
        return listing_response("financial")
    accounts = FinancialAccount.query.order_by(FinancialAccount.account_name.asc()).all()
    return success_response(
        [
            {
                "id": account.id,
                "account_name": account.account_name,
                "account_type": account.account_type.value,
                "chart_account_id": account.chart_account_id,
                "account_number": account.account_number,
                "bank_name": account.bank_name,
                "opening_balance": str(account.opening_balance),
                **AccountingService.financial_account_status(account),
                "opening_journal_id": account.opening_journal_id,
                "allow_overdraft": account.allow_overdraft,
                "is_active": account.is_active,
            }
            for account in accounts
        ],
        "Financial accounts fetched successfully.",
    )


@account_bp.post("/financial-accounts")
@jwt_required()
@role_required("admin")
def create_financial_account():
    try:
        acquire_commerce_lock()
        payload = request.get_json() or {}
        account_name = str(payload["account_name"]).strip()
        if not account_name:
            raise ValueError("account_name cannot be empty.")

        account_type = FinancialAccountType(str(payload["account_type"]).strip().lower())
        if payload.get("auto_create_chart_account") and not payload.get("chart_account_id"):
            if account_type not in (FinancialAccountType.CASH, FinancialAccountType.BANK):
                raise ValueError("Auto chart creation is supported for Cash and Bank accounts only.")
            chart_code = AccountingService.next_cash_bank_chart_code(account_type)
            chart_account = ChartOfAccount(
                account_code=chart_code,
                account_name=account_name,
                account_type=ChartAccountType.ASSET,
                is_active=True,
            )
            db.session.add(chart_account)
            db.session.flush()
        else:
            chart_account_id = parse_int(payload["chart_account_id"], "chart_account_id")
            chart_account = db.session.get(ChartOfAccount, chart_account_id)
            if not chart_account or not chart_account.is_active:
                raise LookupError("Selected chart account was not found or is inactive.")
            if (
                chart_account.account_type != ChartAccountType.ASSET
                or chart_account.account_code in SYSTEM_ACCOUNT_CODES.values()
            ):
                raise ValueError(
                    "Financial account must link to a dedicated active Asset chart account, "
                    "separate from control, inventory, and profit accounts."
                )

        opening_balance = strict_money(
            payload.get("opening_balance", 0), "opening_balance", allow_zero=True
        )
        if "current_balance" in payload and payload.get("current_balance") not in (None, ""):
            requested_current = strict_money(
                payload["current_balance"], "current_balance", allow_zero=True
            )
            if requested_current != opening_balance:
                raise ValueError("Initial current_balance must match opening_balance.")

        account = FinancialAccount(
            account_name=account_name,
            account_type=account_type,
            chart_account_id=chart_account.id,
            account_number=payload.get("account_number"),
            bank_name=payload.get("bank_name"),
            opening_balance=opening_balance,
            current_balance=opening_balance,
            allow_overdraft=bool(payload.get("allow_overdraft", False)),
        )
        db.session.add(account)
        db.session.flush()

        if opening_balance > _MONEY_ZERO:
            AccountingService.create_opening_balance_entry(
                entity_type="financial_account",
                entity=account,
                amount=opening_balance,
                entry_date=date.today(),
                created_by_id=int(get_jwt_identity()),
            )

        db.session.commit()
        return success_response(
            {
                "id": account.id,
                "chart_account_id": account.chart_account_id,
                "chart_account_code": chart_account.account_code,
                "opening_balance": str(_money(account.opening_balance)),
                **AccountingService.financial_account_status(account),
                "opening_journal_id": account.opening_journal_id,
            },
            "Financial account created successfully.",
            201,
        )
    except KeyError as exc:
        db.session.rollback()
        return error_response(f"Missing required field: {exc.args[0]}", 400)
    except ValueError as exc:
        db.session.rollback()
        return error_response(str(exc), 400)
    except LookupError as exc:
        db.session.rollback()
        return error_response(str(exc), 404)
    except IntegrityError:
        db.session.rollback()
        return error_response(
            "A financial account with this name or chart account already exists.",
            409,
        )
    except Exception:
        db.session.rollback()
        return error_response("Failed to create financial account.", 500)


@account_bp.route("/general-journal-entry", methods=["POST", "OPTIONS"], strict_slashes=False)
def create_general_journal_entry():
    """Post an explicit balanced manual journal entry (no automatic counter-account selection)."""
    if request.method == "OPTIONS":
        return _cors_preflight_response()

    verify_jwt_in_request()
    if get_jwt().get("role") != "admin":
        return error_response("Only admins can post journal entries.", 403)
    return _execute_accounting(
        AccountingService.post_manual_journal_entry,
        message="General journal entry saved successfully.",
        status=201,
    )


@account_bp.post("/transfers")
@role_required("admin")
def create_cash_bank_transfer():
    return _execute_accounting(
        AccountingService.post_cash_bank_transfer,
        message="Cash/Bank transfer posted successfully.",
        status=201,
    )


@account_bp.post("/owner-investment")
@role_required("admin")
def create_owner_investment():
    return _execute_accounting(
        AccountingService.post_owner_investment,
        message="Owner investment posted successfully.",
        status=201,
    )


@account_bp.post("/owner-withdrawal")
@role_required("admin")
def create_owner_withdrawal():
    return _execute_accounting(
        AccountingService.post_owner_withdrawal,
        message="Owner withdrawal posted successfully.",
        status=201,
    )


@account_bp.post("/opening-balances")
@role_required("admin")
def create_opening_balance():
    return _execute_accounting(
        AccountingService.post_opening_balance,
        message="Opening balance posted successfully.",
        status=201,
    )


@account_bp.get("/financial-accounts/<int:account_id>")
@jwt_required()
def get_financial_account(account_id: int):
    account = db.session.get(FinancialAccount, account_id)
    if not account:
        return error_response("Financial account not found.", 404)
    expected, gl_balance, unposted = AccountingService.financial_account_ledger_balance(account)
    return success_response(
        {
            "id": account.id,
            "account_name": account.account_name,
            "account_type": account.account_type.value,
            "chart_account_id": account.chart_account_id,
            "chart_account_code": account.chart_account.account_code if account.chart_account else None,
            "chart_account_name": account.chart_account.account_name if account.chart_account else None,
            "account_number": account.account_number,
            "bank_name": account.bank_name,
            "opening_balance": str(_money(account.opening_balance)),
            **AccountingService.financial_account_status(account),
            "gl_balance": str(gl_balance),
            "expected_balance": str(expected),
            "has_unposted_opening": unposted,
            "opening_journal_id": account.opening_journal_id,
            "allow_overdraft": account.allow_overdraft,
            "is_active": account.is_active,
        },
        "Financial account fetched successfully.",
    )


@account_bp.put("/financial-accounts/<int:account_id>")
@role_required("admin")
def update_financial_account(account_id: int):
    return _execute_accounting(
        AccountingService.update_financial_account,
        account_id,
        message="Financial account updated successfully.",
        status=200,
    )


@account_bp.get("/transactions")
@jwt_required()
def list_account_transactions():
    try:
        rows, summary = AccountingService.list_transactions(request.args)
        page_rows, pagination, _ = paginate_records(rows)
        return success_response(
            page_rows,
            "Account transactions fetched successfully.",
            pagination=pagination,
            summary=summary,
        )
    except ValueError as exc:
        return error_response(str(exc), 400)


@account_bp.get("/journal-entries/<int:entry_id>")
@jwt_required()
def get_journal_entry_detail(entry_id: int):
    try:
        return success_response(
            AccountingService.get_transaction_detail(entry_id),
            "Transaction details fetched successfully.",
        )
    except LookupError as exc:
        return error_response(str(exc), 404)


@account_bp.post("/journal-entries/<int:entry_id>/reverse")
@role_required("admin")
def reverse_journal_entry(entry_id: int):
    return _execute_accounting(
        AccountingService.reverse_journal_entry,
        entry_id,
        message="Journal entry reversed successfully.",
        status=201,
    )


@account_bp.get("/reconciliation")
@role_required("admin")
def get_ledger_reconciliation():
    try:
        report = AccountingService.reconcile_ledger()
        return success_response(report, "Ledger reconciliation report generated successfully.")
    except Exception:
        return error_response("Failed to generate reconciliation report.", 500)


@account_bp.get("/periods")
@jwt_required()
def list_accounting_periods():
    periods = AccountingService.list_periods()
    if request.args.get("lookup") == "true":
        return success_response(periods, "Accounting periods fetched successfully.")
    status_filter = (request.args.get("status") or "").strip().lower()
    term = (request.args.get("search") or request.args.get("q") or "").strip().lower()
    filtered = []
    for row in periods:
        if status_filter == "closed" and not row["is_closed"]:
            continue
        if status_filter == "open" and row["is_closed"]:
            continue
        if term and term not in f"{row['name']} {row['start_date']} {row['end_date']}".lower():
            continue
        filtered.append(row)
    try:
        page_rows, pagination, _ = paginate_records(filtered)
        return success_response(
            page_rows,
            "Accounting periods fetched successfully.",
            pagination=pagination,
            summary={
                "records": len(filtered),
                "closed_count": sum(1 for r in filtered if r["is_closed"]),
                "open_count": sum(1 for r in filtered if not r["is_closed"]),
            },
        )
    except ValueError as exc:
        return error_response(str(exc), 400)


@account_bp.post("/periods")
@role_required("admin")
def create_accounting_period():
    return _execute_accounting(
        AccountingService.create_period,
        message="Accounting period created successfully.",
        status=201,
    )


@account_bp.post("/periods/<int:period_id>/close")
@role_required("admin")
def close_accounting_period(period_id: int):
    try:
        payload = request.get_json(silent=True) or {}
        result = AccountingService.set_period_closed(
            period_id, True, int(get_jwt_identity()), reason=payload.get("reason")
        )
        return success_response(result, "Accounting period closed successfully.")
    except PermissionError as exc:
        return error_response(str(exc), 403)
    except ValueError as exc:
        return error_response(str(exc), 400)
    except LookupError as exc:
        return error_response(str(exc), 404)


@account_bp.post("/periods/<int:period_id>/reopen")
@role_required("admin")
def reopen_accounting_period(period_id: int):
    try:
        payload = request.get_json(silent=True) or {}
        result = AccountingService.set_period_closed(
            period_id, False, int(get_jwt_identity()), reason=payload.get("reason")
        )
        return success_response(result, "Accounting period reopened successfully.")
    except PermissionError as exc:
        return error_response(str(exc), 403)
    except ValueError as exc:
        return error_response(str(exc), 400)
    except LookupError as exc:
        return error_response(str(exc), 404)


@account_bp.get("/general-ledger/<int:account_id>")
@jwt_required()
def get_general_ledger(account_id: int):
    """General ledger for a Chart of Account (by chart account id)."""
    try:
        account = db.session.get(ChartOfAccount, account_id)
        if not account:
            return error_response("Account not found.", 404)

        ledger_entries = (
            db.session.query(
                JournalEntryLine,
                JournalEntry.entry_date,
                JournalEntry.created_at,
                JournalEntry.id,
                JournalEntry.description,
                JournalEntry.reference_type,
                JournalEntry.reference_id,
            )
            .join(JournalEntry, JournalEntryLine.journal_entry_id == JournalEntry.id)
            .filter(JournalEntryLine.account_id == account_id)
            .order_by(
                JournalEntry.entry_date.asc(),
                JournalEntry.created_at.asc(),
                JournalEntry.id.asc(),
                JournalEntryLine.id.asc(),
            )
            .all()
        )

        ledger_rows = []
        for line, entry_date, created_at, entry_id, description, ref_type, ref_id in ledger_entries:
            _append_ledger_row(
                ledger_rows,
                sort_at=entry_date,
                sequence=entry_id,
                source_id=line.id,
                date_value=entry_date,
                description=description or f"{ref_type.value} #{ref_id}",
                reference_type=ref_type.value,
                reference_id=ref_id,
                debit=line.debit_amount,
                credit=line.credit_amount,
            )

        ledger_rows.sort(key=lambda row: row["sort_key"])

        running_balance = _MONEY_ZERO
        ledger_data = []
        for idx, row in enumerate(ledger_rows):
            debit = _money(row["debit"])
            credit = _money(row["credit"])
            running_balance += debit - credit
            ledger_data.append(
                {
                    "id": f"{row['reference_type']}_{row['reference_id']}_{idx}",
                    "date": row["date"] if row["date"] else "Opening",
                    "description": row["description"],
                    "reference_type": row["reference_type"],
                    "reference_id": row["reference_id"],
                    "debit": str(debit),
                    "credit": str(credit),
                    "balance": str(running_balance),
                }
            )

        financial = FinancialAccount.query.filter_by(chart_account_id=account.id).first()
        posted_opening = db.session.query(db.func.coalesce(db.func.sum(JournalEntryLine.debit_amount - JournalEntryLine.credit_amount), 0)).join(JournalEntry).filter(
            JournalEntryLine.account_id == account.id, JournalEntry.operation_type == "opening_balance").scalar()
        reconciliation = AccountingService.financial_account_status(financial) if financial else {}
        return ledger_response(
            {
                "posted_opening_balance": str(_money(posted_opening)),
                "recorded_opening_balance": str(_money(financial.opening_balance)) if financial else "0.00",
                "reconciliation": reconciliation,
                "account": {
                    "id": account.id,
                    "account_code": account.account_code,
                    "account_name": account.account_name,
                    "account_type": account.account_type.value,
                    "entity_type": "chart",
                },
                "ledger_entries": ledger_data,
            },
            "General ledger fetched successfully.",
        )

    except Exception as e:
        return error_response(f"Failed to fetch general ledger: {str(e)}", 500)


@account_bp.get("/customer-ledger/<int:customer_id>")
@jwt_required()
def get_customer_ledger(customer_id: int):
    """Dedicated ledger for a customer."""
    try:
        from app.models import CustomerPayment, SaleAudit
        from app.services.payment_service import PaymentService
        from app.services.return_service import party_return_effects

        customer = db.session.get(Customer, customer_id)
        if not customer:
            return error_response("Customer not found.", 404)

        audits = SaleAudit.query.order_by(SaleAudit.id).all()
        audited_ids = {a.sale_id for a in audits if a.action in ("created", "corrected", "cancelled")}
        sales = (
            Sale.query.filter_by(customer_id=customer_id)
            .filter(Sale.sale_status == "completed", ~Sale.id.in_(audited_ids))
            .order_by(Sale.sale_date.asc(), Sale.id.asc())
            .all()
        )
        bill_effects = []
        seen = set()

        def due(snapshot):
            return (
                _money(snapshot.get("balance_due", 0))
                if snapshot
                and snapshot.get("customer_id") == customer_id
                and snapshot.get("sale_status") == "completed"
                else _MONEY_ZERO
            )

        for audit in audits:
            if audit.action not in ("created", "corrected", "cancelled"):
                continue
            if audit.sale_id not in seen and audit.action != "created" and due(audit.old_values):
                old = audit.old_values
                bill_effects.append(
                    (
                        audit.sale_id,
                        datetime.fromisoformat(old["sale_date"]),
                        due(old),
                        f"Original bill {old['invoice_number']}",
                    )
                )
            seen.add(audit.sale_id)
            delta = due(audit.new_values) - due(audit.old_values)
            if delta:
                stamp = (
                    datetime.fromisoformat(audit.new_values["sale_date"])
                    if audit.action == "created"
                    else audit.created_at
                )
                bill_effects.append(
                    (
                        audit.sale_id,
                        stamp,
                        delta,
                        f"Bill {audit.new_values['invoice_number']}: {audit.action}",
                    )
                )
        bill_effects.extend(party_return_effects("sales", customer_id))

        payments = (
            CustomerPayment.query.filter_by(customer_id=customer_id)
            .order_by(CustomerPayment.payment_date.asc(), CustomerPayment.id.asc())
            .all()
        )

        payment_totals_by_sale = PaymentService.linked_amounts("customer", payments)
        total_customer_payments = sum(
            (_money(p.amount) for p in payments if not p.cancelled_at), _MONEY_ZERO
        )
        adopted_journals = [p.source_journal_id for p in payments if p.source_journal_id]
        if customer.opening_journal_id:
            adopted_journals.append(customer.opening_journal_id)

        receivable_account = ChartOfAccount.query.filter_by(account_code="1100", is_active=True).first()
        manual_ledger_rows = []
        manual_adjustment_total = _MONEY_ZERO
        if receivable_account:
            manual_query = (
                db.session.query(
                    JournalEntryLine,
                    JournalEntry.entry_date,
                    JournalEntry.created_at,
                    JournalEntry.description,
                    JournalEntry.id,
                )
                .join(JournalEntry, JournalEntryLine.journal_entry_id == JournalEntry.id)
                .filter(
                    JournalEntry.reference_type == ReferenceType.MANUAL,
                    JournalEntryLine.account_id == receivable_account.id,
                    JournalEntryLine.line_description == _manual_line_tag("customer", customer_id),
                )
            )
            if adopted_journals:
                manual_query = manual_query.filter(~JournalEntry.id.in_(adopted_journals))
            manual_ledger_rows = manual_query.order_by(
                JournalEntry.entry_date.asc(), JournalEntry.created_at.asc(), JournalEntry.id.asc()
            ).all()
            for line, _entry_date, _created_at, _description, _entry_id in manual_ledger_rows:
                manual_adjustment_total += _money(line.debit_amount) - _money(line.credit_amount)

        initial_paid_at_sale_by_id: dict[int, Decimal] = {}
        for sale in sales:
            linked_payment_total = payment_totals_by_sale.get(sale.id, _MONEY_ZERO)
            initial_paid_at_sale = _money(sale.paid_amount) - linked_payment_total
            if initial_paid_at_sale < _MONEY_ZERO:
                initial_paid_at_sale = _MONEY_ZERO
            initial_paid_at_sale_by_id[sale.id] = initial_paid_at_sale

        if customer.opening_journal_id is not None or not customer.legacy_balance_migrated:
            opening_row_amount = _money(customer.opening_balance)
        else:
            opening_row_amount = (
                _money(customer.current_balance)
                - manual_adjustment_total
                - sum((effect[2] for effect in bill_effects), _MONEY_ZERO)
            )
            for sale in sales:
                opening_row_amount = (
                    opening_row_amount
                    - _money(sale.total_amount)
                    + initial_paid_at_sale_by_id[sale.id]
                )
            opening_row_amount += total_customer_payments

        ledger_entries = []
        if opening_row_amount != _MONEY_ZERO:
            _append_ledger_row(
                ledger_entries,
                sort_at=datetime.min,
                sequence=0,
                source_id=0,
                date_value=None,
                description="Opening Balance",
                reference_type="opening_balance",
                reference_id=customer.opening_journal_id,
                debit=opening_row_amount if opening_row_amount > _MONEY_ZERO else _MONEY_ZERO,
                credit=-opening_row_amount if opening_row_amount < _MONEY_ZERO else _MONEY_ZERO,
            )

        for sale in sales:
            sort_at = _ledger_sort_value(getattr(sale, "created_at", None), sale.sale_date)
            _append_ledger_row(
                ledger_entries,
                sort_at=sort_at,
                sequence=10,
                source_id=sale.id,
                date_value=sale.sale_date,
                description=f"Sale Invoice #{sale.invoice_number}",
                reference_type="sale",
                reference_id=sale.id,
                debit=_money(sale.total_amount),
                credit=_MONEY_ZERO,
            )

            initial_paid_at_sale = initial_paid_at_sale_by_id.get(sale.id, _MONEY_ZERO)
            if initial_paid_at_sale > _MONEY_ZERO:
                _append_ledger_row(
                    ledger_entries,
                    sort_at=sort_at,
                    sequence=11,
                    source_id=sale.id,
                    date_value=sale.sale_date,
                    description=f"Payment at Sale #{sale.invoice_number}",
                    reference_type="sale_payment",
                    reference_id=sale.id,
                    debit=_MONEY_ZERO,
                    credit=initial_paid_at_sale,
                )

        for sale_id, stamp, delta, description in bill_effects:
            _append_ledger_row(
                ledger_entries,
                sort_at=_ledger_sort_value(stamp, stamp),
                sequence=10,
                source_id=sale_id,
                date_value=stamp,
                description=description,
                reference_type="sale",
                reference_id=sale_id,
                debit=max(delta, _MONEY_ZERO),
                credit=max(-delta, _MONEY_ZERO),
            )

        for payment in payments:
            notes_suffix = f" - {payment.notes}" if getattr(payment, "notes", None) else ""
            _append_ledger_row(
                ledger_entries,
                sort_at=_ledger_sort_value(getattr(payment, "created_at", None), payment.payment_date),
                sequence=20,
                source_id=payment.id,
                date_value=payment.payment_date,
                description=f"Payment Received #{payment.id}{notes_suffix}",
                reference_type="customer_payment",
                reference_id=payment.id,
                debit=_MONEY_ZERO,
                credit=_money(payment.amount),
            )

            if payment.cancelled_at:
                _append_ledger_row(
                    ledger_entries,
                    sort_at=payment.cancelled_at,
                    sequence=21,
                    source_id=payment.id,
                    date_value=payment.cancelled_at,
                    description=f"Payment reversal #{payment.id}: {payment.cancellation_reason}",
                    reference_type="customer_payment_reversal",
                    reference_id=payment.id,
                    debit=_money(payment.amount),
                    credit=_MONEY_ZERO,
                )

        for line, entry_date, created_at, description, entry_id in manual_ledger_rows:
            _append_ledger_row(
                ledger_entries,
                sort_at=_ledger_sort_value(created_at, entry_date),
                sequence=30,
                source_id=entry_id,
                date_value=entry_date,
                description=description or "General journal entry",
                reference_type="general_journal_entry",
                reference_id=entry_id,
                debit=_money(line.debit_amount),
                credit=_money(line.credit_amount),
            )

        ledger_entries.sort(key=lambda x: x["sort_key"])

        running_balance = _MONEY_ZERO
        result_entries = []
        for idx, entry in enumerate(ledger_entries):
            debit = _money(entry["debit"])
            credit = _money(entry["credit"])
            running_balance += debit - credit
            result_entries.append(
                {
                    "id": f"{entry['reference_type']}_{entry['reference_id']}_{idx}",
                    "date": entry["date"] if entry["date"] else "Opening",
                    "description": entry["description"],
                    "reference_type": entry["reference_type"],
                    "reference_id": entry["reference_id"],
                    "debit": str(debit),
                    "credit": str(credit),
                    "balance": str(running_balance),
                }
            )

        return ledger_response(
            {
                "account": {
                    "id": customer.id,
                    "account_name": customer.full_name,
                    "account_type": "asset",
                    "account_code": f"CUST-{customer.id:04d}",
                    "entity_type": "customer",
                    "opening_balance": str(_money(customer.opening_balance)),
                    "current_balance": str(_money(customer.current_balance)),
                    "derived_opening_balance": str(opening_row_amount),
                    "opening_balance_verified": customer.opening_journal_id is not None,
                },
                "ledger_entries": result_entries,
            },
            "Customer ledger fetched successfully.",
        )

    except Exception as e:
        return error_response(f"Failed to fetch customer ledger: {str(e)}", 500)


@account_bp.get("/supplier-ledger/<int:supplier_id>")
@jwt_required()
def get_supplier_ledger(supplier_id: int):
    """Dedicated ledger for a supplier."""
    try:
        from app.models import SupplierPayment
        from app.services.payment_service import PaymentService
        from app.services.purchase_history_service import posted_purchase_events
        from app.services.return_service import party_return_effects

        supplier = db.session.get(Supplier, supplier_id)
        if not supplier:
            return error_response("Supplier not found.", 404)

        audited_ids, events = posted_purchase_events()
        purchases = (
            Purchase.query.filter_by(supplier_id=supplier_id)
            .filter(Purchase.purchase_status == "completed", ~Purchase.id.in_(audited_ids))
            .order_by(Purchase.purchase_date.asc(), Purchase.id.asc())
            .all()
        )
        purchase_effects = []
        for event in events:
            values = event["values"]
            if values["supplier_id"] == supplier_id:
                stamp = datetime.combine(event["date"], datetime.min.time())
                for name, amount, kind in (
                    ("Purchase", event["sign"] * _money(values["total_amount"]), "purchase"),
                    (
                        "Payment at purchase",
                        -event["sign"] * _money(values["paid_amount"]),
                        "purchase_payment",
                    ),
                ):
                    if amount:
                        purchase_effects.append(
                            (
                                event["purchase_id"],
                                stamp,
                                amount,
                                f"{name} {values['invoice_number']}: {event['action']}",
                                kind,
                            )
                        )
        purchase_effects.extend(
            (*effect, "purchase_return") for effect in party_return_effects("purchases", supplier_id)
        )

        payments = (
            SupplierPayment.query.filter_by(supplier_id=supplier_id)
            .order_by(SupplierPayment.payment_date.asc(), SupplierPayment.id.asc())
            .all()
        )

        payment_totals_by_purchase = PaymentService.linked_amounts("supplier", payments)
        total_supplier_payments = sum(
            (_money(p.amount) for p in payments if not p.cancelled_at), _MONEY_ZERO
        )
        adopted_journals = [p.source_journal_id for p in payments if p.source_journal_id]
        if supplier.opening_journal_id:
            adopted_journals.append(supplier.opening_journal_id)

        payable_account = ChartOfAccount.query.filter_by(account_code="2000", is_active=True).first()
        manual_ledger_rows = []
        manual_adjustment_total = _MONEY_ZERO
        if payable_account:
            manual_query = (
                db.session.query(
                    JournalEntryLine,
                    JournalEntry.entry_date,
                    JournalEntry.created_at,
                    JournalEntry.description,
                    JournalEntry.id,
                )
                .join(JournalEntry, JournalEntryLine.journal_entry_id == JournalEntry.id)
                .filter(
                    JournalEntry.reference_type == ReferenceType.MANUAL,
                    JournalEntryLine.account_id == payable_account.id,
                    JournalEntryLine.line_description == _manual_line_tag("supplier", supplier_id),
                )
            )
            if adopted_journals:
                manual_query = manual_query.filter(~JournalEntry.id.in_(adopted_journals))
            manual_ledger_rows = manual_query.order_by(
                JournalEntry.entry_date.asc(), JournalEntry.created_at.asc(), JournalEntry.id.asc()
            ).all()
            for line, _entry_date, _created_at, _description, _entry_id in manual_ledger_rows:
                manual_adjustment_total += _money(line.credit_amount) - _money(line.debit_amount)

        initial_paid_at_purchase_by_id: dict[int, Decimal] = {}
        for purchase in purchases:
            linked_payment_total = payment_totals_by_purchase.get(purchase.id, _MONEY_ZERO)
            initial_paid_at_purchase = _money(purchase.paid_amount) - linked_payment_total
            if initial_paid_at_purchase < _MONEY_ZERO:
                initial_paid_at_purchase = _MONEY_ZERO
            initial_paid_at_purchase_by_id[purchase.id] = initial_paid_at_purchase

        if supplier.opening_journal_id is not None or not supplier.legacy_balance_migrated:
            opening_row_amount = _money(supplier.opening_balance)
        else:
            opening_row_amount = (
                _money(supplier.current_balance)
                - manual_adjustment_total
                - sum((row[2] for row in purchase_effects), _MONEY_ZERO)
            )
            for purchase in purchases:
                opening_row_amount = (
                    opening_row_amount
                    - _money(purchase.total_amount)
                    + initial_paid_at_purchase_by_id[purchase.id]
                )
            opening_row_amount += total_supplier_payments

        ledger_entries = []
        if opening_row_amount != _MONEY_ZERO:
            _append_ledger_row(
                ledger_entries,
                sort_at=datetime.min,
                sequence=0,
                source_id=0,
                date_value=None,
                description="Opening Balance",
                reference_type="opening_balance",
                reference_id=supplier.opening_journal_id,
                debit=-opening_row_amount if opening_row_amount < _MONEY_ZERO else _MONEY_ZERO,
                credit=opening_row_amount if opening_row_amount > _MONEY_ZERO else _MONEY_ZERO,
            )

        for purchase in purchases:
            sort_at = _ledger_sort_value(getattr(purchase, "created_at", None), purchase.purchase_date)
            _append_ledger_row(
                ledger_entries,
                sort_at=sort_at,
                sequence=10,
                source_id=purchase.id,
                date_value=purchase.purchase_date,
                description=f"Purchase #{purchase.invoice_number or purchase.id}",
                reference_type="purchase",
                reference_id=purchase.id,
                debit=_MONEY_ZERO,
                credit=_money(purchase.total_amount),
            )

            initial_paid_at_purchase = initial_paid_at_purchase_by_id.get(purchase.id, _MONEY_ZERO)
            if initial_paid_at_purchase > _MONEY_ZERO:
                _append_ledger_row(
                    ledger_entries,
                    sort_at=sort_at,
                    sequence=11,
                    source_id=purchase.id,
                    date_value=purchase.purchase_date,
                    description=f"Payment at Purchase #{purchase.invoice_number or purchase.id}",
                    reference_type="purchase_payment",
                    reference_id=purchase.id,
                    debit=initial_paid_at_purchase,
                    credit=_MONEY_ZERO,
                )

        for position, (purchase_id, stamp, delta, description, kind) in enumerate(purchase_effects):
            _append_ledger_row(
                ledger_entries,
                sort_at=stamp,
                sequence=10,
                source_id=position,
                date_value=stamp,
                description=description,
                reference_type=kind,
                reference_id=purchase_id,
                debit=max(-delta, _MONEY_ZERO),
                credit=max(delta, _MONEY_ZERO),
            )

        for payment in payments:
            notes_suffix = f" - {payment.notes}" if getattr(payment, "notes", None) else ""
            _append_ledger_row(
                ledger_entries,
                sort_at=_ledger_sort_value(getattr(payment, "created_at", None), payment.payment_date),
                sequence=20,
                source_id=payment.id,
                date_value=payment.payment_date,
                description=f"Payment to Supplier #{payment.id}{notes_suffix}",
                reference_type="supplier_payment",
                reference_id=payment.id,
                debit=_money(payment.amount),
                credit=_MONEY_ZERO,
            )

            if payment.cancelled_at:
                _append_ledger_row(
                    ledger_entries,
                    sort_at=payment.cancelled_at,
                    sequence=21,
                    source_id=payment.id,
                    date_value=payment.cancelled_at,
                    description=f"Payment reversal #{payment.id}: {payment.cancellation_reason}",
                    reference_type="supplier_payment_reversal",
                    reference_id=payment.id,
                    debit=_MONEY_ZERO,
                    credit=_money(payment.amount),
                )

        for line, entry_date, created_at, description, entry_id in manual_ledger_rows:
            _append_ledger_row(
                ledger_entries,
                sort_at=_ledger_sort_value(created_at, entry_date),
                sequence=30,
                source_id=entry_id,
                date_value=entry_date,
                description=description or "General journal entry",
                reference_type="general_journal_entry",
                reference_id=entry_id,
                debit=_money(line.debit_amount),
                credit=_money(line.credit_amount),
            )

        ledger_entries.sort(key=lambda x: x["sort_key"])

        running_balance = _MONEY_ZERO
        result_entries = []
        for idx, entry in enumerate(ledger_entries):
            debit = _money(entry["debit"])
            credit = _money(entry["credit"])
            running_balance += credit - debit
            result_entries.append(
                {
                    "id": f"{entry['reference_type']}_{entry['reference_id']}_{idx}",
                    "date": entry["date"] if entry["date"] else "Opening",
                    "description": entry["description"],
                    "reference_type": entry["reference_type"],
                    "reference_id": entry["reference_id"],
                    "debit": str(debit),
                    "credit": str(credit),
                    "balance": str(running_balance),
                }
            )

        return ledger_response(
            {
                "account": {
                    "id": supplier.id,
                    "account_name": supplier.supplier_name,
                    "account_type": "liability",
                    "account_code": f"SUPP-{supplier.id:04d}",
                    "entity_type": "supplier",
                    "opening_balance": str(_money(supplier.opening_balance)),
                    "current_balance": str(_money(supplier.current_balance)),
                    "derived_opening_balance": str(opening_row_amount),
                    "opening_balance_verified": supplier.opening_journal_id is not None,
                },
                "ledger_entries": result_entries,
            },
            "Supplier ledger fetched successfully.",
        )

    except Exception as e:
        return error_response(f"Failed to fetch supplier ledger: {str(e)}", 500)

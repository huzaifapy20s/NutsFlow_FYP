from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
import hashlib
import json

from sqlalchemy import func

from app.models import (
    AccountingCommand,
    AccountingPeriod,
    ChartAccountType,
    ChartOfAccount,
    Customer,
    CustomerPayment,
    FinancialAccount,
    FinancialAccountType,
    JournalEntry,
    JournalEntryLine,
    PaymentAllocation,
    Purchase,
    ReferenceType,
    Sale,
    Supplier,
    SupplierPayment,
    User,
    db,
)
from app.services.transaction_service import atomic_commerce
from app.services.uom_service import money
from app.utils.validators import parse_date_value, parse_int, require_fields

ZERO = Decimal("0.00")
CENT = Decimal("0.01")

SYSTEM_ACCOUNT_CODES = {
    "accounts_receivable": "1100",
    "inventory": "1200",
    "accounts_payable": "2000",
    "sales_revenue": "4000",
    "cogs": "5000",
}

CONTROL_ACCOUNT_CODES = frozenset({"1100", "2000"})

EQUITY_ACCOUNT_DEFAULTS = {
    "capital": ("3000", "Capital"),
    "retained_earnings": ("3100", "Retained Earnings"),
    "owner_drawings": ("3200", "Owner Drawings"),
    "opening_balance_equity": ("3300", "Opening Balance Equity"),
}

_AUTO_PROVISIONABLE_EQUITY = frozenset({"owner_drawings", "opening_balance_equity"})


def local_business_date(value) -> date:
    """Convert timezone-aware timestamps (e.g. PostgreSQL server TZ) to local business date."""
    if isinstance(value, datetime):
        if value.tzinfo is not None:
            return value.astimezone().date()
        return value.date()
    return value


def strict_money(
    value,
    field_name: str,
    *,
    allow_zero: bool = False,
    allow_negative: bool = False,
) -> Decimal:
    """Parse an exact 2-decimal monetary amount without silent rounding."""
    if value is None or isinstance(value, bool):
        raise ValueError(f"{field_name} must be a valid decimal value.")
    try:
        dec = Decimal(str(value).strip())
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError(f"{field_name} must be a valid decimal value.")
    if not dec.is_finite():
        raise ValueError(f"{field_name} must be finite.")
    quantized = dec.quantize(CENT)
    if dec != quantized:
        raise ValueError(f"{field_name} supports at most two decimal places.")
    if not allow_negative and quantized < ZERO:
        raise ValueError(f"{field_name} cannot be negative.")
    if not allow_zero and quantized == ZERO:
        raise ValueError(f"{field_name} must be greater than zero.")
    return quantized


class AccountingService:
    @staticmethod
    def get_chart_account_by_code(account_code: str) -> ChartOfAccount:
        account = ChartOfAccount.query.filter_by(account_code=account_code, is_active=True).first()
        if not account:
            raise LookupError(f"Chart account with code {account_code} was not found.")
        return account

    @staticmethod
    def ensure_equity_account(key: str) -> ChartOfAccount:
        if key not in EQUITY_ACCOUNT_DEFAULTS:
            raise ValueError(f"Unknown equity account key: {key}")
        code, default_name = EQUITY_ACCOUNT_DEFAULTS[key]
        existing = ChartOfAccount.query.filter_by(account_code=code).first()
        if existing:
            if not existing.is_active:
                raise LookupError(f"Chart account {code} ({existing.account_name}) is inactive.")
            if existing.account_type != ChartAccountType.EQUITY:
                raise ValueError(f"Chart account {code} must have account type 'equity'.")
            return existing
        if key not in _AUTO_PROVISIONABLE_EQUITY:
            raise LookupError(f"Chart account with code {code} ({default_name}) was not found.")
        account = ChartOfAccount(
            account_code=code,
            account_name=default_name,
            account_type=ChartAccountType.EQUITY,
            is_active=True,
        )
        db.session.add(account)
        db.session.flush()
        return account

    @staticmethod
    def ensure_period_open(entry_date: date) -> None:
        if not isinstance(entry_date, date):
            raise ValueError("entry_date must be a valid date.")
        closed = (
            AccountingPeriod.query.filter(
                AccountingPeriod.is_closed.is_(True),
                AccountingPeriod.start_date <= entry_date,
                AccountingPeriod.end_date >= entry_date,
            )
            .order_by(AccountingPeriod.start_date.asc())
            .first()
        )
        if closed:
            raise ValueError(
                f"Accounting period '{closed.name}' ({closed.start_date} to {closed.end_date}) is closed. "
                f"Cannot post journal entries dated {entry_date}."
            )

    @staticmethod
    def _require_admin(user_id: int) -> User:
        user = db.session.get(User, user_id)
        if not user or not user.is_active or user.role != "admin":
            raise PermissionError("Only an active admin can perform accounting operations.")
        return user

    @staticmethod
    def _begin_command(payload: dict, user_id: int, action: list) -> tuple[AccountingCommand | None, bool]:
        key = payload.get("request_key")
        if key is None or key == "":
            return None, False
        if not isinstance(key, str) or len(key) > 80:
            raise ValueError("Invalid request_key (maximum 80 characters).")
        fingerprint = hashlib.sha256(
            json.dumps([action, payload], sort_keys=True, default=str).encode()
        ).hexdigest()
        existing = AccountingCommand.query.filter_by(request_key=key).first()
        if existing:
            if existing.fingerprint != fingerprint or existing.user_id != user_id:
                raise ValueError("Request key already used for a different accounting operation.")
            return existing, True
        command = AccountingCommand(
            request_key=key,
            fingerprint=fingerprint,
            user_id=user_id,
            result={},
        )
        db.session.add(command)
        db.session.flush()
        return command, False

    @staticmethod
    def _finish_command(command: AccountingCommand | None, result: dict) -> dict:
        db.session.flush()
        if command is not None:
            command.result = result
        db.session.commit()
        return result

    @staticmethod
    def _parse_entry_date(payload: dict, field_name: str = "entry_date") -> date:
        raw = payload.get(field_name)
        entry_date = parse_date_value(raw, field_name) if raw not in (None, "") else date.today()
        if entry_date > date.today():
            raise ValueError(f"{field_name} cannot be in the future.")
        return entry_date

    @staticmethod
    def validate_cash_bank_account(account: FinancialAccount | None, label: str = "Cash / Bank account") -> FinancialAccount:
        if not account or not account.is_active:
            raise LookupError(f"{label} not found or inactive.")
        if account.account_type not in (FinancialAccountType.CASH, FinancialAccountType.BANK):
            raise ValueError(f"Select an active Cash or Bank account for {label}.")
        if not account.chart_account or not account.chart_account.is_active:
            raise ValueError(f"{label} must link to an active chart account.")
        if (
            account.chart_account.account_type != ChartAccountType.ASSET
            or account.chart_account.account_code in SYSTEM_ACCOUNT_CODES.values()
        ):
            raise ValueError(
                f"{label} must use its own dedicated asset chart account, separate from control, stock, and profit accounts."
            )
        return account

    @staticmethod
    def apply_financial_account_delta(
        account: FinancialAccount,
        delta: Decimal,
        *,
        label: str = "transaction",
    ) -> Decimal:
        """Apply a signed balance delta to a FinancialAccount without silent clamping."""
        change = strict_money(delta, "amount", allow_zero=True, allow_negative=True)
        current = strict_money(account.current_balance, "current_balance", allow_zero=True, allow_negative=True)
        new_balance = (current + change).quantize(CENT)
        if new_balance < ZERO and not getattr(account, "allow_overdraft", False):
            raise ValueError(
                f"Insufficient balance in '{account.account_name}' for {label}. "
                f"Available: {current}, required: {-change}."
            )
        account.current_balance = new_balance
        return new_balance

    @staticmethod
    def chart_account_net_balance(chart_account_id: int, as_of: date | None = None) -> Decimal:
        query = (
            db.session.query(
                func.coalesce(
                    func.sum(JournalEntryLine.debit_amount - JournalEntryLine.credit_amount),
                    0,
                )
            )
            .join(JournalEntry, JournalEntry.id == JournalEntryLine.journal_entry_id)
            .filter(JournalEntryLine.account_id == chart_account_id)
        )
        if as_of is not None:
            query = query.filter(JournalEntry.entry_date <= as_of)
        return money(query.scalar() or ZERO)

    @staticmethod
    def financial_account_ledger_balance(account: FinancialAccount) -> tuple[Decimal, Decimal, bool]:
        """Only posted journals are balances. Unposted openings are evidence, not money."""
        gl_balance = AccountingService.chart_account_net_balance(account.chart_account_id)
        if account.opening_journal_id is not None:
            return gl_balance, gl_balance, False
        opening = money(account.opening_balance)
        return gl_balance, gl_balance, opening != ZERO

    @staticmethod
    def financial_account_status(account: FinancialAccount) -> dict:
        _, balance, unposted = AccountingService.financial_account_ledger_balance(account)
        stored = money(account.current_balance)
        return dict(current_balance=str(balance), gl_balance=str(balance), expected_balance=str(balance),
            stored_current_balance=str(stored), balance_difference=str(money(stored - balance)),
            has_unposted_opening=unposted,
            projected_balance_with_unposted_opening=str(money(balance + (account.opening_balance if unposted else ZERO))))

    @staticmethod
    def cash_bank_totals() -> dict:
        accounts = {a.chart_account_id:a.account_type.value for a in FinancialAccount.query.filter(
            FinancialAccount.account_type.in_((FinancialAccountType.CASH, FinancialAccountType.BANK))).all()}
        for chart in ChartOfAccount.query.filter(ChartOfAccount.account_code.in_(("1000", "1010"))).all():
            accounts.setdefault(chart.id, "cash" if chart.account_code == "1000" else "bank")
        balances = {kind:sum((AccountingService.chart_account_net_balance(id_) for id_, type_ in accounts.items() if type_ == kind), ZERO) for kind in ("cash", "bank")}
        return dict(cash_balance=str(money(balances["cash"])), bank_balance=str(money(balances["bank"])),
            financial_balance=str(money(balances["cash"] + balances["bank"])))

    @staticmethod
    def serialize_journal_entry(entry: JournalEntry) -> dict:
        reversal = JournalEntry.query.filter_by(reversed_entry_id=entry.id).first()
        return {
            "id": entry.id,
            "entry_date": entry.entry_date.isoformat(),
            "reference_type": entry.reference_type.value,
            "reference_id": entry.reference_id,
            "operation_type": entry.operation_type,
            "description": entry.description,
            "created_by_id": entry.created_by_id,
            "reversed_entry_id": entry.reversed_entry_id,
            "reversal_id": reversal.id if reversal else None,
            "request_key": entry.request_key,
            "lines": [
                {
                    "id": line.id,
                    "account_id": line.account_id,
                    "account_code": line.account.account_code if line.account else None,
                    "account_name": line.account.account_name if line.account else None,
                    "debit_amount": str(money(line.debit_amount)),
                    "credit_amount": str(money(line.credit_amount)),
                    "line_description": line.line_description,
                }
                for line in entry.lines
            ],
        }

    @staticmethod
    def create_journal_entry(
        *,
        entry_date,
        reference_type: ReferenceType,
        reference_id: int,
        description: str,
        created_by_id: int,
        lines: list[dict],
        sale_id: int | None = None,
        purchase_id: int | None = None,
        customer_payment_id: int | None = None,
        supplier_payment_id: int | None = None,
        expense_id: int | None = None,
        reversed_entry_id: int | None = None,
        request_key: str | None = None,
        operation_type: str | None = None,
    ) -> JournalEntry:
        if not isinstance(lines, list) or len(lines) < 2:
            raise ValueError("Journal entry must contain at least two lines.")

        AccountingService.ensure_period_open(entry_date)

        if reversed_entry_id is not None:
            target = db.session.get(JournalEntry, reversed_entry_id)
            if not target:
                raise LookupError("Target journal entry to reverse was not found.")
            if JournalEntry.query.filter_by(reversed_entry_id=reversed_entry_id).first():
                raise ValueError(f"Journal entry #{reversed_entry_id} has already been reversed.")

        normalized_lines: list[dict] = []
        total_debit = ZERO
        total_credit = ZERO

        account_ids = {parse_int(line.get("account_id"), "account_id") for line in lines}
        accounts_by_id = {
            acc.id: acc
            for acc in ChartOfAccount.query.filter(ChartOfAccount.id.in_(account_ids)).all()
        }

        for line in lines:
            account_id = parse_int(line.get("account_id"), "account_id")
            account = accounts_by_id.get(account_id)
            if not account or not account.is_active:
                raise LookupError(f"Chart account #{account_id} was not found or is inactive.")

            debit = strict_money(line.get("debit_amount", ZERO), "debit_amount", allow_zero=True)
            credit = strict_money(line.get("credit_amount", ZERO), "credit_amount", allow_zero=True)

            if (debit > ZERO and credit > ZERO) or (debit == ZERO and credit == ZERO):
                raise ValueError(
                    "Each journal line must have either a positive debit_amount or a positive credit_amount, not both."
                )

            total_debit += debit
            total_credit += credit
            normalized_lines.append(
                {
                    "account_id": account_id,
                    "debit_amount": debit,
                    "credit_amount": credit,
                    "line_description": line.get("line_description"),
                }
            )

        if total_debit <= ZERO or total_debit != total_credit:
            raise ValueError("Journal entry is not balanced. Total debits must equal total credits.")

        journal_entry = JournalEntry(
            entry_date=entry_date,
            reference_type=reference_type,
            reference_id=reference_id,
            description=description,
            created_by_id=created_by_id,
            sale_id=sale_id,
            purchase_id=purchase_id,
            customer_payment_id=customer_payment_id,
            supplier_payment_id=supplier_payment_id,
            expense_id=expense_id,
            reversed_entry_id=reversed_entry_id,
            request_key=request_key,
            operation_type=operation_type,
        )
        db.session.add(journal_entry)
        db.session.flush()

        for line in normalized_lines:
            journal_line = JournalEntryLine(
                journal_entry_id=journal_entry.id,
                account_id=line["account_id"],
                debit_amount=line["debit_amount"],
                credit_amount=line["credit_amount"],
                line_description=line["line_description"],
            )
            db.session.add(journal_line)

        db.session.flush()
        return journal_entry

    @staticmethod
    def create_opening_balance_entry(
        *,
        entity_type: str,
        entity,
        amount: Decimal,
        entry_date: date,
        created_by_id: int,
        description: str | None = None,
    ) -> JournalEntry:
        """Create a balanced opening balance GL entry and link it to prevent duplicate posting."""
        if entity.opening_journal_id is not None:
            raise ValueError("An opening balance journal entry has already been posted for this record.")

        existing = JournalEntryLine.query.join(JournalEntry).filter(
            JournalEntryLine.line_description == f"opening_balance:{entity_type}:{entity.id}").first()
        if existing:
            raise ValueError("An opening journal already exists but its link is missing. Reconcile the existing journal; do not post another opening.")

        value = strict_money(amount, "opening_balance", allow_zero=False)
        equity = AccountingService.ensure_equity_account("opening_balance_equity")
        note = (description or "").strip()

        if entity_type == "financial_account":
            AccountingService.validate_cash_bank_account(entity, "Financial account")
            entry_description = note or f"Opening balance for {entity.account_name}"
            lines = [
                {
                    "account_id": entity.chart_account_id,
                    "debit_amount": value,
                    "credit_amount": ZERO,
                    "line_description": f"opening_balance:financial_account:{entity.id}",
                },
                {
                    "account_id": equity.id,
                    "debit_amount": ZERO,
                    "credit_amount": value,
                    "line_description": f"opening_balance_offset:financial_account:{entity.id}",
                },
            ]
        elif entity_type == "customer":
            ar_account = AccountingService.get_chart_account_by_code(
                SYSTEM_ACCOUNT_CODES["accounts_receivable"]
            )
            entry_description = note or f"Opening balance for customer {entity.full_name}"
            lines = [
                {
                    "account_id": ar_account.id,
                    "debit_amount": value,
                    "credit_amount": ZERO,
                    "line_description": f"opening_balance:customer:{entity.id}",
                },
                {
                    "account_id": equity.id,
                    "debit_amount": ZERO,
                    "credit_amount": value,
                    "line_description": f"opening_balance_offset:customer:{entity.id}",
                },
            ]
        elif entity_type == "supplier":
            ap_account = AccountingService.get_chart_account_by_code(
                SYSTEM_ACCOUNT_CODES["accounts_payable"]
            )
            entry_description = note or f"Opening balance for supplier {entity.supplier_name}"
            lines = [
                {
                    "account_id": equity.id,
                    "debit_amount": value,
                    "credit_amount": ZERO,
                    "line_description": f"opening_balance_offset:supplier:{entity.id}",
                },
                {
                    "account_id": ap_account.id,
                    "debit_amount": ZERO,
                    "credit_amount": value,
                    "line_description": f"opening_balance:supplier:{entity.id}",
                },
            ]
        else:
            raise ValueError("entity_type must be financial_account, customer, or supplier.")

        journal = AccountingService.create_journal_entry(
            entry_date=entry_date,
            reference_type=ReferenceType.MANUAL,
            reference_id=entity.id,
            description=entry_description,
            created_by_id=created_by_id,
            lines=lines,
            operation_type="opening_balance",
        )
        entity.opening_journal_id = journal.id
        db.session.flush()
        return journal

    @staticmethod
    @atomic_commerce
    def post_opening_balance(payload: dict, user_id: int) -> dict:
        AccountingService._require_admin(user_id)
        command, replay = AccountingService._begin_command(payload, user_id, ["opening_balance"])
        if replay:
            result = command.result
            db.session.commit()
            return result

        require_fields(payload, ["entity_type", "entity_id", "amount"])
        entity_type = str(payload["entity_type"]).strip().lower()
        entity_id = parse_int(payload["entity_id"], "entity_id")
        amount = strict_money(payload["amount"], "amount", allow_zero=False)
        entry_date = AccountingService._parse_entry_date(payload, "entry_date")
        description = str(payload.get("description") or "").strip() or None

        model_map = {
            "financial_account": FinancialAccount,
            "customer": Customer,
            "supplier": Supplier,
        }
        model = model_map.get(entity_type)
        if not model:
            raise ValueError("entity_type must be financial_account, customer, or supplier.")

        entity = model.query.filter_by(id=entity_id).with_for_update().populate_existing().first()
        if not entity or not entity.is_active:
            raise LookupError(f"{entity_type.replace('_', ' ').title()} not found or inactive.")
        if entity.opening_journal_id is not None:
            raise ValueError("Opening balance has already been posted and cannot be duplicated.")

        existing_opening = money(entity.opening_balance)
        if existing_opening != ZERO:
            if existing_opening != amount:
                raise ValueError(
                    "Opening balance is immutable and cannot be overwritten with a different amount."
                )
            if payload.get("confirm_legacy_unposted") is not True:
                raise ValueError(
                    "This account already has a recorded opening balance without a GL entry. "
                    "Pass confirm_legacy_unposted=true after verifying historical balances to post the opening entry without duplicating current_balance."
                )
            journal = AccountingService.create_opening_balance_entry(
                entity_type=entity_type,
                entity=entity,
                amount=amount,
                entry_date=entry_date,
                created_by_id=user_id,
                description=description,
            )
            if hasattr(entity, "legacy_balance_migrated"):
                entity.legacy_balance_migrated = False
        else:
            # Ensure no prior operational transactions exist before introducing an initial opening balance.
            if entity_type == "customer":
                if (
                    Sale.query.filter_by(customer_id=entity.id).first()
                    or CustomerPayment.query.filter_by(customer_id=entity.id).first()
                ):
                    raise ValueError(
                        "Cannot set a new opening balance after customer transactions already exist."
                    )
            elif entity_type == "supplier":
                if (
                    Purchase.query.filter_by(supplier_id=entity.id).first()
                    or SupplierPayment.query.filter_by(supplier_id=entity.id).first()
                ):
                    raise ValueError(
                        "Cannot set a new opening balance after supplier transactions already exist."
                    )
            elif entity_type == "financial_account":
                AccountingService.validate_cash_bank_account(entity, "Financial account")
                if JournalEntryLine.query.filter_by(account_id=entity.chart_account_id).first():
                    raise ValueError(
                        "Cannot set a new opening balance after ledger postings already exist for this account."
                    )

            entity.opening_balance = amount
            entity.current_balance = money(entity.current_balance) + amount
            journal = AccountingService.create_opening_balance_entry(
                entity_type=entity_type,
                entity=entity,
                amount=amount,
                entry_date=entry_date,
                created_by_id=user_id,
                description=description,
            )

        result = {
            "entity_type": entity_type,
            "entity_id": entity.id,
            "opening_balance": str(money(entity.opening_balance)),
            "current_balance": str(money(entity.current_balance)),
            "opening_journal_id": journal.id,
            "journal_entry": AccountingService.serialize_journal_entry(journal),
        }
        return AccountingService._finish_command(command, result)

    @staticmethod
    @atomic_commerce
    def post_cash_bank_transfer(payload: dict, user_id: int) -> dict:
        """Transfer money between Cash and Bank accounts without impacting profit."""
        AccountingService._require_admin(user_id)
        command, replay = AccountingService._begin_command(payload, user_id, ["cash_transfer"])
        if replay:
            result = command.result
            db.session.commit()
            return result

        require_fields(payload, ["from_account_id", "to_account_id", "amount"])
        from_id = parse_int(payload["from_account_id"], "from_account_id")
        to_id = parse_int(payload["to_account_id"], "to_account_id")
        if from_id == to_id:
            raise ValueError("Source and destination accounts must be different.")

        amount = strict_money(payload["amount"], "amount", allow_zero=False)
        entry_date = AccountingService._parse_entry_date(payload, "entry_date")
        description = str(payload.get("description") or "").strip()

        locked_rows = (
            FinancialAccount.query.filter(FinancialAccount.id.in_(sorted([from_id, to_id])))
            .order_by(FinancialAccount.id.asc())
            .with_for_update()
            .populate_existing()
            .all()
        )
        accounts_by_id = {row.id: row for row in locked_rows}
        from_account = AccountingService.validate_cash_bank_account(
            accounts_by_id.get(from_id), "Source account"
        )
        to_account = AccountingService.validate_cash_bank_account(
            accounts_by_id.get(to_id), "Destination account"
        )
        if from_account.chart_account_id == to_account.chart_account_id:
            raise ValueError("Source and destination accounts cannot share the same chart account.")

        AccountingService.apply_financial_account_delta(
            from_account, -amount, label="cash/bank transfer"
        )
        AccountingService.apply_financial_account_delta(
            to_account, amount, label="cash/bank transfer"
        )

        transfer_label = f"{from_account.account_name} -> {to_account.account_name}"
        full_description = f"Transfer ({transfer_label}) - {description}" if description else f"Transfer ({transfer_label})"

        journal = AccountingService.create_journal_entry(
            entry_date=entry_date,
            reference_type=ReferenceType.MANUAL,
            reference_id=from_account.id,
            description=full_description,
            created_by_id=user_id,
            operation_type="cash_transfer",
            lines=[
                {
                    "account_id": to_account.chart_account_id,
                    "debit_amount": amount,
                    "credit_amount": ZERO,
                    "line_description": f"Transfer in from {from_account.account_name}",
                },
                {
                    "account_id": from_account.chart_account_id,
                    "debit_amount": ZERO,
                    "credit_amount": amount,
                    "line_description": f"Transfer out to {to_account.account_name}",
                },
            ],
        )

        result = {
            "id": journal.id,
            "operation_type": "cash_transfer",
            "from_account_id": from_account.id,
            "to_account_id": to_account.id,
            "amount": str(amount),
            "from_balance_after": str(money(from_account.current_balance)),
            "to_balance_after": str(money(to_account.current_balance)),
            "journal_entry": AccountingService.serialize_journal_entry(journal),
        }
        return AccountingService._finish_command(command, result)

    @staticmethod
    @atomic_commerce
    def post_owner_investment(payload: dict, user_id: int) -> dict:
        """Record owner capital contribution into an explicit Cash/Bank account (no sales revenue)."""
        AccountingService._require_admin(user_id)
        command, replay = AccountingService._begin_command(payload, user_id, ["owner_investment"])
        if replay:
            result = command.result
            db.session.commit()
            return result

        require_fields(payload, ["account_id", "amount"])
        account_id = parse_int(payload["account_id"], "account_id")
        amount = strict_money(payload["amount"], "amount", allow_zero=False)
        entry_date = AccountingService._parse_entry_date(payload, "entry_date")
        description = str(payload.get("description") or "").strip()

        account = (
            FinancialAccount.query.filter_by(id=account_id)
            .with_for_update()
            .populate_existing()
            .first()
        )
        account = AccountingService.validate_cash_bank_account(account, "Deposit account")

        if payload.get("equity_account_id") not in (None, ""):
            equity_account = db.session.get(
                ChartOfAccount, parse_int(payload["equity_account_id"], "equity_account_id")
            )
            if not equity_account or not equity_account.is_active:
                raise LookupError("Selected equity account was not found or is inactive.")
            if equity_account.account_type != ChartAccountType.EQUITY:
                raise ValueError("Owner investment must credit an Equity account, not revenue or another account type.")
        else:
            equity_account = AccountingService.ensure_equity_account("capital")

        AccountingService.apply_financial_account_delta(
            account, amount, label="owner investment"
        )

        full_description = f"Owner investment - {description}" if description else "Owner investment"
        journal = AccountingService.create_journal_entry(
            entry_date=entry_date,
            reference_type=ReferenceType.MANUAL,
            reference_id=account.id,
            description=full_description,
            created_by_id=user_id,
            operation_type="owner_investment",
            lines=[
                {
                    "account_id": account.chart_account_id,
                    "debit_amount": amount,
                    "credit_amount": ZERO,
                    "line_description": f"Owner capital deposited to {account.account_name}",
                },
                {
                    "account_id": equity_account.id,
                    "debit_amount": ZERO,
                    "credit_amount": amount,
                    "line_description": "Owner capital contribution",
                },
            ],
        )

        result = {
            "id": journal.id,
            "operation_type": "owner_investment",
            "account_id": account.id,
            "equity_account_id": equity_account.id,
            "amount": str(amount),
            "balance_after": str(money(account.current_balance)),
            "journal_entry": AccountingService.serialize_journal_entry(journal),
        }
        return AccountingService._finish_command(command, result)

    @staticmethod
    @atomic_commerce
    def post_owner_withdrawal(payload: dict, user_id: int) -> dict:
        """Record owner drawings from an explicit Cash/Bank account (no operating expense)."""
        AccountingService._require_admin(user_id)
        command, replay = AccountingService._begin_command(payload, user_id, ["owner_withdrawal"])
        if replay:
            result = command.result
            db.session.commit()
            return result

        require_fields(payload, ["account_id", "amount"])
        account_id = parse_int(payload["account_id"], "account_id")
        amount = strict_money(payload["amount"], "amount", allow_zero=False)
        entry_date = AccountingService._parse_entry_date(payload, "entry_date")
        description = str(payload.get("description") or "").strip()

        account = (
            FinancialAccount.query.filter_by(id=account_id)
            .with_for_update()
            .populate_existing()
            .first()
        )
        account = AccountingService.validate_cash_bank_account(account, "Withdrawal account")

        if payload.get("equity_account_id") not in (None, ""):
            equity_account = db.session.get(
                ChartOfAccount, parse_int(payload["equity_account_id"], "equity_account_id")
            )
            if not equity_account or not equity_account.is_active:
                raise LookupError("Selected equity account was not found or is inactive.")
            if equity_account.account_type != ChartAccountType.EQUITY:
                raise ValueError("Owner withdrawal must debit an Equity account, not an operating expense account.")
        else:
            equity_account = AccountingService.ensure_equity_account("owner_drawings")

        AccountingService.apply_financial_account_delta(
            account, -amount, label="owner withdrawal"
        )

        full_description = f"Owner withdrawal - {description}" if description else "Owner withdrawal"
        journal = AccountingService.create_journal_entry(
            entry_date=entry_date,
            reference_type=ReferenceType.MANUAL,
            reference_id=account.id,
            description=full_description,
            created_by_id=user_id,
            operation_type="owner_withdrawal",
            lines=[
                {
                    "account_id": equity_account.id,
                    "debit_amount": amount,
                    "credit_amount": ZERO,
                    "line_description": "Owner drawings / withdrawal",
                },
                {
                    "account_id": account.chart_account_id,
                    "debit_amount": ZERO,
                    "credit_amount": amount,
                    "line_description": f"Owner withdrawal paid from {account.account_name}",
                },
            ],
        )

        result = {
            "id": journal.id,
            "operation_type": "owner_withdrawal",
            "account_id": account.id,
            "equity_account_id": equity_account.id,
            "amount": str(amount),
            "balance_after": str(money(account.current_balance)),
            "journal_entry": AccountingService.serialize_journal_entry(journal),
        }
        return AccountingService._finish_command(command, result)

    @staticmethod
    @atomic_commerce
    def post_manual_journal_entry(payload: dict, user_id: int) -> dict:
        """Post an explicit balanced manual journal entry or authorized adjustment.

        Automatic counter-account selection is intentionally forbidden: callers must
        supply valid explicit debit and credit accounts. Control accounts (1100/2000)
        and party ledgers cannot be bypassed through manual journals. Any movement
        hitting a Cash/Bank account requires explicit financial_account_id selection
        and sufficient funds validation (never clamped to zero).
        """
        AccountingService._require_admin(user_id)
        command, replay = AccountingService._begin_command(payload, user_id, ["manual_journal"])
        if replay:
            result = command.result
            db.session.commit()
            return result

        ledger_type = str(payload.get("ledger_type") or payload.get("entity_type") or "chart").strip().lower()
        if ledger_type in {"customer", "supplier"}:
            raise ValueError(
                "Manual journal entries cannot directly post to customer or supplier sub-ledgers. "
                "Use invoices, Receive Payment / Make Payment with allocation, returns, or opening balance entries."
            )
        if ledger_type != "chart":
            raise ValueError("ledger_type must be 'chart' for manual journal entries.")

        description = str(payload.get("description") or "").strip()
        if not description:
            raise ValueError("A description is required for manual journal entries.")

        entry_date = AccountingService._parse_entry_date(payload, "entry_date")
        operation_type = str(payload.get("operation_type") or "manual_journal").strip().lower()
        if operation_type not in {"manual_journal", "adjustment"}:
            raise ValueError("operation_type must be 'manual_journal' or 'adjustment'.")

        raw_lines = payload.get("lines")
        if raw_lines is None:
            if payload.get("debit_account_id") is not None and payload.get("credit_account_id") is not None:
                amount = strict_money(payload.get("amount"), "amount", allow_zero=False)
                debit_account_id = parse_int(payload["debit_account_id"], "debit_account_id")
                credit_account_id = parse_int(payload["credit_account_id"], "credit_account_id")
                if debit_account_id == credit_account_id:
                    raise ValueError("Debit and credit accounts must be different.")
                raw_lines = [
                    {
                        "account_id": debit_account_id,
                        "debit_amount": str(amount),
                        "credit_amount": "0.00",
                        "line_description": payload.get("debit_description") or description,
                        "financial_account_id": payload.get("debit_financial_account_id")
                        or payload.get("financial_account_id"),
                    },
                    {
                        "account_id": credit_account_id,
                        "debit_amount": "0.00",
                        "credit_amount": str(amount),
                        "line_description": payload.get("credit_description") or description,
                        "financial_account_id": payload.get("credit_financial_account_id")
                        or payload.get("financial_account_id"),
                    },
                ]
            else:
                raise ValueError(
                    "Manual journal entries require explicit balanced debit and credit accounts "
                    "(provide 'lines' or both 'debit_account_id' and 'credit_account_id'). "
                    "Automatic counter-account selection is disabled."
                )

        if not isinstance(raw_lines, list) or len(raw_lines) < 2:
            raise ValueError("Manual journal entries require at least two journal lines.")

        parsed_lines: list[dict] = []
        chart_ids = set()
        for row in raw_lines:
            if not isinstance(row, dict):
                raise ValueError("Each journal line must be an object.")
            account_id = parse_int(row.get("account_id"), "account_id")
            debit = strict_money(row.get("debit_amount", ZERO), "debit_amount", allow_zero=True)
            credit = strict_money(row.get("credit_amount", ZERO), "credit_amount", allow_zero=True)
            if (debit > ZERO and credit > ZERO) or (debit == ZERO and credit == ZERO):
                raise ValueError(
                    "Each journal line must have either a positive debit_amount or a positive credit_amount, not both."
                )
            chart_ids.add(account_id)
            parsed_lines.append(
                {
                    "account_id": account_id,
                    "debit_amount": debit,
                    "credit_amount": credit,
                    "line_description": str(row.get("line_description") or "").strip() or description,
                    "financial_account_id": row.get("financial_account_id"),
                }
            )

        if len(chart_ids) < 2:
            raise ValueError("Manual journal entries must involve at least two distinct chart accounts.")

        charts = {
            acc.id: acc
            for acc in ChartOfAccount.query.filter(ChartOfAccount.id.in_(chart_ids)).all()
        }
        for acc_id in chart_ids:
            chart = charts.get(acc_id)
            if not chart or not chart.is_active:
                raise LookupError(f"Chart account #{acc_id} was not found or is inactive.")
            if chart.account_code in CONTROL_ACCOUNT_CODES:
                raise ValueError(
                    "Accounts Receivable (1100) and Accounts Payable (2000) cannot be posted through manual journal entries; "
                    "use invoices, payments with allocation, returns, or opening balances."
                )

        # Lock any FinancialAccount mapped to the touched chart accounts (sorted by ID).
        mapped_financials = (
            FinancialAccount.query.filter(FinancialAccount.chart_account_id.in_(chart_ids))
            .order_by(FinancialAccount.id.asc())
            .with_for_update()
            .populate_existing()
            .all()
        )
        financial_by_chart = {fa.chart_account_id: fa for fa in mapped_financials}

        # Validate explicit Cash/Bank selection and compute net Cash/Bank deltas.
        financial_deltas: dict[int, Decimal] = {}
        for line in parsed_lines:
            chart = charts[line["account_id"]]
            fa = financial_by_chart.get(chart.id)
            is_cash_bank_chart = chart.account_code in {"1000", "1010"} or (
                fa is not None and fa.account_type in (FinancialAccountType.CASH, FinancialAccountType.BANK)
            )
            if is_cash_bank_chart:
                if not fa or not fa.is_active:
                    raise LookupError(
                        f"Chart account {chart.account_code} ({chart.account_name}) requires an active linked Cash/Bank financial account."
                    )
                AccountingService.validate_cash_bank_account(fa, fa.account_name)
                explicit_fa_id = line.get("financial_account_id")
                if explicit_fa_id in (None, ""):
                    raise ValueError(
                        f"Explicit financial_account_id selection is required when posting to Cash/Bank account '{fa.account_name}'."
                    )
                if parse_int(explicit_fa_id, "financial_account_id") != fa.id:
                    raise ValueError(
                        f"Selected financial_account_id does not match chart account {chart.account_code} ({chart.account_name})."
                    )
                financial_deltas[fa.id] = financial_deltas.get(fa.id, ZERO) + (
                    line["debit_amount"] - line["credit_amount"]
                )
            elif line.get("financial_account_id") not in (None, ""):
                # Caller provided a financial_account_id on a non-cash line only if it was shared top-level
                # in 2-line shortcut; verify it doesn't belong to a wrong account when lines were explicit.
                if payload.get("lines") is not None:
                    raise ValueError(
                        f"Chart account {chart.account_code} ({chart.account_name}) is not linked to a Cash/Bank financial account."
                    )

        # Apply Cash/Bank balance deltas with strict insufficient-funds rejection (no clamping!).
        financial_by_id = {fa.id: fa for fa in mapped_financials}
        balances_after: dict[str, str] = {}
        for fa_id in sorted(financial_deltas):
            delta = financial_deltas[fa_id]
            if delta != ZERO:
                fa = financial_by_id[fa_id]
                new_bal = AccountingService.apply_financial_account_delta(
                    fa, delta, label="manual journal entry"
                )
                balances_after[str(fa.id)] = str(new_bal)

        total_amount = sum((line["debit_amount"] for line in parsed_lines), ZERO)
        journal = AccountingService.create_journal_entry(
            entry_date=entry_date,
            reference_type=ReferenceType.MANUAL,
            reference_id=parsed_lines[0]["account_id"],
            description=description,
            created_by_id=user_id,
            operation_type=operation_type,
            lines=[
                {
                    "account_id": line["account_id"],
                    "debit_amount": line["debit_amount"],
                    "credit_amount": line["credit_amount"],
                    "line_description": line["line_description"],
                }
                for line in parsed_lines
            ],
        )

        result = {
            "id": journal.id,
            "ledger_type": "chart",
            "operation_type": operation_type,
            "amount": str(total_amount),
            "description": journal.description,
            "balances_after": balances_after,
            "journal_entry": AccountingService.serialize_journal_entry(journal),
        }
        return AccountingService._finish_command(command, result)

    @staticmethod
    @atomic_commerce
    def reverse_journal_entry(entry_id: int, payload: dict, user_id: int) -> dict:
        """Create a linked reversal entry for a posted manual/accounting journal entry."""
        AccountingService._require_admin(user_id)
        command, replay = AccountingService._begin_command(payload, user_id, ["reverse_journal", entry_id])
        if replay:
            result = command.result
            db.session.commit()
            return result

        reason = str(payload.get("reason") or "").strip()
        if not reason:
            raise ValueError("A reason is required to reverse a journal entry.")
        entry_date = AccountingService._parse_entry_date(payload, "entry_date")

        entry = (
            JournalEntry.query.filter_by(id=entry_id)
            .with_for_update()
            .populate_existing()
            .first()
        )
        if not entry:
            raise LookupError("Journal entry not found.")
        AccountingService.ensure_period_open(entry.entry_date)
        AccountingService.ensure_period_open(entry_date)
        if entry.reversed_entry_id is not None:
            raise ValueError("Cannot reverse a reversal journal entry.")
        if JournalEntry.query.filter_by(reversed_entry_id=entry.id).first():
            raise ValueError(f"Journal entry #{entry.id} has already been reversed.")

        if (
            entry.reference_type != ReferenceType.MANUAL
            or any(
                (
                    entry.sale_id,
                    entry.purchase_id,
                    entry.customer_payment_id,
                    entry.supplier_payment_id,
                    entry.expense_id,
                )
            )
        ):
            raise ValueError(
                "Module-managed journal entries (Sales, Purchases, Expenses, Payments, Returns) "
                "must be reversed through their dedicated module cancellation workflow."
            )

        if entry.operation_type == "opening_balance":
            raise ValueError(
                "Opening balance journal entries cannot be directly reversed via generic reversal; "
                "reconcile opening balances through an authorized audit process."
            )

        # Prevent reversing legacy manual party payment/adjustment entries that touched AR/AP.
        touched_chart_ids = {line.account_id for line in entry.lines}
        charts = {
            acc.id: acc
            for acc in ChartOfAccount.query.filter(ChartOfAccount.id.in_(touched_chart_ids)).all()
        }
        if any(charts[cid].account_code in CONTROL_ACCOUNT_CODES for cid in touched_chart_ids if cid in charts):
            raise ValueError(
                "Journal entries affecting Accounts Receivable or Accounts Payable must be reconciled through the party payment workflow."
            )

        mapped_financials = (
            FinancialAccount.query.filter(FinancialAccount.chart_account_id.in_(touched_chart_ids))
            .order_by(FinancialAccount.id.asc())
            .with_for_update()
            .populate_existing()
            .all()
        )
        for fa in mapped_financials:
            # Reversal swaps debit/credit, so net effect on asset account is sum(credit - debit) of original lines.
            delta = sum(
                (
                    money(line.credit_amount) - money(line.debit_amount)
                    for line in entry.lines
                    if line.account_id == fa.chart_account_id
                ),
                ZERO,
            )
            if delta != ZERO:
                AccountingService.apply_financial_account_delta(
                    fa, delta, label=f"reversal of journal #{entry.id}"
                )

        reversal = AccountingService.create_journal_entry(
            entry_date=entry_date,
            reference_type=ReferenceType.MANUAL,
            reference_id=entry.id,
            description=f"Reversal of journal #{entry.id}: {reason}",
            created_by_id=user_id,
            reversed_entry_id=entry.id,
            operation_type="reversal",
            lines=[
                {
                    "account_id": line.account_id,
                    "debit_amount": money(line.credit_amount),
                    "credit_amount": money(line.debit_amount),
                    "line_description": f"Reversal of journal #{entry.id}",
                }
                for line in entry.lines
            ],
        )

        result = {
            "id": reversal.id,
            "reversed_entry_id": entry.id,
            "journal_entry": AccountingService.serialize_journal_entry(reversal),
        }
        return AccountingService._finish_command(command, result)

    # ------------------------------------------------------------------
    # Financial Account Metadata & Transaction History Helpers
    # ------------------------------------------------------------------
    @staticmethod
    def next_cash_bank_chart_code(account_type: FinancialAccountType) -> str:
        existing = {
            code for (code,) in db.session.query(ChartOfAccount.account_code).all()
        }
        start = 1001 if account_type == FinancialAccountType.CASH else 1011
        for num in range(start, 1099):
            candidate = str(num)
            if candidate not in existing:
                return candidate
        for num in range(10000, 10999):
            candidate = str(num)
            if candidate not in existing:
                return candidate
        raise ValueError("Unable to allocate a dedicated chart account code for this Cash/Bank account.")

    @staticmethod
    @atomic_commerce
    def update_financial_account(account_id: int, payload: dict, user_id: int) -> dict:
        """Update permitted Cash/Bank metadata only. Never allows direct balance edits."""
        AccountingService._require_admin(user_id)
        account = (
            FinancialAccount.query.filter_by(id=account_id)
            .with_for_update()
            .populate_existing()
            .first()
        )
        if not account:
            raise LookupError("Financial account not found.")

        if "current_balance" in payload:
            requested = strict_money(
                payload["current_balance"], "current_balance", allow_zero=True, allow_negative=True
            )
            if requested != money(account.current_balance):
                raise ValueError(
                    "Current balance cannot be edited directly. Post a verified transaction or adjustment instead."
                )
        if "opening_balance" in payload:
            requested = strict_money(
                payload["opening_balance"], "opening_balance", allow_zero=True
            )
            if requested != money(account.opening_balance):
                raise ValueError("Opening balance is immutable and cannot be edited directly.")
        if "chart_account_id" in payload and parse_int(payload["chart_account_id"], "chart_account_id") != account.chart_account_id:
            raise ValueError("Linked chart account cannot be changed after account creation.")
        if "account_type" in payload and str(payload["account_type"]).strip().lower() != account.account_type.value:
            raise ValueError("Account type cannot be changed after account creation.")

        if "account_name" in payload:
            name = str(payload["account_name"] or "").strip()
            if not name:
                raise ValueError("account_name cannot be empty.")
            account.account_name = name
        if "bank_name" in payload:
            account.bank_name = str(payload["bank_name"]).strip() if payload["bank_name"] is not None else None
        if "account_number" in payload:
            account.account_number = (
                str(payload["account_number"]).strip() if payload["account_number"] is not None else None
            )
        if "is_active" in payload:
            account.is_active = bool(payload["is_active"])

        db.session.commit()
        expected, gl_balance, _ = AccountingService.financial_account_ledger_balance(account)
        return {
            "id": account.id,
            "account_name": account.account_name,
            "account_type": account.account_type.value,
            "chart_account_id": account.chart_account_id,
            "chart_account_code": account.chart_account.account_code if account.chart_account else None,
            "account_number": account.account_number,
            "bank_name": account.bank_name,
            "opening_balance": str(money(account.opening_balance)),
            "current_balance": str(money(account.current_balance)),
            "gl_balance": str(gl_balance),
            "expected_balance": str(expected),
            "opening_journal_id": account.opening_journal_id,
            "allow_overdraft": account.allow_overdraft,
            "is_active": account.is_active,
        }

    @staticmethod
    def _transaction_type_meta(entry: JournalEntry) -> tuple[str, str]:
        op = (entry.operation_type or "").lower()
        if entry.reversed_entry_id is not None or op == "reversal":
            return "reversal", "Reversal"
        if op == "cash_transfer":
            return "cash_transfer", "Transfer Money"
        if op == "owner_investment":
            return "owner_investment", "Owner Investment"
        if op == "owner_withdrawal":
            return "owner_withdrawal", "Owner Withdrawal"
        if op == "opening_balance":
            return "opening_balance", "Opening Balance"
        if op == "adjustment":
            return "adjustment", "Accounting Adjustment"
        if entry.reference_type == ReferenceType.CUSTOMER_PAYMENT or entry.customer_payment_id:
            return "customer_payment", "Customer Payment"
        if entry.reference_type == ReferenceType.SUPPLIER_PAYMENT or entry.supplier_payment_id:
            return "supplier_payment", "Supplier Payment"
        if entry.reference_type == ReferenceType.SALE or entry.sale_id:
            return "sale", "Sale / Bill"
        if entry.reference_type == ReferenceType.PURCHASE or entry.purchase_id:
            return "purchase", "Purchase"
        if entry.reference_type == ReferenceType.EXPENSE or entry.expense_id:
            return "expense", "Expense"
        return "manual_journal", "Journal Entry"

    @staticmethod
    def _transaction_summary_row(
        entry: JournalEntry,
        *,
        reversals_by_original: dict[int, int],
        financial_by_chart: dict[int, FinancialAccount],
    ) -> dict:
        tx_type, tx_label = AccountingService._transaction_type_meta(entry)
        amount = sum((money(line.debit_amount) for line in entry.lines), ZERO)
        reversal_id = reversals_by_original.get(entry.id)

        if entry.reversed_entry_id is not None:
            status = "reversal"
        elif reversal_id is not None:
            status = "reversed"
        else:
            status = "posted"

        # Determine human-friendly reference and account/party label.
        reference = f"JE-{entry.id:05d}"
        party_or_account = ""
        if entry.sale and entry.sale.invoice_number:
            reference = entry.sale.invoice_number
            party_or_account = entry.sale.customer.full_name if entry.sale.customer else "Walk-in Customer"
        elif entry.purchase and entry.purchase.invoice_number:
            reference = entry.purchase.invoice_number
            party_or_account = entry.purchase.supplier.supplier_name if entry.purchase.supplier else "Supplier"
        elif entry.customer_payment:
            reference = entry.customer_payment.reference_number or f"CPAY-{entry.customer_payment.id}"
            party_or_account = (
                f"{entry.customer_payment.customer.full_name} / {entry.customer_payment.account.account_name}"
                if entry.customer_payment.customer and entry.customer_payment.account
                else "Customer Payment"
            )
            if entry.customer_payment.cancelled_at and status == "posted":
                status = "reversed"
        elif entry.supplier_payment:
            reference = entry.supplier_payment.reference_number or f"SPAY-{entry.supplier_payment.id}"
            party_or_account = (
                f"{entry.supplier_payment.supplier.supplier_name} / {entry.supplier_payment.account.account_name}"
                if entry.supplier_payment.supplier and entry.supplier_payment.account
                else "Supplier Payment"
            )
            if entry.supplier_payment.cancelled_at and status == "posted":
                status = "reversed"
        elif entry.expense:
            reference = entry.expense.reference_number or f"EXP-{entry.expense.id}"
            party_or_account = (
                f"{entry.expense.expense_category_account.account_name} ({entry.expense.paid_from_account.account_name})"
                if entry.expense.expense_category_account and entry.expense.paid_from_account
                else "Expense"
            )
        else:
            touched_fas = [
                financial_by_chart[line.account_id].account_name
                for line in entry.lines
                if line.account_id in financial_by_chart
            ]
            if touched_fas:
                party_or_account = " / ".join(dict.fromkeys(touched_fas))
            else:
                names = [line.account.account_name for line in entry.lines if line.account]
                party_or_account = " / ".join(dict.fromkeys(names))[:80]

        # Determine whether this transaction can be reversed directly from Accounts.
        can_reverse = False
        reverse_kind = None
        reverse_target_id = None
        if status == "posted":
            if (
                entry.reference_type == ReferenceType.MANUAL
                and not any(
                    (
                        entry.sale_id,
                        entry.purchase_id,
                        entry.customer_payment_id,
                        entry.supplier_payment_id,
                        entry.expense_id,
                    )
                )
                and entry.operation_type != "opening_balance"
                and not any(
                    line.account and line.account.account_code in CONTROL_ACCOUNT_CODES
                    for line in entry.lines
                )
            ):
                can_reverse = True
                reverse_kind = "journal"
                reverse_target_id = entry.id
            elif (
                entry.customer_payment
                and not entry.customer_payment.cancelled_at
                and entry.customer_payment.source_journal_id == entry.id
            ):
                can_reverse = True
                reverse_kind = "customer_payment"
                reverse_target_id = entry.customer_payment.id
            elif (
                entry.supplier_payment
                and not entry.supplier_payment.cancelled_at
                and entry.supplier_payment.source_journal_id == entry.id
            ):
                can_reverse = True
                reverse_kind = "supplier_payment"
                reverse_target_id = entry.supplier_payment.id

        return {
            "id": entry.id,
            "date": entry.entry_date.isoformat(),
            "reference": reference,
            "transaction_type": tx_type,
            "transaction_type_label": tx_label,
            "account_or_party": party_or_account or "General Ledger",
            "description": entry.description or tx_label,
            "amount": str(amount),
            "status": status,
            "reversal_id": reversal_id,
            "reversed_entry_id": entry.reversed_entry_id,
            "can_reverse": can_reverse,
            "reverse_kind": reverse_kind,
            "reverse_target_id": reverse_target_id,
            "created_by_id": entry.created_by_id,
            "created_at": entry.created_at.isoformat() if entry.created_at else None,
        }

    @staticmethod
    def list_transactions(args) -> tuple[list[dict], dict]:
        """Return filtered posted transaction rows and summary from the General Ledger."""
        query = JournalEntry.query

        if args.get("date_from"):
            start = parse_date_value(args["date_from"], "date_from")
            query = query.filter(JournalEntry.entry_date >= start)
        if args.get("date_to"):
            end = parse_date_value(args["date_to"], "date_to")
            query = query.filter(JournalEntry.entry_date <= end)

        if args.get("account_id"):
            fa_id = parse_int(args["account_id"], "account_id")
            fa = db.session.get(FinancialAccount, fa_id)
            if fa:
                query = query.filter(
                    JournalEntry.lines.any(JournalEntryLine.account_id == fa.chart_account_id)
                )
            else:
                query = query.filter(
                    JournalEntry.lines.any(JournalEntryLine.account_id == fa_id)
                )

        sort_by = args.get("sort_by", "id")
        sort_order = args.get("sort_order", "desc").lower()
        if sort_by not in ("id", "date"):
            raise ValueError("sort_by must be id or date.")
        if sort_order not in ("asc", "desc"):
            raise ValueError("sort_order must be asc or desc.")
        primary_col = JournalEntry.entry_date if sort_by == "date" else JournalEntry.id
        if sort_order == "asc":
            query = query.order_by(primary_col.asc(), JournalEntry.id.asc())
        else:
            query = query.order_by(primary_col.desc(), JournalEntry.id.desc())

        entries = query.all()
        reversals_by_original = {
            orig_id: rev_id
            for rev_id, orig_id in db.session.query(
                JournalEntry.id, JournalEntry.reversed_entry_id
            )
            .filter(JournalEntry.reversed_entry_id.isnot(None))
            .all()
        }
        financial_by_chart = {
            fa.chart_account_id: fa for fa in FinancialAccount.query.all()
        }

        tx_filter = (args.get("transaction_type") or "").strip().lower()
        search = (args.get("search") or args.get("q") or "").strip().lower()

        rows = []
        total_amount = ZERO
        for entry in entries:
            row = AccountingService._transaction_summary_row(
                entry,
                reversals_by_original=reversals_by_original,
                financial_by_chart=financial_by_chart,
            )
            if tx_filter and row["transaction_type"] != tx_filter:
                continue
            if search:
                haystack = " ".join(
                    [
                        str(row["id"]),
                        row["date"],
                        row["reference"],
                        row["transaction_type_label"],
                        row["account_or_party"],
                        row["description"],
                        row["amount"],
                        row["status"],
                    ]
                ).lower()
                if search not in haystack:
                    continue
            rows.append(row)
            if row["status"] == "posted":
                total_amount += money(row["amount"])

        summary = {
            "records": len(rows),
            "posted_amount": str(money(total_amount)),
        }
        return rows, summary

    @staticmethod
    def get_transaction_detail(entry_id: int) -> dict:
        entry = db.session.get(JournalEntry, entry_id)
        if not entry:
            raise LookupError("Transaction journal entry not found.")
        reversals_by_original = {
            orig_id: rev_id
            for rev_id, orig_id in db.session.query(
                JournalEntry.id, JournalEntry.reversed_entry_id
            )
            .filter(JournalEntry.reversed_entry_id.isnot(None))
            .all()
        }
        financial_by_chart = {
            fa.chart_account_id: fa for fa in FinancialAccount.query.all()
        }
        summary = AccountingService._transaction_summary_row(
            entry,
            reversals_by_original=reversals_by_original,
            financial_by_chart=financial_by_chart,
        )
        creator = db.session.get(User, entry.created_by_id)
        audit = [
            {
                "event": "Posted",
                "at": entry.created_at.isoformat() if entry.created_at else entry.entry_date.isoformat(),
                "by": creator.full_name if creator else f"User #{entry.created_by_id}",
                "detail": entry.description or summary["transaction_type_label"],
            }
        ]
        if summary["reversed_entry_id"]:
            audit.append(
                {
                    "event": "Reverses Original Entry",
                    "at": entry.created_at.isoformat() if entry.created_at else entry.entry_date.isoformat(),
                    "by": creator.full_name if creator else f"User #{entry.created_by_id}",
                    "detail": f"Linked reversal of Journal #{summary['reversed_entry_id']}",
                }
            )
        if summary["reversal_id"]:
            rev = db.session.get(JournalEntry, summary["reversal_id"])
            rev_user = db.session.get(User, rev.created_by_id) if rev else None
            audit.append(
                {
                    "event": "Reversed",
                    "at": rev.created_at.isoformat() if rev and rev.created_at else None,
                    "by": rev_user.full_name if rev_user else None,
                    "detail": (rev.description if rev else "") or f"Reversed by Journal #{summary['reversal_id']}",
                }
            )
        return {
            **summary,
            "created_by": creator.full_name if creator else f"User #{entry.created_by_id}",
            "lines": AccountingService.serialize_journal_entry(entry)["lines"],
            "audit": audit,
        }

    # ------------------------------------------------------------------
    # Accounting Periods
    # ------------------------------------------------------------------
    @staticmethod
    def serialize_period(period: AccountingPeriod) -> dict:
        return {
            "id": period.id,
            "name": period.name,
            "start_date": period.start_date.isoformat(),
            "end_date": period.end_date.isoformat(),
            "is_closed": period.is_closed,
            "closed_at": period.closed_at.isoformat() if period.closed_at else None,
            "closed_by_id": period.closed_by_id,
            "audit_history": list(period.audit_history or []),
        }

    @staticmethod
    def list_periods() -> list[dict]:
        periods = AccountingPeriod.query.order_by(AccountingPeriod.start_date.desc(), AccountingPeriod.id.desc()).all()
        return [AccountingService.serialize_period(p) for p in periods]

    @staticmethod
    @atomic_commerce
    def create_period(payload: dict, user_id: int) -> dict:
        admin = AccountingService._require_admin(user_id)
        require_fields(payload, ["name", "start_date", "end_date"])
        name = str(payload["name"]).strip()
        start = parse_date_value(payload["start_date"], "start_date")
        end = parse_date_value(payload["end_date"], "end_date")
        if start > end:
            raise ValueError("start_date cannot be after end_date.")
        overlap = AccountingPeriod.query.filter(
            AccountingPeriod.start_date <= end,
            AccountingPeriod.end_date >= start,
        ).first()
        if overlap:
            raise ValueError(
                f"Accounting period overlaps with existing period '{overlap.name}' ({overlap.start_date} to {overlap.end_date})."
            )
        is_closed = bool(payload.get("is_closed", False))
        now = datetime.now(timezone.utc)
        reason = str(payload.get("reason") or "").strip()
        audit_entry = {
            "action": "created_closed" if is_closed else "created_open",
            "at": now.isoformat(),
            "user_id": user_id,
            "performed_by": admin.full_name,
            "reason": reason or None,
        }
        period = AccountingPeriod(
            name=name,
            start_date=start,
            end_date=end,
            is_closed=is_closed,
            closed_at=now if is_closed else None,
            closed_by_id=user_id if is_closed else None,
            audit_history=[audit_entry],
        )
        db.session.add(period)
        db.session.commit()
        return AccountingService.serialize_period(period)

    @staticmethod
    @atomic_commerce
    def set_period_closed(period_id: int, closed: bool, user_id: int, reason: str | None = None) -> dict:
        admin = AccountingService._require_admin(user_id)
        period = (
            AccountingPeriod.query.filter_by(id=period_id)
            .with_for_update()
            .populate_existing()
            .first()
        )
        if not period:
            raise LookupError("Accounting period not found.")
        cleaned_reason = str(reason or "").strip()
        if not closed and not cleaned_reason:
            raise ValueError("A reason is required to reopen a closed accounting period.")
        now = datetime.now(timezone.utc)
        period.is_closed = closed
        period.closed_at = now if closed else None
        period.closed_by_id = user_id if closed else None
        history = list(period.audit_history or [])
        history.append(
            {
                "action": "closed" if closed else "reopened",
                "at": now.isoformat(),
                "user_id": user_id,
                "performed_by": admin.full_name,
                "reason": cleaned_reason or None,
            }
        )
        period.audit_history = history
        db.session.commit()
        return AccountingService.serialize_period(period)

    # ------------------------------------------------------------------
    # Read-Only Reconciliation & Discrepancy Report
    # ------------------------------------------------------------------
    @staticmethod
    def reconcile_ledger() -> dict:
        """Reconcile stored/cached balances against the posted General Ledger.

        Strictly read-only: never modifies ambiguous historical transactions,
        never fabricates balancing entries, and never deletes records.
        """
        discrepancies: list[dict] = []

        # 1. Trial Balance & Per-Entry Balance Check
        unbalanced_entries: list[dict] = []
        total_debit = ZERO
        total_credit = ZERO
        for entry in JournalEntry.query.order_by(JournalEntry.id.asc()).all():
            entry_debit = sum((money(line.debit_amount) for line in entry.lines), ZERO)
            entry_credit = sum((money(line.credit_amount) for line in entry.lines), ZERO)
            total_debit += entry_debit
            total_credit += entry_credit
            if len(entry.lines) < 2 or entry_debit != entry_credit:
                issue = {
                    "type": "unbalanced_journal_entry",
                    "journal_entry_id": entry.id,
                    "entry_date": entry.entry_date.isoformat(),
                    "debit": str(entry_debit),
                    "credit": str(entry_credit),
                    "line_count": len(entry.lines),
                }
                unbalanced_entries.append(issue)
                discrepancies.append(issue)

        if total_debit != total_credit:
            discrepancies.append(
                {
                    "type": "trial_balance_out_of_balance",
                    "total_debit": str(total_debit),
                    "total_credit": str(total_credit),
                    "difference": str(total_debit - total_credit),
                }
            )

        # 2. Financial Accounts (Cash/Bank) Reconciliation
        financial_report: list[dict] = []
        for fa in FinancialAccount.query.order_by(FinancialAccount.id.asc()).all():
            expected_balance, gl_balance, unposted_opening = (
                AccountingService.financial_account_ledger_balance(fa)
            )
            stored_current = money(fa.current_balance)
            stored_opening = money(fa.opening_balance)
            difference = money(stored_current - expected_balance)

            if fa.chart_account and fa.chart_account.account_code in CONTROL_ACCOUNT_CODES:
                discrepancies.append(
                    {
                        "type": "invalid_financial_account_mapping",
                        "financial_account_id": fa.id,
                        "account_name": fa.account_name,
                        "chart_account_code": fa.chart_account.account_code,
                        "message": "FinancialAccount should not be mapped to a receivable/payable control account.",
                    }
                )
            if unposted_opening:
                discrepancies.append(
                    {
                        "type": "unposted_financial_opening_balance",
                        "financial_account_id": fa.id,
                        "account_name": fa.account_name,
                        "opening_balance": str(stored_opening),
                        "gl_balance": str(gl_balance),
                        "message": "Historical opening balance has no linked opening journal entry in the General Ledger.",
                    }
                )
            if difference != ZERO:
                discrepancies.append(
                    {
                        "type": "financial_account_balance_mismatch",
                        "financial_account_id": fa.id,
                        "account_name": fa.account_name,
                        "stored_current_balance": str(stored_current),
                        "expected_balance": str(expected_balance),
                        "gl_balance": str(gl_balance),
                        "difference": str(difference),
                    }
                )

            financial_report.append(
                {
                    "id": fa.id,
                    "account_name": fa.account_name,
                    "account_type": fa.account_type.value,
                    "chart_account_code": fa.chart_account.account_code if fa.chart_account else None,
                    "opening_balance": str(stored_opening),
                    "opening_journal_id": fa.opening_journal_id,
                    "stored_current_balance": str(stored_current),
                    "gl_balance": str(gl_balance),
                    "expected_balance": str(expected_balance),
                    "difference": str(difference),
                    "is_reconciled": difference == ZERO and not unposted_opening,
                }
            )

        # 3. Receivables Reconciliation (1100 vs Customer.current_balance vs Invoices & Advances)
        ar_chart = ChartOfAccount.query.filter_by(account_code="1100").first()
        ar_gl = AccountingService.chart_account_net_balance(ar_chart.id) if ar_chart else ZERO
        customers = Customer.query.order_by(Customer.id.asc()).all()
        total_customer_current = sum((money(c.current_balance) for c in customers), ZERO)
        total_unposted_customer_opening = sum(
            (money(c.opening_balance) for c in customers if c.opening_journal_id is None and not c.legacy_balance_migrated),
            ZERO,
        )

        customer_issues = 0
        for customer in customers:
            stored_opening = money(customer.opening_balance)
            stored_current = money(customer.current_balance)

            if customer.legacy_balance_migrated and customer.opening_journal_id is None and stored_opening != ZERO:
                customer_issues += 1
                discrepancies.append(
                    {
                        "type": "legacy_customer_opening_unverified",
                        "customer_id": customer.id,
                        "customer_name": customer.full_name,
                        "stored_opening_balance": str(stored_opening),
                        "stored_current_balance": str(stored_current),
                        "message": "Pre-migration customer balance was preserved in current_balance without fabricating a historical opening journal.",
                    }
                )
            elif not customer.legacy_balance_migrated and stored_opening != ZERO and customer.opening_journal_id is None:
                customer_issues += 1
                discrepancies.append(
                    {
                        "type": "unposted_customer_opening_balance",
                        "customer_id": customer.id,
                        "customer_name": customer.full_name,
                        "opening_balance": str(stored_opening),
                        "message": "Customer opening balance has no linked opening journal entry in the General Ledger.",
                    }
                )

            if not customer.legacy_balance_migrated:
                invoice_due = money(
                    db.session.query(func.coalesce(func.sum(Sale.balance_due), 0))
                    .filter(Sale.customer_id == customer.id, Sale.sale_status == "completed")
                    .scalar()
                    or ZERO
                )
                active_payments = CustomerPayment.query.filter(
                    CustomerPayment.customer_id == customer.id,
                    CustomerPayment.cancelled_at.is_(None),
                ).all()
                unallocated_advances = ZERO
                for payment in active_payments:
                    allocated = money(
                        db.session.query(func.coalesce(func.sum(PaymentAllocation.amount), 0))
                        .filter(PaymentAllocation.customer_payment_id == payment.id)
                        .scalar()
                        or ZERO
                    )
                    if payment.source_journal_id is None and payment.sale_id:
                        allocated = money(payment.amount)
                    unallocated_advances += money(payment.amount) - allocated
                expected_customer = money(stored_opening + invoice_due - unallocated_advances)
                if stored_current != expected_customer:
                    customer_issues += 1
                    discrepancies.append(
                        {
                            "type": "customer_subledger_mismatch",
                            "customer_id": customer.id,
                            "customer_name": customer.full_name,
                            "stored_current_balance": str(stored_current),
                            "expected_balance": str(expected_customer),
                            "opening_balance": str(stored_opening),
                            "invoice_balance_due": str(invoice_due),
                            "unallocated_advances": str(unallocated_advances),
                            "difference": str(money(stored_current - expected_customer)),
                        }
                    )

        ar_diff = money(total_customer_current - ar_gl)
        if ar_diff != ZERO:
            discrepancies.append(
                {
                    "type": "receivables_control_mismatch",
                    "ar_gl_balance": str(ar_gl),
                    "total_customer_current_balance": str(total_customer_current),
                    "unposted_customer_openings": str(total_unposted_customer_opening),
                    "difference": str(ar_diff),
                }
            )

        # 4. Payables Reconciliation (2000 vs Supplier.current_balance vs Invoices & Advances)
        ap_chart = ChartOfAccount.query.filter_by(account_code="2000").first()
        ap_gl = -AccountingService.chart_account_net_balance(ap_chart.id) if ap_chart else ZERO
        suppliers = Supplier.query.order_by(Supplier.id.asc()).all()
        total_supplier_current = sum((money(s.current_balance) for s in suppliers), ZERO)
        total_unposted_supplier_opening = sum(
            (money(s.opening_balance) for s in suppliers if s.opening_journal_id is None and not s.legacy_balance_migrated),
            ZERO,
        )

        supplier_issues = 0
        for supplier in suppliers:
            stored_opening = money(supplier.opening_balance)
            stored_current = money(supplier.current_balance)

            if supplier.legacy_balance_migrated and supplier.opening_journal_id is None and stored_opening != ZERO:
                supplier_issues += 1
                discrepancies.append(
                    {
                        "type": "legacy_supplier_opening_unverified",
                        "supplier_id": supplier.id,
                        "supplier_name": supplier.supplier_name,
                        "stored_opening_balance": str(stored_opening),
                        "stored_current_balance": str(stored_current),
                        "message": "Pre-migration supplier balance was preserved in current_balance without fabricating a historical opening journal.",
                    }
                )
            elif not supplier.legacy_balance_migrated and stored_opening != ZERO and supplier.opening_journal_id is None:
                supplier_issues += 1
                discrepancies.append(
                    {
                        "type": "unposted_supplier_opening_balance",
                        "supplier_id": supplier.id,
                        "supplier_name": supplier.supplier_name,
                        "opening_balance": str(stored_opening),
                        "message": "Supplier opening balance has no linked opening journal entry in the General Ledger.",
                    }
                )

            if not supplier.legacy_balance_migrated:
                invoice_due = money(
                    db.session.query(func.coalesce(func.sum(Purchase.balance_due), 0))
                    .filter(Purchase.supplier_id == supplier.id, Purchase.purchase_status == "completed")
                    .scalar()
                    or ZERO
                )
                active_payments = SupplierPayment.query.filter(
                    SupplierPayment.supplier_id == supplier.id,
                    SupplierPayment.cancelled_at.is_(None),
                ).all()
                unallocated_advances = ZERO
                for payment in active_payments:
                    allocated = money(
                        db.session.query(func.coalesce(func.sum(PaymentAllocation.amount), 0))
                        .filter(PaymentAllocation.supplier_payment_id == payment.id)
                        .scalar()
                        or ZERO
                    )
                    if payment.source_journal_id is None and payment.purchase_id:
                        allocated = money(payment.amount)
                    unallocated_advances += money(payment.amount) - allocated
                expected_supplier = money(stored_opening + invoice_due - unallocated_advances)
                if stored_current != expected_supplier:
                    supplier_issues += 1
                    discrepancies.append(
                        {
                            "type": "supplier_subledger_mismatch",
                            "supplier_id": supplier.id,
                            "supplier_name": supplier.supplier_name,
                            "stored_current_balance": str(stored_current),
                            "expected_balance": str(expected_supplier),
                            "opening_balance": str(stored_opening),
                            "invoice_balance_due": str(invoice_due),
                            "unallocated_advances": str(unallocated_advances),
                            "difference": str(money(stored_current - expected_supplier)),
                        }
                    )

        ap_diff = money(total_supplier_current - ap_gl)
        if ap_diff != ZERO:
            discrepancies.append(
                {
                    "type": "payables_control_mismatch",
                    "ap_gl_balance": str(ap_gl),
                    "total_supplier_current_balance": str(total_supplier_current),
                    "unposted_supplier_openings": str(total_unposted_supplier_opening),
                    "difference": str(ap_diff),
                }
            )

        # 5. Inventory Valuation Reconciliation (GL 1200 vs Item Weighted Average Stock Value)
        from app.models import Item

        inv_chart = ChartOfAccount.query.filter_by(account_code="1200").first()
        inv_gl = AccountingService.chart_account_net_balance(inv_chart.id) if inv_chart else ZERO
        inv_subledger = money(
            sum((money(item.stock_quantity * item.average_cost) for item in Item.query.all()), ZERO)
        )
        inv_diff = money(inv_gl - inv_subledger)
        if inv_diff != ZERO:
            discrepancies.append(
                {
                    "type": "inventory_control_mismatch",
                    "inventory_gl_balance": str(inv_gl),
                    "inventory_subledger_value": str(inv_subledger),
                    "difference": str(inv_diff),
                }
            )

        return {
            "is_reconciled": len(discrepancies) == 0,
            "discrepancy_count": len(discrepancies),
            "trial_balance": {
                "total_debit": str(total_debit),
                "total_credit": str(total_credit),
                "is_balanced": total_debit == total_credit and len(unbalanced_entries) == 0,
                "unbalanced_entries": unbalanced_entries,
            },
            "financial_accounts": financial_report,
            "receivables": {
                "gl_balance": str(ar_gl),
                "subledger_balance": str(total_customer_current),
                "difference": str(ar_diff),
                "is_reconciled": ar_diff == ZERO and customer_issues == 0,
            },
            "payables": {
                "gl_balance": str(ap_gl),
                "subledger_balance": str(total_supplier_current),
                "difference": str(ap_diff),
                "is_reconciled": ap_diff == ZERO and supplier_issues == 0,
            },
            "inventory": {
                "gl_balance": str(inv_gl),
                "subledger_value": str(inv_subledger),
                "difference": str(inv_diff),
                "is_reconciled": inv_diff == ZERO,
            },
            "discrepancies": discrepancies,
        }

    # ------------------------------------------------------------------
    # Module Journal Entry Builders (Bills, Purchases, Payments, Expenses)
    # ------------------------------------------------------------------
    @staticmethod
    def create_purchase_entry(purchase, created_by_id: int) -> JournalEntry:
        inventory_account = AccountingService.get_chart_account_by_code(SYSTEM_ACCOUNT_CODES["inventory"])
        ap_account = AccountingService.get_chart_account_by_code(SYSTEM_ACCOUNT_CODES["accounts_payable"])

        lines = [
            {
                "account_id": inventory_account.id,
                "debit_amount": purchase.total_amount,
                "credit_amount": ZERO,
                "line_description": "Inventory purchased",
            }
        ]

        if purchase.paid_amount > 0:
            payment_account: FinancialAccount = purchase.payment_account
            lines.append(
                {
                    "account_id": payment_account.chart_account_id,
                    "debit_amount": ZERO,
                    "credit_amount": purchase.paid_amount,
                    "line_description": "Cash/Bank payment for purchase",
                }
            )

        if purchase.balance_due > 0:
            lines.append(
                {
                    "account_id": ap_account.id,
                    "debit_amount": ZERO,
                    "credit_amount": purchase.balance_due,
                    "line_description": "Accounts payable created",
                }
            )

        return AccountingService.create_journal_entry(
            entry_date=local_business_date(purchase.purchase_date),
            reference_type=ReferenceType.PURCHASE,
            reference_id=purchase.id,
            description=f"Purchase entry #{purchase.id}",
            created_by_id=created_by_id,
            lines=lines,
            purchase_id=purchase.id,
        )

    @staticmethod
    def create_sale_entry(sale, created_by_id: int, sale_items: list | None = None) -> JournalEntry:
        ar_account = AccountingService.get_chart_account_by_code(SYSTEM_ACCOUNT_CODES["accounts_receivable"])
        sales_revenue_account = AccountingService.get_chart_account_by_code(SYSTEM_ACCOUNT_CODES["sales_revenue"])
        cogs_account = AccountingService.get_chart_account_by_code(SYSTEM_ACCOUNT_CODES["cogs"])
        inventory_account = AccountingService.get_chart_account_by_code(SYSTEM_ACCOUNT_CODES["inventory"])

        sale_item_rows = sale_items if sale_items is not None else sale.sale_items
        cogs_total = sum(
            (money(sale_item.quantity * sale_item.unit_cost_snapshot) for sale_item in sale_item_rows),
            ZERO,
        )

        lines = []

        if sale.paid_amount > 0:
            payment_account: FinancialAccount = sale.receipt_account
            lines.append(
                {
                    "account_id": payment_account.chart_account_id,
                    "debit_amount": sale.paid_amount,
                    "credit_amount": ZERO,
                    "line_description": "Cash/Bank received for sale",
                }
            )

        if sale.balance_due > 0:
            lines.append(
                {
                    "account_id": ar_account.id,
                    "debit_amount": sale.balance_due,
                    "credit_amount": ZERO,
                    "line_description": "Accounts receivable created",
                }
            )

        if sale.total_amount > 0:
            lines.append(
                {
                    "account_id": sales_revenue_account.id,
                    "debit_amount": ZERO,
                    "credit_amount": sale.total_amount,
                    "line_description": "Sales revenue recognized",
                }
            )

        if cogs_total > 0:
            lines.append(
                {
                    "account_id": cogs_account.id,
                    "debit_amount": cogs_total,
                    "credit_amount": ZERO,
                    "line_description": "Cost of goods sold recognized",
                }
            )
            lines.append(
                {
                    "account_id": inventory_account.id,
                    "debit_amount": ZERO,
                    "credit_amount": cogs_total,
                    "line_description": "Inventory reduced",
                }
            )

        if not lines:
            return None

        return AccountingService.create_journal_entry(
            entry_date=local_business_date(sale.sale_date),
            reference_type=ReferenceType.SALE,
            reference_id=sale.id,
            description=f"Sale entry #{sale.id}",
            created_by_id=created_by_id,
            lines=lines,
            sale_id=sale.id,
        )

    @staticmethod
    def reverse_sale_entry(sale, created_by_id: int) -> JournalEntry:
        from app.services.sale_service import SaleService

        entry = SaleService.effective_entry(sale)
        return AccountingService.create_journal_entry(
            entry_date=date.today(),
            reference_type=ReferenceType.SALE,
            reference_id=sale.id,
            sale_id=sale.id,
            created_by_id=created_by_id,
            reversed_entry_id=entry.id,
            operation_type="reversal",
            description=f"Bill {sale.invoice_number}: reversal of journal #{entry.id}",
            lines=[
                dict(
                    account_id=line.account_id,
                    debit_amount=line.credit_amount,
                    credit_amount=line.debit_amount,
                    line_description=f"Reversal of journal #{entry.id}",
                )
                for line in entry.lines
            ],
        )

    @staticmethod
    def reverse_purchase_entry(purchase, user_id=None) -> JournalEntry:
        from app.services.purchase_service import PurchaseService

        entry = PurchaseService.effective_entry(purchase)
        return AccountingService.create_journal_entry(
            entry_date=date.today(),
            reference_type=ReferenceType.PURCHASE,
            reference_id=purchase.id,
            purchase_id=purchase.id,
            reversed_entry_id=entry.id,
            operation_type="reversal",
            description=f"Purchase {purchase.invoice_number}: reversal of journal #{entry.id}",
            created_by_id=user_id or purchase.created_by_id,
            lines=[
                dict(
                    account_id=line.account_id,
                    debit_amount=line.credit_amount,
                    credit_amount=line.debit_amount,
                    line_description=f"Reversal of journal #{entry.id}",
                )
                for line in entry.lines
            ],
        )

    @staticmethod
    def create_customer_payment_entry(payment, created_by_id: int) -> JournalEntry:
        ar_account = AccountingService.get_chart_account_by_code(SYSTEM_ACCOUNT_CODES["accounts_receivable"])

        return AccountingService.create_journal_entry(
            entry_date=local_business_date(payment.payment_date),
            reference_type=ReferenceType.CUSTOMER_PAYMENT,
            reference_id=payment.id,
            description=f"Customer payment #{payment.id}",
            created_by_id=created_by_id,
            lines=[
                {
                    "account_id": payment.account.chart_account_id,
                    "debit_amount": payment.amount,
                    "credit_amount": ZERO,
                    "line_description": "Cash/Bank received",
                },
                {
                    "account_id": ar_account.id,
                    "debit_amount": ZERO,
                    "credit_amount": payment.amount,
                    "line_description": "Accounts receivable reduced",
                },
            ],
            customer_payment_id=payment.id,
        )

    @staticmethod
    def create_supplier_payment_entry(payment, created_by_id: int) -> JournalEntry:
        ap_account = AccountingService.get_chart_account_by_code(SYSTEM_ACCOUNT_CODES["accounts_payable"])

        return AccountingService.create_journal_entry(
            entry_date=local_business_date(payment.payment_date),
            reference_type=ReferenceType.SUPPLIER_PAYMENT,
            reference_id=payment.id,
            description=f"Supplier payment #{payment.id}",
            created_by_id=created_by_id,
            lines=[
                {
                    "account_id": ap_account.id,
                    "debit_amount": payment.amount,
                    "credit_amount": ZERO,
                    "line_description": "Accounts payable reduced",
                },
                {
                    "account_id": payment.account.chart_account_id,
                    "debit_amount": ZERO,
                    "credit_amount": payment.amount,
                    "line_description": "Cash/Bank paid",
                },
            ],
            supplier_payment_id=payment.id,
        )

    @staticmethod
    def create_expense_entry(expense, created_by_id: int) -> JournalEntry:
        return AccountingService.create_journal_entry(
            entry_date=expense.expense_date,
            reference_type=ReferenceType.EXPENSE,
            reference_id=expense.id,
            description=f"Expense entry #{expense.id}",
            created_by_id=created_by_id,
            lines=[
                {
                    "account_id": expense.expense_category_account_id,
                    "debit_amount": expense.amount,
                    "credit_amount": ZERO,
                    "line_description": expense.description,
                },
                {
                    "account_id": expense.paid_from_account.chart_account_id,
                    "debit_amount": ZERO,
                    "credit_amount": expense.amount,
                    "line_description": "Cash/Bank expense payment",
                },
            ],
            expense_id=expense.id,
        )

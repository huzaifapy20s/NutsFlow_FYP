from datetime import date, datetime, timezone
from decimal import Decimal
from app.services.transaction_service import atomic_commerce
from app.models import Expense, ExpenseAudit, FinancialAccount, ChartOfAccount, JournalEntry, db, ReferenceType
from app.services.accounting_service import AccountingService
from app.utils.validators import parse_date_value, parse_decimal, parse_int, require_fields


class ExpenseService:
    FIELDS = ("expense_date", "expense_category_account_id", "paid_from_account_id", "amount", "description", "reference_number", "notes")

    @staticmethod
    def values(expense):
        return {name: str(getattr(expense, name)) if name in ("expense_date", "amount") else getattr(expense, name) for name in ExpenseService.FIELDS}

    @staticmethod
    def serialize(expense):
        revision = db.session.query(db.func.max(ExpenseAudit.id)).filter_by(expense_id=expense.id).scalar() or 0
        return dict(id=expense.id, revision=revision, **ExpenseService.values(expense), status=expense.status,
            category=expense.expense_category_account.account_name, payment_account=expense.paid_from_account.account_name,
            payment_method=expense.paid_from_account.account_type.value, created_by_id=expense.created_by_id,
            created_by=expense.created_by.full_name, created_at=expense.created_at.isoformat(),
            cancelled_at=expense.cancelled_at.isoformat() if expense.cancelled_at else None,
            cancelled_by_id=expense.cancelled_by_id, cancellation_reason=expense.cancellation_reason,
            updated_at=expense.updated_at.isoformat())

    @staticmethod
    def validate(payload):
        require_fields(payload, ["expense_date", "expense_category_account_id", "paid_from_account_id", "amount", "description"])
        category = db.session.get(ChartOfAccount, parse_int(payload["expense_category_account_id"], "expense_category_account_id"))
        if not category or not category.is_active or category.account_type != "expense":
            raise ValueError("Select an active expense category.")
        account = FinancialAccount.query.filter_by(id=parse_int(payload["paid_from_account_id"], "paid_from_account_id")).with_for_update().first()
        if not account or not account.is_active or not account.chart_account.is_active:
            raise ValueError("Select an active payment account.")
        amount = parse_decimal(payload["amount"], "amount", allow_zero=False)
        if amount != amount.quantize(Decimal("0.01")):
            raise ValueError("Amount supports at most two decimal places.")
        return dict(expense_date=parse_date_value(payload["expense_date"], "expense_date"),
            expense_category_account_id=category.id, paid_from_account_id=account.id, amount=amount,
            description=payload["description"].strip(), reference_number=payload.get("reference_number"), notes=payload.get("notes")), account

    @staticmethod
    def audit(expense, action, user_id, old=None, reason=None, journal=None, reversal=None, original=None):
        db.session.add(ExpenseAudit(expense_id=expense.id, action=action, user_id=user_id,
            old_values=old, new_values={**ExpenseService.values(expense), "status":expense.status}, reason=reason,
            journal_id=journal.id if journal else None, reversal_id=reversal.id if reversal else None,
            original_journal_id=original.id if original else None))

    @staticmethod
    def effective_entry(expense):
        # Audit links identify the effective posting after every edit. Legacy
        # expenses have only their original journal; never manufacture history.
        audit = ExpenseAudit.query.filter_by(expense_id=expense.id).filter(ExpenseAudit.journal_id.isnot(None)).order_by(ExpenseAudit.id.desc()).first()
        if audit:
            entry = db.session.get(JournalEntry, audit.journal_id)
        else:
            entries = JournalEntry.query.filter_by(expense_id=expense.id).limit(2).all()
            entry = entries[0] if len(entries) == 1 else None
        if not entry or not entry.lines:
            raise ValueError("Original accounting entry is unavailable or ambiguous. Reconcile this legacy expense before changing its finances.")
        return entry

    @staticmethod
    def reverse(expense, entry, user_id):
        # Reverse actual posted lines, retaining their accounts and references.
        reversal = AccountingService.create_journal_entry(entry_date=date.today(), reference_type=ReferenceType.EXPENSE,
            reference_id=expense.id, expense_id=expense.id, created_by_id=user_id,
            reversed_entry_id=entry.id, operation_type="reversal",
            description=f"Expense #{expense.id}: reversal of journal #{entry.id}",
            lines=[dict(account_id=line.account_id, debit_amount=line.credit_amount,
                        credit_amount=line.debit_amount, line_description=f"Reversal of journal #{entry.id}") for line in entry.lines])
        accounts = FinancialAccount.query.filter(FinancialAccount.chart_account_id.in_([line.account_id for line in entry.lines])).order_by(FinancialAccount.id).with_for_update().all()
        for account in accounts:
            delta = sum((line.credit_amount-line.debit_amount for line in entry.lines if line.account_id == account.chart_account_id), Decimal("0"))
            AccountingService.apply_financial_account_delta(account, delta, label="expense reversal")
        return reversal

    @staticmethod
    @atomic_commerce
    def create_expense(payload, user_id):
        key = payload.get("request_key") or None
        if key:
            if not isinstance(key, str) or len(key) > 80:
                raise ValueError("Invalid request key.")
            previous = Expense.query.filter_by(request_key=key).first()
            if previous:
                if previous.created_by_id != user_id:
                    raise ValueError("Request key already used.")
                submitted, _ = ExpenseService.validate(payload)
                if any(getattr(previous, field) != value for field, value in submitted.items()):
                    raise ValueError("Request key was already used for different expense details.")
                return ExpenseService.serialize(previous)
        values, account = ExpenseService.validate(payload)
        if account.current_balance < values["amount"]:
            raise ValueError("Insufficient balance in the selected account.")
        expense = Expense(**values, created_by_id=user_id, request_key=key, status="posted")
        db.session.add(expense)
        db.session.flush()
        AccountingService.apply_financial_account_delta(account, -expense.amount, label="expense payment")
        journal = AccountingService.create_expense_entry(expense, user_id)
        ExpenseService.audit(expense, "created", user_id, journal=journal)
        db.session.commit()
        return ExpenseService.serialize(expense)

    @staticmethod
    def locked(expense_id):
        expense = Expense.query.filter_by(id=expense_id).with_for_update().populate_existing().first()
        if not expense:
            raise LookupError("Expense not found.")
        if expense.status != "posted":
            raise ValueError("Cancelled expenses cannot be changed.")
        return expense

    @staticmethod
    @atomic_commerce
    def update_expense(expense_id, payload, user_id):
        expense = ExpenseService.locked(expense_id)
        revision = db.session.query(db.func.max(ExpenseAudit.id)).filter_by(expense_id=expense.id).scalar() or 0
        if payload.get("expected_revision") != revision or payload.get("expected_updated_at") != expense.updated_at.isoformat():
            raise ValueError("Expense changed. Reload it before saving your changes.")
        old = ExpenseService.values(expense)
        merged = {**old, **payload}
        financial = (parse_date_value(merged["expense_date"], "expense_date") != expense.expense_date
            or parse_decimal(merged["amount"], "amount", allow_zero=False) != expense.amount
            or any(parse_int(merged[name], name) != getattr(expense, name) for name in ("expense_category_account_id", "paid_from_account_id")))
        if financial:
            values, account = ExpenseService.validate(merged)
        else:
            require_fields(merged, ["description"])
            values = {name:getattr(expense, name) for name in ExpenseService.FIELDS}
            values.update(description=merged["description"].strip(), notes=merged.get("notes"), reference_number=merged.get("reference_number"))
            account = None
        original = reversal = journal = None
        if financial:
            original = ExpenseService.effective_entry(expense)
            AccountingService.ensure_period_open(original.entry_date)
            reversal = ExpenseService.reverse(expense, original, user_id)
            if account.current_balance < values["amount"]:
                raise ValueError("Insufficient balance in the selected account.")
        for name, value in values.items():
            setattr(expense, name, value)
        db.session.flush()
        db.session.expire(expense, ["paid_from_account", "expense_category_account"])
        if financial:
            AccountingService.apply_financial_account_delta(account, -expense.amount, label="expense correction")
            journal = AccountingService.create_expense_entry(expense, user_id)
        ExpenseService.audit(expense, "corrected" if financial else "updated", user_id, old, journal=journal, reversal=reversal, original=original)
        db.session.commit()
        return ExpenseService.serialize(expense)

    @staticmethod
    @atomic_commerce
    def cancel_expense(expense_id, payload, user_id):
        expense = ExpenseService.locked(expense_id)
        reason = payload.get("reason", "").strip()
        options = ("Wrong expense entry", "Duplicate expense", "Payment cancelled", "Other")
        if reason not in options:
            raise ValueError("Select a cancellation reason.")
        if reason == "Other":
            explanation = payload.get("explanation", "").strip()
            if not explanation:
                raise ValueError("Please explain the cancellation reason.")
            reason += ": " + explanation
        old = ExpenseService.values(expense)
        entry = ExpenseService.effective_entry(expense)
        AccountingService.ensure_period_open(entry.entry_date)
        reversal = ExpenseService.reverse(expense, entry, user_id)
        expense.status = "cancelled"
        expense.cancelled_at = datetime.now(timezone.utc)
        expense.cancelled_by_id = user_id
        expense.cancellation_reason = reason
        ExpenseService.audit(expense, "cancelled", user_id, old, reason, reversal=reversal, original=entry)
        db.session.commit()
        return ExpenseService.serialize(expense)

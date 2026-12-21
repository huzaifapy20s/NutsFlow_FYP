"""Shared cash posting and invoice allocation service. Legacy records are opt-in."""
from datetime import date, datetime, time, timezone
from decimal import Decimal
import hashlib
import json
from app.models import (db, Customer, Supplier, CustomerPayment, SupplierPayment,
    FinancialAccount, Sale, Purchase, PaymentMethod, PaymentStatus, PaymentAllocation,
    PaymentCommand, JournalEntry, ReferenceType, User)
from app.services.transaction_service import atomic_commerce
from app.services.accounting_service import AccountingService, SYSTEM_ACCOUNT_CODES
from app.utils.validators import overdue_info, parse_decimal, parse_int, parse_date_value, require_fields

ZERO = Decimal("0.00")


class PaymentService:
    @staticmethod
    def invoice_history(kind, invoice_id):
        from sqlalchemy import or_
        model, _, invoices, _, invoice_key = PaymentService.config(kind)
        invoice = db.session.get(invoices, invoice_id)
        if not invoice: raise LookupError("Invoice not found.")
        allocations = PaymentAllocation.query.filter_by(**{invoice_key:invoice_id}).all()
        amounts = {}
        for allocation in allocations:
            key = getattr(allocation, f"{kind}_payment_id")
            amounts[key] = amounts.get(key, ZERO) + allocation.amount
        payments = model.query.filter(or_(model.id.in_(amounts), getattr(model, invoice_key) == invoice_id)).order_by(model.created_at, model.id).all()
        active = sum((amounts.get(p.id, p.amount) for p in payments if not p.cancelled_at), ZERO)
        initial = max(ZERO, invoice.paid_amount - active)
        count = sum(1 for p in payments if not p.cancelled_at) + int(initial > 0)
        events = []
        stamp = getattr(invoice, "sale_date" if kind == "customer" else "purchase_date")
        if initial:
            events.append(dict(id="initial", amount=str(initial), payment_date=stamp.astimezone(timezone.utc).date().isoformat(),
                recorded_at=invoice.created_at.isoformat(), status="active", account_name=(invoice.receipt_account if kind == "customer" else invoice.payment_account).account_name if (invoice.receipt_account if kind == "customer" else invoice.payment_account) else "Original invoice account",
                reference="Payment at invoice", user=invoice.created_by.full_name, notes="Recorded with the invoice"))
        for payment in payments:
            journal = db.session.get(JournalEntry, payment.source_journal_id) if payment.source_journal_id else None
            events.append(dict(id=payment.id, amount=str(amounts.get(payment.id, payment.amount)),
                payment_date=journal.entry_date.isoformat() if journal else payment.payment_date.astimezone(timezone.utc).date().isoformat(),
                recorded_at=payment.created_at.isoformat(), status="reversed" if payment.cancelled_at else "active",
                reversed_at=payment.cancelled_at.isoformat() if payment.cancelled_at else None,
                account_name=payment.account.account_name, reference=payment.reference_number or f"Payment #{payment.id}",
                user=payment.created_by.full_name, notes=payment.cancellation_reason if payment.cancelled_at else payment.notes))
        return dict(invoice_number=invoice.invoice_number, total_amount=str(invoice.total_amount), paid_amount=str(invoice.paid_amount),
            balance_due=str(invoice.balance_due), payment_count=count,
            paid_later=invoice.payment_status == PaymentStatus.PAID and active > ZERO and getattr(invoice, "sale_status" if kind == "customer" else "purchase_status") == "completed",
            paid_in_installments=invoice.payment_status == PaymentStatus.PAID and count > 1, payments=events)

    @staticmethod
    def invoice_summary(kind, invoice_id):
        history = PaymentService.invoice_history(kind, invoice_id)
        return {key:history[key] for key in ("payment_count", "paid_in_installments", "paid_later")}

    @staticmethod
    def config(kind):
        if kind == "customer": return CustomerPayment, Customer, Sale, "customer_id", "sale_id"
        if kind == "supplier": return SupplierPayment, Supplier, Purchase, "supplier_id", "purchase_id"
        raise ValueError("Payment kind must be customer or supplier.")

    @staticmethod
    def command(payload, user_id, action):
        user = db.session.get(User, user_id)
        if not user or not user.is_active or user.role != "admin":
            raise PermissionError("Only an active admin can manage payments.")
        require_fields(payload, ["request_key"])
        for field, limit in (("reference_number", 100), ("notes", 10000), ("verification_note", 10000), ("reason", 10000)):
            value = payload.get(field)
            if value is not None and (not isinstance(value, str) or len(value) > limit):
                raise ValueError(f"{field} must be text with at most {limit} characters.")
        key = payload["request_key"]
        if not isinstance(key, str) or len(key) > 80: raise ValueError("Invalid request_key (maximum 80 characters).")
        fingerprint = hashlib.sha256(json.dumps([action, payload], sort_keys=True).encode()).hexdigest()
        existing = PaymentCommand.query.filter_by(request_key=key).first()
        if existing:
            if existing.fingerprint != fingerprint or existing.user_id != user_id:
                raise ValueError("Request key already used for a different payment operation.")
            return existing, True
        command = PaymentCommand(request_key=key, fingerprint=fingerprint, user_id=user_id, result={})
        db.session.add(command); db.session.flush()
        return command, False

    @staticmethod
    def finish(command, payment, kind, *, commit=True):
        db.session.flush()
        result = PaymentService.serialize(payment, kind)
        command.result = result
        if commit:
            db.session.commit()
        return result

    @staticmethod
    def allocations(payment, kind):
        return PaymentAllocation.query.filter_by(**{f"{kind}_payment_id":payment.id}).order_by(PaymentAllocation.id).all()

    @staticmethod
    def serialize(payment, kind):
        _, _, _, party_key, invoice_key = PaymentService.config(kind)
        rows = PaymentService.allocations(payment, kind)
        used = sum((a.amount for a in rows), ZERO)
        if payment.source_journal_id is None and getattr(payment, invoice_key): used = payment.amount
        return dict(id=payment.id, kind=kind, **{party_key:getattr(payment, party_key)},
            account_id=payment.account_id, account_name=payment.account.account_name,
            payment_date=payment.payment_date.isoformat(), amount=str(payment.amount),
            allocated_amount=str(used), unallocated_amount=str(ZERO if payment.cancelled_at else payment.amount-used),
            payment_method=payment.payment_method.value, reference_number=payment.reference_number,
            notes=payment.notes, source_journal_id=payment.source_journal_id,
            verification_note=payment.verification_note, status="cancelled" if payment.cancelled_at else "active",
            created_by_id=payment.created_by_id, cancelled_by_id=payment.cancelled_by_id,
            cancelled_at=payment.cancelled_at.isoformat() if payment.cancelled_at else None,
            reversal_id=payment.reversal_id, cancellation_reason=payment.cancellation_reason,
            allocations=[dict(id=a.id, invoice_id=getattr(a, invoice_key), amount=str(a.amount),
                created_at=a.created_at.isoformat(), user_id=a.user_id) for a in rows])

    @staticmethod
    def invoice_status(invoice):
        invoice.payment_status = PaymentStatus.PAID if not invoice.balance_due else PaymentStatus.PARTIAL if invoice.paid_amount else PaymentStatus.UNPAID

    @staticmethod
    def apply_allocations(payment, kind, rows, user_id):
        _, _, model, party_key, invoice_key = PaymentService.config(kind)
        if not isinstance(rows, list): raise ValueError("allocations must be a list.")
        parsed = []
        for row in rows:
            if not isinstance(row, dict): raise ValueError("Each allocation needs invoice_id and amount.")
            parsed.append((parse_int(row.get("invoice_id"), "invoice_id"), parse_decimal(row.get("amount"), "allocation amount", allow_zero=False)))
        if len({i for i, _ in parsed}) != len(parsed): raise ValueError("Duplicate invoice in allocation request.")
        used = sum((a.amount for a in PaymentService.allocations(payment, kind)), ZERO)
        if used + sum((a for _, a in parsed), ZERO) > payment.amount: raise ValueError("Allocations exceed available payment / advance.")
        for invoice_id, amount in sorted(parsed):
            invoice = model.query.filter_by(id=invoice_id).with_for_update().populate_existing().first()
            if not invoice: raise LookupError("Invoice not found.")
            if getattr(invoice, party_key) != getattr(payment, party_key): raise ValueError("Invoice belongs to another party.")
            if getattr(invoice, "sale_status" if kind == "customer" else "purchase_status") != "completed": raise ValueError("Cannot pay a cancelled invoice.")
            if amount > invoice.balance_due: raise ValueError("Allocation exceeds invoice outstanding amount.")
            invoice.paid_amount += amount; invoice.balance_due -= amount
            PaymentService.invoice_status(invoice)
            db.session.add(PaymentAllocation(**{f"{kind}_payment_id":payment.id, invoice_key:invoice.id}, amount=amount, user_id=user_id))
        db.session.flush()

    @staticmethod
    def account(payload):
        require_fields(payload, ["account_id"])
        account = FinancialAccount.query.filter_by(id=parse_int(payload["account_id"], "account_id")).with_for_update().populate_existing().first()
        if not account or not account.is_active: raise LookupError("Financial account not found or inactive.")
        if account.account_type not in ("cash", "bank") or not account.chart_account.is_active: raise ValueError("Select an active Cash or Bank account.")
        if account.chart_account.account_type != "asset" or account.chart_account.account_code in SYSTEM_ACCOUNT_CODES.values():
            raise ValueError("Cash / Bank must have its own asset chart account, separate from control, stock and profit accounts.")
        return account

    @staticmethod
    @atomic_commerce
    def create(kind, payload, user_id, *, _commit=True):
        model, party_model, _, party_key, invoice_key = PaymentService.config(kind)
        command, replay = PaymentService.command(payload, user_id, ["create", kind])
        if replay:
            result = command.result
            if _commit: db.session.commit()
            return result
        require_fields(payload, [party_key, "amount", "payment_date"])
        party = party_model.query.filter_by(id=parse_int(payload[party_key], party_key)).with_for_update().populate_existing().first()
        if not party or not party.is_active: raise LookupError("Party not found or inactive.")
        account = PaymentService.account(payload)
        amount = parse_decimal(payload["amount"], "amount", allow_zero=False)
        stamp = parse_date_value(payload["payment_date"], "payment_date")
        if stamp > date.today(): raise ValueError("Payment date cannot be in the future.")
        method = PaymentMethod(payload.get("payment_method") or ("cash" if account.account_type == "cash" else "bank_transfer"))
        if (method == PaymentMethod.CASH) != (account.account_type == "cash"): raise ValueError("Payment method must match the Cash / Bank account.")
        rows = payload.get("allocations", [])
        if payload.get(invoice_key):
            if rows: raise ValueError("Use invoice ID or allocations, not both.")
            rows = [dict(invoice_id=payload[invoice_key], amount=str(amount))]
        payment = model(**{party_key:party.id}, account_id=account.id, amount=amount,
            payment_date=datetime.combine(stamp, time.min, tzinfo=timezone.utc), payment_method=method,
            reference_number=payload.get("reference_number"), notes=payload.get("notes"), created_by_id=user_id)
        db.session.add(payment); db.session.flush()
        PaymentService.apply_allocations(payment, kind, rows, user_id)
        used = sum((a.amount for a in PaymentService.allocations(payment, kind)), ZERO)
        if used < amount and payload.get("allow_advance") is not True: raise ValueError("Confirm unallocated amount as an advance.")
        if kind == "supplier" and account.current_balance < amount: raise ValueError("Insufficient balance in the selected payment account.")
        AccountingService.apply_financial_account_delta(
            account, amount if kind == "customer" else -amount, label=f"{kind} payment"
        )
        party.current_balance -= amount
        posting = AccountingService.create_customer_payment_entry if kind == "customer" else AccountingService.create_supplier_payment_entry
        payment.source_journal_id = posting(payment, created_by_id=user_id).id
        return PaymentService.finish(command, payment, kind, commit=_commit)

    @staticmethod
    def create_customer_payment(payload, user_id): return PaymentService.create("customer", payload, user_id)

    @staticmethod
    def create_supplier_payment(payload, user_id): return PaymentService.create("supplier", payload, user_id)

    @staticmethod
    def payment(kind, payment_id):
        model, *_ = PaymentService.config(kind)
        payment = model.query.filter_by(id=payment_id).with_for_update().populate_existing().first()
        if not payment: raise LookupError("Payment not found.")
        if payment.cancelled_at: raise ValueError("Payment is cancelled.")
        if not payment.source_journal_id: raise ValueError("Legacy payment needs accounting reconciliation before modification.")
        return payment

    @staticmethod
    @atomic_commerce
    def allocate(kind, payment_id, payload, user_id):
        command, replay = PaymentService.command(payload, user_id, ["allocate", kind, payment_id])
        if replay:
            result = command.result
            db.session.commit()
            return result
        payment = PaymentService.payment(kind, payment_id)
        require_fields(payload, ["allocations"])
        PaymentService.apply_allocations(payment, kind, payload["allocations"], user_id)
        return PaymentService.finish(command, payment, kind)

    @staticmethod
    @atomic_commerce
    def adopt_journal(kind, payload, user_id):
        """Verify exact tagged two-line journal; cash reconciliation needs admin evidence."""
        command, replay = PaymentService.command(payload, user_id, ["adopt", kind])
        if replay:
            result = command.result
            db.session.commit()
            return result
        model, party_model, _, party_key, invoice_key = PaymentService.config(kind)
        require_fields(payload, [party_key, "journal_id", "verification_note"])
        if payload.get("verified_cash_posting") is not True: raise ValueError("Verify historical cash/bank posting and balances first.")
        party = db.session.get(party_model, parse_int(payload[party_key], party_key))
        if not party: raise LookupError("Party not found.")
        account = PaymentService.account(payload)
        journal = JournalEntry.query.filter_by(id=parse_int(payload["journal_id"], "journal_id")).with_for_update().populate_existing().first()
        if not journal: raise LookupError("Journal not found.")
        if model.query.filter_by(source_journal_id=journal.id).first(): raise ValueError("Journal already linked to a payment.")
        manual = journal.reference_type == ReferenceType.MANUAL
        payment = None
        if len(journal.lines) != 2: raise ValueError("Journal is not an unambiguous two-line party payment.")
        if manual:
            if journal.reference_id != party.id or any((journal.sale_id, journal.purchase_id, journal.customer_payment_id, journal.supplier_payment_id, journal.expense_id)):
                raise ValueError("Journal is not an unambiguous standalone manual party payment.")
        else:
            expected = ReferenceType.CUSTOMER_PAYMENT if kind == "customer" else ReferenceType.SUPPLIER_PAYMENT
            payment_id = getattr(journal, f"{kind}_payment_id")
            payment = model.query.filter_by(id=payment_id).with_for_update().populate_existing().first() if payment_id else None
            if journal.reference_type != expected or not payment or journal.reference_id != payment.id or payment.source_journal_id or payment.cancelled_at or getattr(payment, invoice_key) or PaymentService.allocations(payment, kind):
                raise ValueError("Existing payment is already allocated or needs separate reconciliation.")
            if getattr(payment, party_key) != party.id or payment.account_id != account.id or payment.payment_date.date() != journal.entry_date:
                raise ValueError("Existing payment party, date or account does not match.")
            if len(payment.journal_entries) != 1 or any((journal.sale_id, journal.purchase_id, journal.expense_id, getattr(journal, "supplier_payment_id" if kind == "customer" else "customer_payment_id"))):
                raise ValueError("Existing payment journal history is ambiguous.")
        control = AccountingService.get_chart_account_by_code("1100" if kind == "customer" else "2000")
        pl = [l for l in journal.lines if l.account_id == control.id and (not manual or l.line_description == f"manual_gje:{kind}:{party.id}")]
        cl = [l for l in journal.lines if l.account_id == account.chart_account_id and (not manual or l.line_description == f"manual_gje_offset:{kind}:{party.id}")]
        if len(pl) != 1 or len(cl) != 1: raise ValueError("Journal accounts or party tags do not match.")
        pl, cl = pl[0], cl[0]
        amount = pl.credit_amount if kind == "customer" else pl.debit_amount
        if amount <= 0 or (pl.debit_amount if kind == "customer" else pl.credit_amount) or (cl.debit_amount if kind == "customer" else cl.credit_amount) != amount or (cl.credit_amount if kind == "customer" else cl.debit_amount):
            raise ValueError("Journal is not a balanced payment in the expected direction.")
        if "revers" in (journal.description or "").lower(): raise ValueError("Reversal journal requires manual reconciliation.")
        if payment:
            if payment.amount != amount: raise ValueError("Existing payment amount does not match the journal.")
            payment.source_journal_id = journal.id
            payment.verification_note = payload["verification_note"].strip()
        else:
            payment = model(**{party_key:party.id}, account_id=account.id, amount=amount,
                payment_date=datetime.combine(journal.entry_date, time.min, tzinfo=timezone.utc),
                payment_method=PaymentMethod.CASH if account.account_type == "cash" else PaymentMethod.BANK_TRANSFER,
                reference_number=f"Journal #{journal.id}", source_journal_id=journal.id,
                verification_note=payload["verification_note"].strip(), created_by_id=user_id)
            db.session.add(payment)
        db.session.flush()
        PaymentService.apply_allocations(payment, kind, payload.get("allocations", []), user_id)
        return PaymentService.finish(command, payment, kind)

    @staticmethod
    @atomic_commerce
    def cancel(kind, payment_id, payload, user_id, *, _commit=True):
        command, replay = PaymentService.command(payload, user_id, ["cancel", kind, payment_id])
        if replay:
            result = command.result
            if _commit: db.session.commit()
            return result
        require_fields(payload, ["reason"])
        payment = PaymentService.payment(kind, payment_id)
        _, party_model, invoice_model, party_key, invoice_key = PaymentService.config(kind)
        party = party_model.query.filter_by(id=getattr(payment, party_key)).with_for_update().populate_existing().one()
        account = FinancialAccount.query.filter_by(id=payment.account_id).with_for_update().populate_existing().one()
        if kind == "customer" and account.current_balance < payment.amount: raise ValueError("Insufficient balance to reverse receipt.")
        for allocation in PaymentService.allocations(payment, kind):
            invoice = invoice_model.query.filter_by(id=getattr(allocation, invoice_key)).with_for_update().populate_existing().one()
            if invoice.paid_amount < allocation.amount: raise ValueError("Reconcile invoice payment history before reversal.")
            invoice.paid_amount -= allocation.amount; invoice.balance_due += allocation.amount
            PaymentService.invoice_status(invoice)
        entry = db.session.get(JournalEntry, payment.source_journal_id)
        AccountingService.ensure_period_open(entry.entry_date)
        reversal = AccountingService.create_journal_entry(entry_date=date.today(),
            reference_type=ReferenceType.CUSTOMER_PAYMENT if kind == "customer" else ReferenceType.SUPPLIER_PAYMENT,
            reference_id=payment.id, created_by_id=user_id, reversed_entry_id=entry.id, operation_type="reversal",
            description=f"Reversal of payment journal #{entry.id}: {payload['reason']}",
            **{f"{kind}_payment_id":payment.id},
            lines=[dict(account_id=l.account_id, debit_amount=l.credit_amount, credit_amount=l.debit_amount,
                line_description=f"Reversal of journal #{entry.id}") for l in entry.lines])
        AccountingService.apply_financial_account_delta(
            account, -payment.amount if kind == "customer" else payment.amount, label=f"{kind} payment reversal"
        )
        party.current_balance += payment.amount
        payment.cancelled_at = datetime.now(timezone.utc); payment.cancelled_by_id = user_id
        payment.cancellation_reason = payload["reason"].strip(); payment.reversal_id = reversal.id
        return PaymentService.finish(command, payment, kind, commit=_commit)

    @staticmethod
    def linked_amounts(kind, payments):
        _, _, _, _, invoice_key = PaymentService.config(kind)
        totals = {}
        for p in payments:
            if p.cancelled_at: continue
            rows = PaymentService.allocations(p, kind)
            pairs = [(getattr(a, invoice_key), a.amount) for a in rows] if rows else [(getattr(p, invoice_key), p.amount)]
            for invoice_id, amount in pairs:
                if invoice_id: totals[invoice_id] = totals.get(invoice_id, ZERO) + amount
        return totals

    @staticmethod
    def guard_invoice(kind, invoice_id):
        model, _, _, _, invoice_key = PaymentService.config(kind)
        linked = PaymentAllocation.query.join(model, getattr(PaymentAllocation, f"{kind}_payment_id") == model.id).filter(
            getattr(PaymentAllocation, invoice_key) == invoice_id, model.cancelled_at.is_(None)).first()
        if linked: raise ValueError("Resolve linked invoice payments before editing or cancelling this invoice.")

    @staticmethod
    def context(kind, party_id):
        model, party_model, invoices, party_key, _ = PaymentService.config(kind)
        party = db.session.get(party_model, party_id)
        if not party: raise LookupError("Party not found.")
        rows = invoices.query.filter_by(**{party_key:party_id}).filter(
            getattr(invoices, "sale_status" if kind == "customer" else "purchase_status") == "completed").order_by(invoices.id).all()
        payments = model.query.filter_by(**{party_key:party_id}).order_by(model.payment_date.desc(), model.id.desc()).all()
        return dict(party_balance=str(party.current_balance), party_opening_balance=str(party.opening_balance),
            invoices=[dict(id=i.id, invoice_number=i.invoice_number,
            **overdue_info(i.due_date, i.balance_due, is_completed=True),
            total_amount=str(i.total_amount), paid_amount=str(i.paid_amount), balance_due=str(i.balance_due),
            payment_status=i.payment_status.value) for i in rows], payments=[PaymentService.serialize(p, kind) for p in payments])

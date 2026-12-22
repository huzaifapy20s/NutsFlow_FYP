from decimal import Decimal
from datetime import date, datetime, timezone
import hashlib
import json
from app.models import SaleAudit, JournalEntry, StockMovement, MovementType, ReferenceType

from app.models import Customer, FinancialAccount, Item, PaymentStatus, Sale, SaleItem, SaleStatus, db
from app.models.enums import PaymentMethod as PaymentMethodEnum, FinancialAccountType
from sqlalchemy import case
from app.models import ChartOfAccount
from app.services.accounting_service import AccountingService
from app.services.inventory_service import InventoryService
from app.services.invoice_number_service import InvoiceNumberService
from app.services.catalog_service import snapshot, serialize_snapshot
from app.services.uom_service import calculate_line, serialize_line, money
from app.services.transaction_service import atomic_commerce, lock_items
from app.utils.validators import overdue_info, parse_decimal, parse_int, parse_optional_due_date, require_fields


class SaleService:
    @staticmethod
    def resolve_receipt_account(payment_method, receipt_account_id=None):
        account_type = {"cash": FinancialAccountType.CASH, "bank_transfer": FinancialAccountType.BANK}.get(payment_method)
        if receipt_account_id:
            receipt_account = FinancialAccount.query.filter_by(id=parse_int(receipt_account_id, "receipt_account_id")).with_for_update().first()
        elif account_type:
            code = "1000" if account_type == FinancialAccountType.CASH else "1010"
            receipt_account = (FinancialAccount.query.join(ChartOfAccount, FinancialAccount.chart_account_id == ChartOfAccount.id)
                .filter(FinancialAccount.is_active.is_(True), FinancialAccount.account_type == account_type, ChartOfAccount.is_active.is_(True))
                .order_by(case((ChartOfAccount.account_code == code, 0), else_=1), FinancialAccount.id.asc())
                .with_for_update(of=FinancialAccount).first())
        else:
            raise ValueError("receipt_account_id is required when paid_amount is greater than zero.")
        if not receipt_account or not receipt_account.is_active:
            label = "Cash" if account_type == FinancialAccountType.CASH else "Bank" if account_type == FinancialAccountType.BANK else "Receipt"
            raise LookupError(f"No active {label} account is configured. Add an account in Accounts first.")
        if account_type and receipt_account.account_type != account_type:
            raise ValueError("Receipt account must match the selected Cash or Bank payment method.")

        return receipt_account

    @staticmethod
    def _generate_invoice_number() -> str:
        return InvoiceNumberService.generate(Sale, "SINV")

    @staticmethod
    def _build_sale_item_instances(sale_items_data: list) -> tuple[Decimal, list]:
        """Build SaleItem ORM objects and subtotal from API rows (create / update)."""
        if not isinstance(sale_items_data, list) or not sale_items_data:
            raise ValueError("sale_items must be a non-empty list.")
        subtotal = Decimal("0.00")
        sale_item_objects: list = []

        for row in sale_items_data:
            require_fields(row, ["item_id"])
        locked = lock_items([row["item_id"] for row in sale_items_data])
        for row in sale_items_data:
            require_fields(row, ["item_id"])
            item = locked.get(parse_int(row["item_id"], "item_id"))
            if not item or not item.is_sellable:
                raise LookupError("One or more items were not found or inactive.")

            values = calculate_line(item, row)
            subtotal += values["line_total"]
            sale_item_objects.append(SaleItem(
                item_id=item.id, quantity=values["quantity"], unit_price=values["rate"],
                unit_cost_snapshot=item.average_cost,
                **snapshot(item),
                **{key: values[key] for key in ("line_total", "entered_quantity", "actual_measured_quantity",
                    "selected_unit", "base_unit", "conversion_factor", "pricing_unit", "selling_mode", "requested_amount")},
            ))

        return (subtotal, sale_item_objects)

    @staticmethod
    @atomic_commerce
    def create_sale(payload: dict, user_id: int) -> dict:
        require_fields(payload, ["sale_items"])
        key = payload.get("request_key") or None
        fingerprint = hashlib.sha256(json.dumps(
            {name: value for name, value in payload.items() if name != "request_key"},
            sort_keys=True, default=str, separators=(",", ":")
        ).encode()).hexdigest() if key else None
        if key:
            if not isinstance(key, str) or len(key)>80: raise ValueError("Invalid request key.")
            existing = Sale.query.filter_by(request_key=key).first()
            if existing:
                if existing.created_by_id != user_id: raise ValueError("Request key already used.")
                creation = SaleAudit.query.filter_by(sale_id=existing.id,action="created").first()
                if not creation or creation.new_values.get("request_fingerprint") != fingerprint:
                    raise ValueError("This request already saved a different bill. Reload before creating another bill.")
                return SaleService.serialize_sale(existing)

        customer = None
        if payload.get("customer_id"):
            customer = Customer.query.get(parse_int(payload["customer_id"], "customer_id"))
            if not customer or not customer.is_active:
                raise LookupError("Customer not found or inactive.")

        sale_items_data = payload["sale_items"]
        subtotal, sale_item_objects = SaleService._build_sale_item_instances(sale_items_data)

        discount_amount = parse_decimal(payload.get("discount_amount", 0), "discount_amount")
        tax_amount = parse_decimal(payload.get("tax_amount", 0), "tax_amount")
        paid_amount = parse_decimal(payload.get("paid_amount", 0), "paid_amount")
        payment_method = payload.get("payment_method")
        receipt_account_id = payload.get("receipt_account_id")

        receipt_account = None
        if paid_amount > 0:
            receipt_account = SaleService.resolve_receipt_account(payment_method, receipt_account_id)

        total_amount = (subtotal - discount_amount + tax_amount).quantize(Decimal("0.01"))
        if total_amount < 0:
            raise ValueError("Discount cannot exceed the subtotal plus tax.")
        if paid_amount > total_amount:
            raise ValueError("paid_amount cannot exceed total_amount.")

        balance_due = (total_amount - paid_amount).quantize(Decimal("0.01"))
        if balance_due > 0 and not customer:
            raise ValueError("A customer is required for credit or partial sales.")

        payment_status = PaymentStatus.UNPAID
        if paid_amount == total_amount and total_amount > 0:
            payment_status = PaymentStatus.PAID
        elif paid_amount > 0:
            payment_status = PaymentStatus.PARTIAL

        invoice_number = SaleService._generate_invoice_number()
        due_date = parse_optional_due_date(payload.get("due_date"), date.today())

        sale = Sale(
            invoice_number=invoice_number, request_key=key,
            sale_date=datetime.now().astimezone(),
            customer_id=customer.id if customer else None,
            receipt_account_id=receipt_account.id if receipt_account else None,
            due_date=due_date,
            subtotal=subtotal,
            discount_amount=discount_amount,
            tax_amount=tax_amount,
            total_amount=total_amount,
            paid_amount=paid_amount,
            balance_due=balance_due,
            payment_status=payment_status,
            sale_status=SaleStatus.COMPLETED,
            payment_method=payment_method,
            notes=payload.get("notes"),
            created_by_id=user_id,
        )

        db.session.add(sale)
        db.session.flush()

        for sale_item in sale_item_objects:
            sale_item.sale_id = sale.id
            db.session.add(sale_item)

        db.session.flush()

        # Apply stock deduction for all items in this new sale
        InventoryService.apply_sale_stock(sale, sale.sale_items, user_id)

        if receipt_account and paid_amount > 0:
            AccountingService.apply_financial_account_delta(receipt_account, paid_amount, label="sale receipt")

        # Update customer current balance for outstanding amount (opening_balance stays immutable)
        if customer and balance_due > 0:
            customer.current_balance += balance_due

        journal = AccountingService.create_sale_entry(sale, created_by_id=user_id)
        SaleService.audit(sale,"created",user_id,journal=journal,request_fingerprint=fingerprint)
        db.session.commit()

        return SaleService.serialize_sale(sale)

    @staticmethod
    def serialize_sale(sale: Sale) -> dict:
        from app.services.payment_service import PaymentService
        from app.services.return_service import ReturnService
        return {**PaymentService.invoice_summary("customer", sale.id), 
            "return_status":ReturnService.status("sales",sale),
            "id": sale.id,
            "revision": db.session.query(db.func.max(SaleAudit.id)).filter_by(sale_id=sale.id).scalar() or 0,
            "cancelled_at": sale.cancelled_at.isoformat() if sale.cancelled_at else None,
            "cancelled_by_id": sale.cancelled_by_id,
            "cancellation_reason": sale.cancellation_reason,
            "invoice_number": sale.invoice_number,
            "sale_date": sale.sale_date.isoformat(),
            **overdue_info(
                sale.due_date,
                sale.balance_due,
                is_completed=sale.sale_status == SaleStatus.COMPLETED,
            ),
            "customer_id": sale.customer_id,
            "customer": {
                "id": sale.customer.id,
                "full_name": sale.customer.full_name,
            } if sale.customer else None,
            "receipt_account_id": sale.receipt_account_id,
            "receipt_account": {
                "id": sale.receipt_account.id,
                "account_name": sale.receipt_account.account_name,
            } if sale.receipt_account else None,
            "subtotal": str(sale.subtotal),
            "discount_amount": str(sale.discount_amount),
            "tax_amount": str(sale.tax_amount),
            "total_amount": str(sale.total_amount),
            "paid_amount": str(sale.paid_amount),
            "balance_due": str(sale.balance_due),
            "payment_status": sale.payment_status.value,
            "sale_status": sale.sale_status.value,
            "payment_method": getattr(sale.payment_method,"value",sale.payment_method) if sale.payment_method else None,
            "notes": sale.notes,
            "sale_items": [
                {
                    **serialize_line(item),
                    "id": item.id,
                    "item_id": item.item_id,
                    **serialize_snapshot(item),

                    "unit_price": str(item.unit_price),
                    "unit_cost_snapshot": str(item.unit_cost_snapshot),
                    "line_total": str(item.line_total),
                }
                for item in sale.sale_items
            ],
        }

    @staticmethod
    def effective_entry(sale):
        audit = SaleAudit.query.filter_by(sale_id=sale.id).filter(SaleAudit.journal_id.isnot(None)).order_by(SaleAudit.id.desc()).first()
        entries = [db.session.get(JournalEntry,audit.journal_id)] if audit else JournalEntry.query.filter_by(sale_id=sale.id).limit(2).all()
        if len(entries)!=1 or entries[0] is None:
            raise ValueError("Original accounting entry is unavailable or ambiguous. Reconcile this legacy bill first.")
        entry = entries[0]
        from collections import defaultdict
        expected = defaultdict(lambda: Decimal("0"))
        codes = {row.account_code: row.id for row in ChartOfAccount.query.filter(
            ChartOfAccount.account_code.in_(("1100", "1200", "4000", "5000"))).all()}
        if len(codes) != 4 or (sale.paid_amount and not sale.receipt_account):
            raise ValueError("Original accounting accounts are unavailable. Reconcile this bill first.")
        cogs = sum((money(line.quantity * line.unit_cost_snapshot) for line in sale.sale_items), Decimal("0"))
        expected[codes["4000"]] -= sale.total_amount
        expected[codes["5000"]] += cogs
        expected[codes["1200"]] -= cogs
        expected[codes["1100"]] += sale.balance_due
        if sale.paid_amount: expected[sale.receipt_account.chart_account_id] += sale.paid_amount
        actual = defaultdict(lambda: Decimal("0"))
        for line in entry.lines: actual[line.account_id] += line.debit_amount - line.credit_amount
        if {k:v for k,v in expected.items() if v} != {k:v for k,v in actual.items() if v}:
            raise ValueError("This bill's accounting does not match its saved invoice. Reconcile it before correction or cancellation.")
        return entry

    @staticmethod
    def audit(sale,action,user_id,old=None,reason=None,journal=None,reversal=None,original=None,request_fingerprint=None):
        db.session.flush()
        movements = StockMovement.query.filter_by(reference_type=ReferenceType.SALE,reference_id=sale.id).order_by(StockMovement.id).all()
        values = SaleService.serialize_sale(sale)
        if request_fingerprint: values["request_fingerprint"] = request_fingerprint
        db.session.add(SaleAudit(sale_id=sale.id,action=action,user_id=user_id,old_values=old,
            new_values=values,reason=reason,journal_id=journal.id if journal else None,
            reversal_id=reversal.id if reversal else None,original_journal_id=original.id if original else None,
            movement_ids=[m.id for m in movements]))

    @staticmethod
    def check_change(sale,payload):
        if sale.sale_status != SaleStatus.COMPLETED: raise ValueError("Cancelled bills cannot be changed.")
        revision = db.session.query(db.func.max(SaleAudit.id)).filter_by(sale_id=sale.id).scalar() or 0
        if payload.get("expected_revision") != revision: raise ValueError("This bill changed. Reload it before saving.")
        if not isinstance(payload.get("reason"),str) or not payload["reason"].strip():
            raise ValueError("Please enter a reason for this change.")
        if sale.customer_payments: raise ValueError("Resolve linked customer payments before correcting or cancelling this bill.")

    @staticmethod
    def safe_stock(sale):
        # Preserve historical costing: later net activity must first be resolved.
        from collections import defaultdict
        for item_id in {line.item_id for line in sale.sale_items}:
            last = StockMovement.query.filter_by(item_id=item_id,reference_type=ReferenceType.SALE,reference_id=sale.id,movement_type=MovementType.SALE).order_by(StockMovement.id.desc()).first()
            if not last: raise ValueError("Original stock movement is missing. Reconcile this legacy bill first.")
            effects=defaultdict(lambda:[Decimal("0"),Decimal("0")])
            for movement in StockMovement.query.filter(StockMovement.item_id==item_id,StockMovement.id>last.id,
                    ~((StockMovement.reference_type==ReferenceType.SALE)&(StockMovement.reference_id==sale.id))).all():
                sign=-1 if movement.movement_type in (MovementType.SALE,MovementType.ADJUSTMENT_OUT) else 1
                effect=effects[(movement.reference_type,movement.reference_id)]
                effect[0]+=sign*movement.quantity;effect[1]+=sign*movement.quantity*(movement.unit_cost or Decimal("0"))
            if any(q or v for q,v in effects.values()): raise ValueError("Later stock activity exists. Resolve later transactions before changing this bill's stock.")
            if len({line.unit_cost_snapshot for line in sale.sale_items if line.item_id==item_id})>1:
                raise ValueError("This bill has multiple historical costs for one item. Reconciliation is required.")

    @staticmethod
    def delete_sale(sale_id,user_id,payload=None):
        if payload is None: raise ValueError("Posted bills cannot be deleted. Use Cancel Bill with a reason and settlement confirmation.")
        return SaleService.cancel_sale(sale_id,payload,user_id)

    @staticmethod
    @atomic_commerce
    def cancel_sale(sale_id,payload,user_id):
        sale=Sale.query.filter_by(id=sale_id).with_for_update().populate_existing().first()
        if not sale: raise LookupError("Bill not found.")
        SaleService.check_change(sale,payload)
        from app.services.payment_service import PaymentService
        PaymentService.guard_invoice("customer", sale.id)
        from app.services.return_service import ReturnService
        ReturnService.guard("sales",sale.id)
        if payload.get("stock_recovery_confirmed") is not True: raise ValueError("Confirm the bill was incorrect or goods have been recovered. Otherwise use a supported stock reconciliation workflow.")
        if sale.paid_amount and payload.get("payment_correction_confirmed") is not True: raise ValueError("Payment/refund settlement must be resolved before cancelling this bill.")
        lock_items([line.item_id for line in sale.sale_items]);SaleService.safe_stock(sale)
        old=SaleService.serialize_sale(sale);entry=SaleService.effective_entry(sale)
        AccountingService.ensure_period_open(entry.entry_date)
        if sale.receipt_account and sale.receipt_account.current_balance < sale.paid_amount: raise ValueError("Payment account has insufficient balance to correct the recorded receipt.")
        reversal=AccountingService.reverse_sale_entry(sale,user_id)
        InventoryService.reverse_sale_stock(sale,sale.sale_items,user_id)
        if sale.customer: sale.customer.current_balance-=sale.balance_due
        if sale.receipt_account: AccountingService.apply_financial_account_delta(sale.receipt_account,-sale.paid_amount,label="bill cancellation")
        sale.sale_status=SaleStatus.VOIDED;sale.cancelled_at=datetime.now(timezone.utc);sale.cancelled_by_id=user_id;sale.cancellation_reason=payload["reason"].strip()
        SaleService.audit(sale,"cancelled",user_id,old,payload["reason"],reversal=reversal,original=entry)
        db.session.commit();return SaleService.serialize_sale(sale)

    @staticmethod
    @atomic_commerce
    def update_sale(sale_id,payload,user_id):
        sale=Sale.query.filter_by(id=sale_id).with_for_update().populate_existing().first()
        if not sale: raise LookupError("Bill not found.")
        SaleService.check_change(sale,payload)
        old=SaleService.serialize_sale(sale)
        financial_keys={"sale_items","discount_amount","tax_amount","paid_amount","customer_id","receipt_account_id","payment_method"}
        financial=False
        for key in financial_keys.intersection(payload):
            if key=="sale_items":
                _,proposed=SaleService._build_sale_item_instances(payload[key])
                current=sale.sale_items
                financial |= len(proposed)!=len(current) or any((a.item_id,a.quantity,a.unit_price,a.selected_unit,a.pricing_unit,a.selling_mode,a.requested_amount)!=(b.item_id,b.quantity,b.unit_price,b.selected_unit,b.pricing_unit,b.selling_mode,b.requested_amount) for a,b in zip(proposed,current))
            elif key in ("discount_amount","tax_amount","paid_amount"): financial |= parse_decimal(payload[key],key)!=getattr(sale,key)
            else: financial |= str(payload[key] or "")!=str(getattr(sale,key).value if hasattr(getattr(sale,key),"value") else getattr(sale,key) or "")
        if not financial:
            if "notes" in payload: sale.notes=payload["notes"]
            if "due_date" in payload:
                sale.due_date = parse_optional_due_date(payload.get("due_date"), sale.sale_date.date())
            SaleService.audit(sale,"edited",user_id,old,payload["reason"]);db.session.commit();return SaleService.serialize_sale(sale)
        from app.services.payment_service import PaymentService
        PaymentService.guard_invoice("customer", sale.id)
        from app.services.return_service import ReturnService
        ReturnService.guard("sales",sale.id)
        if parse_decimal(payload.get("paid_amount",sale.paid_amount),"paid_amount")<sale.paid_amount and payload.get("payment_correction_confirmed") is not True:
            raise ValueError("Confirm the original payment was incorrect or the refund has already been settled.")
        lock_items([line.item_id for line in sale.sale_items]+[row["item_id"] for row in payload.get("sale_items",[])])
        SaleService.safe_stock(sale)
        if "sale_items" in payload and payload.get("stock_recovery_confirmed") is not True:
            raise ValueError("Confirm the correction reflects the goods actually supplied/recovered.")
        entry=SaleService.effective_entry(sale)
        AccountingService.ensure_period_open(entry.entry_date)
        journal,reversal=SaleService._apply_correction(sale_id,payload,user_id)
        # Correction is posted today; original invoice date and number remain intact.
        journal.entry_date=date.today()
        SaleService.audit(sale,"corrected",user_id,old,payload["reason"],journal,reversal,entry)
        db.session.commit();return SaleService.serialize_sale(sale)

    @staticmethod
    def _apply_correction(sale_id: int, payload: dict, user_id: int) -> tuple[JournalEntry, JournalEntry]:
        """Update bill totals, payment, customer, and receipt account.

        Logic for stock:
        - First, reverse old sale items stock (add old quantities back to stock).
        - Then, delete old sale item rows from DB.
        - Then, build new sale item objects and assign them to the sale.
        - Finally, apply new sale items stock (deduct new quantities from stock).

        This ensures stock is always correct in real time as quantities change.
        """
        sale = Sale.query.filter_by(id=sale_id).with_for_update().first()
        if not sale:
            raise LookupError("Sale not found.")

        if sale.customer_payments:
            raise ValueError("Reverse linked customer payments before editing or deleting this sale.")
        lock_items([line.item_id for line in sale.sale_items] +
                   [row["item_id"] for row in (payload.get("sale_items") or [])])
        old_costs = {line.item_id: line.unit_cost_snapshot for line in sale.sale_items}
        old_identity = {line.item_id: {name: getattr(line, name) for name in snapshot(line.item)} for line in sale.sale_items}
        old_balance_due = sale.balance_due
        old_paid = sale.paid_amount
        old_method = sale.payment_method
        old_customer = sale.customer
        old_receipt = sale.receipt_account
        new_customer = old_customer
        new_receipt = old_receipt
        accounting_sale_items = list(sale.sale_items)

        # Step 1: Reverse old customer balance effect
        if old_customer is not None and old_balance_due > 0:
            old_customer.current_balance = (old_customer.current_balance - old_balance_due).quantize(Decimal("0.01"))

        # Cash/bank balances are reconciled by their net effect after validation.
        # Step 3: Reverse old accounting journal entries
        reversal = AccountingService.reverse_sale_entry(sale, user_id)

        # Step 4: Handle sale items update (if sale_items provided in payload)
        if "sale_items" in payload and payload.get("sale_items") is not None:
            sale_items_data = payload["sale_items"]
            if not isinstance(sale_items_data, list) or not sale_items_data:
                raise ValueError("sale_items must be a non-empty list.")

            # Step 4a: Save reference to old sale item objects BEFORE deleting them
            # (we need them for stock reversal, since they hold quantity info)
            old_lines = list(sale.sale_items)

            # Step 4b: Reverse stock for old sale items — add old quantities back to stock
            if old_lines:
                InventoryService.reverse_sale_stock(sale, old_lines, user_id)

            # Step 4c: Delete old sale item rows from the database
            sale.sale_items.clear()
            db.session.flush()
            # After flush, old rows are removed from DB; sale.sale_items relationship is now empty

            # Step 4d: Build new SaleItem objects from incoming payload
            new_subtotal, new_item_objs = SaleService._build_sale_item_instances(sale_items_data)
            for line in new_item_objs:
                if line.item_id in old_costs:
                    line.unit_cost_snapshot = old_costs[line.item_id]
                    for name, value in old_identity[line.item_id].items(): setattr(line, name, value)
            sale.subtotal = new_subtotal

            # Step 4e: Assign sale_id to each new item and add to session
            for sitem in new_item_objs:
                sale.sale_items.append(sitem)
            db.session.flush()
            # After flush, new rows are written to DB
            accounting_sale_items = new_item_objs

            # Step 4f: Apply stock deduction for new sale items
            # IMPORTANT: We pass new_item_objs directly here — NOT sale.sale_items.
            # Reason: After flush, SQLAlchemy's relationship cache (sale.sale_items) may
            # be stale and not include the newly added items in this same session.
            # Passing new_item_objs directly guarantees we deduct stock for exactly
            # the new items that were just built and saved.
            InventoryService.apply_sale_stock(sale, new_item_objs, user_id)

        # Step 5: Recalculate totals using updated discount/tax values
        discount = sale.discount_amount
        tax = sale.tax_amount
        if "discount_amount" in payload:
            discount = parse_decimal(payload["discount_amount"], "discount_amount")
        if "tax_amount" in payload:
            tax = parse_decimal(payload["tax_amount"], "tax_amount")

        sale.discount_amount = discount
        sale.tax_amount = tax
        total_amount = (sale.subtotal - sale.discount_amount + sale.tax_amount).quantize(Decimal("0.01"))
        if total_amount < 0:
            raise ValueError("Total cannot be negative. Reduce discount or adjust tax.")
        sale.total_amount = total_amount

        # Step 6: Update customer if provided
        if "customer_id" in payload:
            cid = payload.get("customer_id")
            if cid in (None, ""):
                new_customer = None
            else:
                cust = Customer.query.get(parse_int(cid, "customer_id"))
                if not cust or not cust.is_active:
                    raise LookupError("Customer not found or inactive.")
                new_customer = cust
            sale.customer = new_customer

        # Step 7: Update receipt account if provided
        if "receipt_account_id" in payload:
            rid = payload.get("receipt_account_id")
            if rid in (None, ""):
                new_receipt = None
            else:
                acct = FinancialAccount.query.get(parse_int(rid, "receipt_account_id"))
                if not acct or not acct.is_active:
                    raise LookupError("Receipt account not found or inactive.")
                new_receipt = acct
            sale.receipt_account = new_receipt

        # Step 8: Update paid amount if provided
        paid = sale.paid_amount
        if "paid_amount" in payload:
            paid = parse_decimal(payload["paid_amount"], "paid_amount")
        if paid > total_amount:
            raise ValueError("paid_amount cannot exceed total_amount.")
        sale.paid_amount = paid

        # Step 9: Update payment method if provided
        if "payment_method" in payload:
            pm = payload.get("payment_method")
            if pm in (None, ""):
                sale.payment_method = None
            else:
                try:
                    sale.payment_method = PaymentMethodEnum(str(pm))
                except ValueError as exc:
                    raise ValueError("Invalid payment_method.") from exc

        if sale.paid_amount > 0:
            # A method change without an explicit account follows the same
            # Cash/Bank selection policy as a new POS sale.
            requested_account = new_receipt.id if new_receipt else None
            if sale.payment_method != old_method and "receipt_account_id" not in payload:
                requested_account = None
            new_receipt = SaleService.resolve_receipt_account(sale.payment_method, requested_account)
            sale.receipt_account = new_receipt

        # Step 10: Update notes and optional due_date if provided
        if "notes" in payload:
            sale.notes = payload.get("notes")
        if "due_date" in payload:
            sale.due_date = parse_optional_due_date(payload.get("due_date"), sale.sale_date.date())

        # Step 11: Recalculate balance_due and payment_status
        sale.balance_due = (sale.total_amount - sale.paid_amount).quantize(Decimal("0.01"))
        if sale.balance_due > 0 and new_customer is None:
            raise ValueError("A customer is required when there is an outstanding balance.")

        if sale.balance_due <= 0:
            sale.payment_status = PaymentStatus.PAID
        elif sale.paid_amount > 0:
            sale.payment_status = PaymentStatus.PARTIAL
        else:
            sale.payment_status = PaymentStatus.UNPAID

        # Step 12: Apply new customer balance effect
        if new_customer is not None and sale.balance_due > 0:
            new_customer.current_balance = (new_customer.current_balance + sale.balance_due).quantize(Decimal("0.01"))

        # Reconcile only the actual net account correction, without a temporary
        # full refund that could incorrectly overdraw an otherwise valid account.
        if old_receipt is new_receipt and old_receipt is not None:
            AccountingService.apply_financial_account_delta(
                old_receipt, sale.paid_amount - old_paid, label="recorded receipt correction"
            )
        else:
            if old_receipt is not None:
                AccountingService.apply_financial_account_delta(
                    old_receipt, -old_paid, label="recorded receipt correction"
                )
            if new_receipt is not None:
                AccountingService.apply_financial_account_delta(
                    new_receipt, sale.paid_amount, label="recorded receipt correction"
                )

        # Step 14: Create fresh accounting journal entry for updated sale
        db.session.flush()
        journal = AccountingService.create_sale_entry(sale, created_by_id=user_id, sale_items=accounting_sale_items)
        return journal, reversal

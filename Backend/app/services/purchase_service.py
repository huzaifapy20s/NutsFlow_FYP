from decimal import Decimal
from datetime import date, datetime, timezone
from collections import defaultdict
import hashlib
import json

from app.models import (FinancialAccount, PaymentStatus, Purchase, PurchaseAudit, PurchaseItem, Supplier, db,
                        ChartOfAccount, JournalEntry, PriceChange, StockMovement, ReferenceType, PaymentMethod)
from app.services.accounting_service import AccountingService
from app.services.inventory_service import InventoryService
from app.services.invoice_number_service import InvoiceNumberService
from app.services.catalog_service import snapshot, serialize_snapshot
from app.services.uom_service import calculate_line, serialize_line, COST_QUANTUM, money
from app.services.transaction_service import atomic_commerce, lock_items
from app.utils.validators import overdue_info, parse_decimal, parse_int, parse_optional_due_date, require_fields


from app.services.pricing_service import change_price, purchase_owns_price, reverse_purchase_prices, newer_price_update
from app.services.uom_service import factor, decimal_value


class PurchaseService:
    @staticmethod
    def _build_lines(rows):
        if not isinstance(rows, list) or not rows:
            raise ValueError("purchase_items must be a non-empty list.")
        for row in rows:
            require_fields(row, ["item_id", "quantity", "unit_cost"])
        locked = lock_items([row["item_id"] for row in rows])
        lines = []
        for row in rows:
            item = locked.get(parse_int(row["item_id"], "item_id"))
            if not item or not item.is_sellable:
                raise LookupError("One or more items were not found or inactive.")
            if "sale_price" in row:
                if "expected_sale_price" not in row or decimal_value(row["expected_sale_price"], zero=True) != item.sale_price:
                    raise ValueError("Selling price changed. Reload the item and review the purchase before saving.")
                decimal_value(row["sale_price"], "sale_price", zero=True)
            values = calculate_line(item, row, purchase=True)
            lines.append(PurchaseItem(item_id=item.id, quantity=values["quantity"],
                purchase_rate=values["rate"], unit_cost=Decimal("0"),
                **snapshot(item),
                **{key: values[key] for key in ("line_total", "entered_quantity", "actual_measured_quantity",
                    "selected_unit", "base_unit", "conversion_factor", "pricing_unit")}))
        return sum((line.line_total for line in lines), Decimal("0")), lines

    @staticmethod
    def acquisition_costs(lines, discount, tax):
        subtotal = sum((line.line_total for line in lines), Decimal("0"))
        total = money(subtotal - discount + tax)
        if subtotal <= 0 or total < 0:
            raise ValueError("Discount cannot exceed subtotal plus tax; purchase subtotal must be positive.")
        return total, [(line.line_total * total / subtotal / line.quantity).quantize(COST_QUANTUM) for line in lines]

    @staticmethod
    def preview(payload):
        """Read-only estimate using the same landed-cost and WAC functions as posting."""
        from types import SimpleNamespace
        from app.models import Item, StockMovement
        rows = payload.get("purchase_items")
        if not isinstance(rows, list) or not rows:
            raise ValueError("Select an item and enter its quantity and purchase rate.")
        ids = [parse_int(row.get("item_id"), "item_id") for row in rows]
        items = {item.id: item for item in Item.query.filter(Item.id.in_(ids)).all()}
        reliable_ids = {id_ for (id_,) in db.session.query(StockMovement.item_id).filter(StockMovement.item_id.in_(ids)).distinct().all()}
        lines = []
        for row, item_id in zip(rows, ids):
            item = items.get(item_id)
            if not item or not item.is_sellable:
                raise LookupError("Item not found or inactive.")
            values = calculate_line(item, row, purchase=True)
            lines.append(SimpleNamespace(item=item, **values))
        _, costs = PurchaseService.acquisition_costs(lines,
            parse_decimal(payload.get("discount_amount", 0), "discount_amount"),
            parse_decimal(payload.get("tax_amount", 0), "tax_amount"))
        projected = {item.id: SimpleNamespace(stock_quantity=item.stock_quantity, average_cost=item.average_cost) for item in items.values()}
        for line, cost in zip(lines, costs):
            state = projected[line.item.id]
            state.average_cost = InventoryService.calculate_new_average_cost(state, line.quantity, cost)
            state.stock_quantity += line.quantity
        result = []
        for index, (row, line) in enumerate(zip(rows, lines)):
            item = line.item
            unit = item.sale_pricing_unit
            average = projected[item.id].average_cost * factor(unit, item.unit)
            sale = decimal_value(row.get("sale_price", item.sale_price), "sale_price", zero=True)
            buying = line.rate / factor(line.pricing_unit, item.unit) * factor(unit, item.unit)
            profit = sale - average
            if item.stock_quantity > 0 and item.id not in reliable_ids:
                result.append(dict(row_index=row.get("row_index", index), item_id=item.id, unit=unit,
                    average_cost=None, gross_profit=None, below_purchase_rate=sale <= buying, profit_status="unavailable"))
                continue
            result.append(dict(row_index=row.get("row_index", index), item_id=item.id, unit=unit,
                average_cost=str(average), gross_profit=str(profit), below_purchase_rate=sale <= buying,
                profit_status="profit" if profit > 0 else "loss" if profit < 0 else "break_even"))
        return result

    @staticmethod
    def _populate(purchase, payload, user_id, preserve_purchase_prices=()):
        if payload.get("purchase_status", "completed") != "completed":
            raise ValueError("Only completed purchases can be posted. Draft or cancelled purchases cannot update stock or prices.")
        supplier_id = payload.get("supplier_id", purchase.supplier_id)
        supplier = db.session.get(Supplier, parse_int(supplier_id, "supplier_id"))
        if not supplier or not supplier.is_active:
            raise LookupError("Supplier not found or inactive.")
        subtotal, lines = PurchaseService._build_lines(payload.get("purchase_items"))
        discount = parse_decimal(payload.get("discount_amount", purchase.discount_amount or 0), "discount_amount")
        tax = parse_decimal(payload.get("tax_amount", purchase.tax_amount or 0), "tax_amount")
        paid = parse_decimal(payload.get("paid_amount", purchase.paid_amount or 0), "paid_amount")
        total, costs = PurchaseService.acquisition_costs(lines, discount, tax)
        if total < 0:
            raise ValueError("Discount cannot exceed subtotal plus tax.")
        if paid > total:
            raise ValueError("paid_amount cannot exceed total_amount.")
        account_id = payload.get("payment_account_id", purchase.payment_account_id)
        account = None
        if paid:
            if not account_id:
                raise ValueError("payment_account_id is required when paid_amount is greater than zero.")
            account = db.session.get(FinancialAccount, parse_int(account_id, "payment_account_id"))
            if not account or not account.is_active:
                raise LookupError("Payment account not found or inactive.")
            if account.current_balance < paid:
                raise ValueError("Insufficient balance in the selected payment account.")
        # Landed WAC includes invoice discount/tax, allocated by line value.
        for line, cost in zip(lines, costs):
            line.unit_cost = cost
        purchase.supplier = supplier
        purchase.payment_account = account
        purchase.subtotal, purchase.discount_amount, purchase.tax_amount = subtotal, discount, tax
        purchase.total_amount, purchase.paid_amount = total, paid
        purchase.balance_due = money(total - paid)
        purchase.payment_status = PurchaseService._resolve_payment_status(paid, total)
        purchase.purchase_status = "completed"
        method = payload.get("payment_method", purchase.payment_method)
        try:
            purchase.payment_method = PaymentMethod(method) if method else None
        except ValueError as exc:
            raise ValueError("Invalid payment method.") from exc
        purchase.notes = payload.get("notes", purchase.notes)
        if "due_date" in payload:
            inv_day = purchase.purchase_date.date() if purchase.purchase_date else date.today()
            purchase.due_date = parse_optional_due_date(payload.get("due_date"), inv_day)
        purchase.purchase_items = lines
        db.session.add(purchase)
        db.session.flush()
        InventoryService.apply_purchase_stock(purchase, lines, user_id)
        for row, line in zip(payload["purchase_items"], lines):
            item = line.item
            rate = line.purchase_rate / factor(line.pricing_unit, item.unit) * factor(item.purchase_pricing_unit, item.unit)
            if item.id not in preserve_purchase_prices:
                change_price(item, "purchase", rate, "purchase", user_id, purchase.id, force=True)
            if "sale_price" in row:
                change_price(item, "sale", row["sale_price"], "purchase", user_id, purchase.id)
        if account:
            AccountingService.apply_financial_account_delta(account, -paid, label="purchase payment")
        supplier.current_balance += purchase.balance_due
        return AccountingService.create_purchase_entry(purchase, created_by_id=user_id)

    @staticmethod
    @atomic_commerce
    def create_purchase(payload: dict, user_id: int) -> dict:
        require_fields(payload, ["supplier_id", "purchase_items"])
        key = payload.get("request_key") or None
        fingerprint = None
        if key:
            if not isinstance(key, str) or len(key) > 80:
                raise ValueError("Invalid request key.")
            fingerprint = hashlib.sha256(json.dumps(
                {k:v for k,v in payload.items() if k != "request_key"},
                sort_keys=True, default=str, separators=(",", ":")
            ).encode()).hexdigest()
            existing = Purchase.query.filter_by(request_key=key).first()
            if existing:
                creation = PurchaseAudit.query.filter_by(purchase_id=existing.id, action="created").first()
                if existing.created_by_id != user_id or not creation or creation.new_values.get("request_fingerprint") != fingerprint:
                    raise ValueError("This request already saved a different purchase. Reload before creating another purchase.")
                return PurchaseService.serialize_purchase(existing)
        markers = PurchaseService.audit_markers()
        purchase = Purchase(
            invoice_number=InvoiceNumberService.generate(Purchase, "PINV"),
            purchase_date=datetime.now().astimezone(),
            created_by_id=user_id,
            request_key=key,
        )
        journal = PurchaseService._populate(purchase, payload, user_id)
        PurchaseService.audit(purchase, "created", user_id, markers=markers, journal=journal, fingerprint=fingerprint)
        db.session.commit()
        return PurchaseService.serialize_purchase(purchase)

    @staticmethod
    def _reverse(purchase, user_id):
        if purchase.purchase_status == "cancelled":
            raise ValueError("This purchase has already been cancelled.")
        from app.services.payment_service import PaymentService
        PaymentService.guard_invoice("supplier", purchase.id)
        from app.services.return_service import ReturnService
        ReturnService.guard("purchases",purchase.id)
        if purchase.supplier_payments:
            raise ValueError("Resolve linked supplier payments before editing or cancelling this purchase.")
        InventoryService.reverse_purchase_stock(purchase, user_id)
        reverse_purchase_prices(purchase, user_id)
        reversal = AccountingService.reverse_purchase_entry(purchase, user_id)
        purchase.supplier.current_balance -= purchase.balance_due
        if purchase.payment_account:
            AccountingService.apply_financial_account_delta(
                purchase.payment_account, purchase.paid_amount, label="purchase reversal"
            )
        return reversal

    @staticmethod
    @atomic_commerce
    def update_purchase(purchase_id: int, payload: dict, user_id: int) -> dict:
        purchase = Purchase.query.filter_by(id=purchase_id).with_for_update().populate_existing().first()
        if not purchase:
            raise LookupError("Purchase not found.")
        PurchaseService.check_change(purchase, payload)
        old = PurchaseService.serialize_purchase(purchase)
        markers = PurchaseService.audit_markers()
        if not PurchaseService.financial_change(purchase, payload):
            if "notes" in payload:
                purchase.notes = payload["notes"]
            if "due_date" in payload:
                purchase.due_date = parse_optional_due_date(
                    payload.get("due_date"), purchase.purchase_date.date()
                )
            PurchaseService.audit(purchase, "edited", user_id, old=old, reason=payload["reason"], markers=markers)
            db.session.commit()
            return PurchaseService.serialize_purchase(purchase)
        from app.services.payment_service import PaymentService
        PaymentService.guard_invoice("supplier", purchase.id)
        from app.services.return_service import ReturnService
        ReturnService.guard("purchases",purchase.id)
        if purchase.supplier_payments:
            raise ValueError("Resolve linked supplier payments before editing or cancelling this purchase.")
        if parse_decimal(payload.get("paid_amount", purchase.paid_amount), "paid_amount") < purchase.paid_amount and payload.get("payment_correction_confirmed") is not True:
            raise ValueError("Confirm the original payment was incorrect or the supplier refund has already been received and settled.")
        rows = payload.get("purchase_items", [
            dict(item_id=line.item_id, quantity=str(line.entered_quantity), selected_unit=line.selected_unit,
                 pricing_unit=line.pricing_unit, unit_cost=str(line.purchase_rate)) for line in purchase.purchase_items])
        payload = {**payload, "purchase_items": [dict(row) for row in rows]}
        rows = payload["purchase_items"]
        lock_items([line.item_id for line in purchase.purchase_items] + [row["item_id"] for row in rows])
        # Validate submitted rates before an undo changes live defaults.
        PurchaseService._build_lines(rows)
        old_identity = {line.item_id: {name: getattr(line, name) for name in snapshot(line.item)} for line in purchase.purchase_items}
        preserve_purchase_prices = set()
        preserved_sales = {}
        from app.models import Item
        for row in rows:
            if int(row["item_id"]) in old_identity:
                continue
            item = db.session.get(Item, int(row["item_id"]))
            if newer_price_update(item, "purchase", purchase):
                preserve_purchase_prices.add(item.id)
            if "sale_price" in row and decimal_value(row["sale_price"], zero=True) != item.sale_price and newer_price_update(item, "sale", purchase):
                raise ValueError("A newer selling price exists. Update that price from Items instead of this older purchase.")
        for line in purchase.purchase_items:
            if not purchase_owns_price(line.item, "purchase", purchase.id):
                preserve_purchase_prices.add(line.item_id)
            relevant = [row for row in rows if int(row["item_id"]) == line.item_id]
            for row in relevant:
                if "sale_price" in row and decimal_value(row["sale_price"], zero=True) != line.item.sale_price and not purchase_owns_price(line.item, "sale", purchase.id):
                    raise ValueError("A newer or independent selling price exists. Update that price from Items instead of this older purchase.")
            if relevant and not any("sale_price" in row for row in relevant):
                preserved_sales[line.item_id] = (line.item, line.item.sale_price)
        original = PurchaseService.effective_entry(purchase)
        AccountingService.ensure_period_open(original.entry_date)
        reversal = PurchaseService._reverse(purchase, user_id)
        for item, value in preserved_sales.values():
            change_price(item, "sale", value, "purchase edit", user_id, purchase.id)
        for row in rows:
            if "sale_price" in row:
                from app.models import Item
                row["expected_sale_price"] = str(db.session.get(Item, int(row["item_id"])).sale_price)
        purchase.purchase_items.clear()
        db.session.flush()
        journal = PurchaseService._populate(purchase, payload, user_id, preserve_purchase_prices)
        journal.entry_date = date.today()
        for line in purchase.purchase_items:
            for name, value in old_identity.get(line.item_id, {}).items(): setattr(line, name, value)
        PurchaseService.audit(purchase, "corrected", user_id, old=old, reason=payload["reason"],
                              journal=journal, reversal=reversal, original=original, markers=markers)
        db.session.commit()
        return PurchaseService.serialize_purchase(purchase)

    @staticmethod
    @atomic_commerce
    def cancel_purchase(purchase_id: int, payload: dict, user_id: int) -> dict:
        purchase = Purchase.query.filter_by(id=purchase_id).with_for_update().populate_existing().first()
        if not purchase:
            raise LookupError("Purchase not found.")
        PurchaseService.check_change(purchase, payload)
        from app.services.payment_service import PaymentService
        PaymentService.guard_invoice("supplier", purchase.id)
        from app.services.return_service import ReturnService
        ReturnService.guard("purchases",purchase.id)
        if purchase.supplier_payments:
            raise ValueError("Resolve linked supplier payments before editing or cancelling this purchase.")
        if purchase.paid_amount and payload.get("payment_correction_confirmed") is not True:
            raise ValueError("The supplier refund or incorrect payment must be settled before cancellation; no refund is assumed.")
        lock_items([line.item_id for line in purchase.purchase_items])
        markers = PurchaseService.audit_markers()
        old = PurchaseService.serialize_purchase(purchase)
        original = PurchaseService.effective_entry(purchase)
        AccountingService.ensure_period_open(original.entry_date)
        reversal = PurchaseService._reverse(purchase, user_id)
        purchase.purchase_status = "cancelled"
        purchase.cancelled_at = datetime.now(timezone.utc)
        purchase.cancelled_by_id = user_id
        purchase.cancellation_reason = payload["reason"].strip()
        PurchaseService.audit(purchase, "cancelled", user_id, old=old, reason=payload["reason"],
                              reversal=reversal, original=original, markers=markers)
        db.session.commit()
        return PurchaseService.serialize_purchase(purchase)

    @staticmethod
    def delete_purchase(purchase_id: int, user_id: int = None, payload=None):
        if payload is None:
            raise ValueError("Posted purchases cannot be deleted. Use Cancel Purchase with a reason and settlement confirmation.")
        return PurchaseService.cancel_purchase(purchase_id, payload, user_id)

    @staticmethod
    def check_change(purchase, payload):
        if purchase.purchase_status != "completed":
            raise ValueError("Cancelled purchases cannot be changed.")
        revision = db.session.query(db.func.max(PurchaseAudit.id)).filter_by(purchase_id=purchase.id).scalar() or 0
        if payload.get("expected_revision") != revision:
            raise ValueError("This purchase changed. Reload it before saving.")
        if not isinstance(payload.get("reason"), str) or not payload["reason"].strip():
            raise ValueError("Please enter a reason for this change.")
        if payload.get("purchase_status", "completed") != "completed":
            raise ValueError("Use Cancel Purchase to cancel a posted purchase.")

    @staticmethod
    def financial_change(purchase, payload):
        if "purchase_items" in payload:
            rows = payload["purchase_items"]
            if not isinstance(rows, list) or not rows:
                raise ValueError("purchase_items must be a non-empty list.")
            if len(rows) != len(purchase.purchase_items):
                return True
            for row, line in zip(rows, purchase.purchase_items):
                require_fields(row, ["item_id", "quantity", "unit_cost"])
                current = (line.item_id, line.entered_quantity, line.purchase_rate, line.selected_unit, line.pricing_unit)
                proposed = (parse_int(row["item_id"], "item_id"), decimal_value(row["quantity"], "quantity"),
                            decimal_value(row["unit_cost"], "unit_cost"), row.get("selected_unit") or line.item.default_purchase_unit,
                            row.get("pricing_unit") or line.item.purchase_pricing_unit)
                if current != proposed:
                    return True
                if "sale_price" in row and decimal_value(row["sale_price"], zero=True) != line.item.sale_price:
                    return True
        for name in ("discount_amount", "tax_amount", "paid_amount"):
            if name in payload and parse_decimal(payload[name], name) != getattr(purchase, name):
                return True
        for name in ("supplier_id", "payment_account_id", "payment_method"):
            if name in payload:
                value = getattr(purchase, name)
                if str(payload[name] or "") != str(getattr(value, "value", value) or ""):
                    return True
        return False

    @staticmethod
    def effective_entry(purchase):
        audit = PurchaseAudit.query.filter_by(purchase_id=purchase.id).filter(PurchaseAudit.journal_id.isnot(None)).order_by(PurchaseAudit.id.desc()).first()
        entry = db.session.get(JournalEntry, audit.journal_id) if audit else JournalEntry.query.filter_by(purchase_id=purchase.id, reference_type=ReferenceType.PURCHASE).order_by(JournalEntry.id.desc()).first()
        if not entry:
            raise ValueError("Original accounting entry is unavailable. Reconcile this legacy purchase first.")
        codes = {a.account_code:a.id for a in ChartOfAccount.query.filter(ChartOfAccount.account_code.in_(("1200", "2000"))).all()}
        if len(codes) != 2 or (purchase.paid_amount and not purchase.payment_account):
            raise ValueError("Original accounting accounts are unavailable. Reconcile this purchase first.")
        expected = defaultdict(lambda: Decimal("0"))
        expected[codes["1200"]] += purchase.total_amount
        expected[codes["2000"]] -= purchase.balance_due
        if purchase.paid_amount:
            expected[purchase.payment_account.chart_account_id] -= purchase.paid_amount
        actual = defaultdict(lambda: Decimal("0"))
        for line in entry.lines:
            actual[line.account_id] += line.debit_amount - line.credit_amount
        net = defaultdict(lambda: Decimal("0"))
        for journal in JournalEntry.query.filter_by(purchase_id=purchase.id, reference_type=ReferenceType.PURCHASE):
            for line in journal.lines:
                net[line.account_id] += line.debit_amount - line.credit_amount
        compact = lambda values:{k:v for k,v in values.items() if v}
        if compact(expected) != compact(actual) or compact(expected) != compact(net):
            raise ValueError("This purchase's accounting does not match its saved invoice. Reconcile it before correction or cancellation.")
        return entry

    @staticmethod
    def audit_markers():
        return (db.session.query(db.func.max(StockMovement.id)).scalar() or 0,
                db.session.query(db.func.max(PriceChange.id)).scalar() or 0)

    @staticmethod
    def audit(purchase, action, user_id, *, old=None, reason=None, journal=None,
              reversal=None, original=None, markers=(0, 0), fingerprint=None):
        db.session.flush()
        values = PurchaseService.serialize_purchase(purchase)
        if fingerprint:
            values["request_fingerprint"] = fingerprint
        movements = StockMovement.query.filter_by(reference_type=ReferenceType.PURCHASE, reference_id=purchase.id).filter(StockMovement.id > markers[0])
        prices = PriceChange.query.filter_by(reference_id=purchase.id).filter(
            PriceChange.id > markers[1], PriceChange.source.in_(("purchase", "purchase reversal", "purchase edit")))
        db.session.add(PurchaseAudit(purchase_id=purchase.id, action=action, user_id=user_id,
            old_values=old, new_values=values, reason=reason,
            journal_id=journal.id if journal else None, reversal_id=reversal.id if reversal else None,
            original_journal_id=original.id if original else None,
            movement_ids=[row.id for row in movements.order_by(StockMovement.id)],
            price_change_ids=[row.id for row in prices.order_by(PriceChange.id)]))

    @staticmethod
    def _resolve_payment_status(paid_amount: Decimal, total_amount: Decimal) -> PaymentStatus:
        if paid_amount == total_amount and total_amount > 0:
            return PaymentStatus.PAID
        if paid_amount > 0:
            return PaymentStatus.PARTIAL
        return PaymentStatus.UNPAID

    @staticmethod
    def serialize_purchase(purchase: Purchase) -> dict:
        from app.services.payment_service import PaymentService
        from app.services.return_service import ReturnService
        return {**PaymentService.invoice_summary("supplier", purchase.id), 
            "return_status":ReturnService.status("purchases",purchase),
            "id": purchase.id,
            "revision": db.session.query(db.func.max(PurchaseAudit.id)).filter_by(purchase_id=purchase.id).scalar() or 0,
            "cancelled_at": purchase.cancelled_at.isoformat() if purchase.cancelled_at else None,
            "cancelled_by_id": purchase.cancelled_by_id,
            "cancellation_reason": purchase.cancellation_reason,
            "invoice_number": purchase.invoice_number,
            "purchase_date": purchase.purchase_date.isoformat(),
            **overdue_info(
                purchase.due_date,
                purchase.balance_due,
                is_completed=getattr(purchase.purchase_status, "value", purchase.purchase_status) == "completed",
            ),
            "supplier": {
                "id": purchase.supplier.id,
                "supplier_name": purchase.supplier.supplier_name,
            },
            "supplier_id": purchase.supplier.id,
            "payment_account_id": purchase.payment_account_id,
            "payment_account": {"id":purchase.payment_account.id,"account_name":purchase.payment_account.account_name} if purchase.payment_account else None,
            "notes": purchase.notes,
            "payment_method": getattr(purchase.payment_method, "value", purchase.payment_method),
            "subtotal": str(purchase.subtotal),
            "discount_amount": str(purchase.discount_amount),
            "tax_amount": str(purchase.tax_amount),
            "total_amount": str(purchase.total_amount),
            "paid_amount": str(purchase.paid_amount),
            "balance_due": str(purchase.balance_due),
            "payment_status": getattr(purchase.payment_status, "value", purchase.payment_status),
            "purchase_status": getattr(purchase.purchase_status, "value", purchase.purchase_status),
            "purchase_items": [
                {
                    **serialize_line(item),
                    "id": item.id,
                    "item_id": item.item_id,
                    **serialize_snapshot(item),

                    "unit_cost": str(item.purchase_rate),
                    "base_unit_cost": str(item.unit_cost),
                    "line_total": str(item.line_total),
                }
                for item in purchase.purchase_items
            ],
        }

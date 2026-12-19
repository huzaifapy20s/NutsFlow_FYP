from decimal import Decimal

from app.models import FinancialAccount, PaymentStatus, Purchase, PurchaseItem, Supplier, db
from app.services.accounting_service import AccountingService
from app.services.inventory_service import InventoryService
from app.services.invoice_number_service import InvoiceNumberService
from app.services.catalog_service import snapshot, serialize_snapshot
from app.services.uom_service import calculate_line, serialize_line, COST_QUANTUM, money
from app.services.transaction_service import atomic_commerce, lock_items
from app.utils.validators import parse_decimal, parse_int, require_fields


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
            values = calculate_line(item, row, purchase=True)
            lines.append(PurchaseItem(item_id=item.id, quantity=values["quantity"],
                purchase_rate=values["rate"], unit_cost=Decimal("0"),
                **snapshot(item),
                **{key: values[key] for key in ("line_total", "entered_quantity", "actual_measured_quantity",
                    "selected_unit", "base_unit", "conversion_factor", "pricing_unit")}))
        return sum((line.line_total for line in lines), Decimal("0")), lines

    @staticmethod
    def _populate(purchase, payload, user_id):
        supplier_id = payload.get("supplier_id", purchase.supplier_id)
        supplier = db.session.get(Supplier, parse_int(supplier_id, "supplier_id"))
        if not supplier or not supplier.is_active:
            raise LookupError("Supplier not found or inactive.")
        subtotal, lines = PurchaseService._build_lines(payload.get("purchase_items"))
        discount = parse_decimal(payload.get("discount_amount", purchase.discount_amount or 0), "discount_amount")
        tax = parse_decimal(payload.get("tax_amount", purchase.tax_amount or 0), "tax_amount")
        paid = parse_decimal(payload.get("paid_amount", purchase.paid_amount or 0), "paid_amount")
        total = money(subtotal - discount + tax)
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
        for line in lines:
            line.unit_cost = (line.line_total * total / subtotal / line.quantity).quantize(COST_QUANTUM)
        purchase.supplier = supplier
        purchase.payment_account = account
        purchase.subtotal, purchase.discount_amount, purchase.tax_amount = subtotal, discount, tax
        purchase.total_amount, purchase.paid_amount = total, paid
        purchase.balance_due = money(total - paid)
        purchase.payment_status = PurchaseService._resolve_payment_status(paid, total)
        purchase.purchase_status = "completed"
        purchase.payment_method = payload.get("payment_method", purchase.payment_method)
        purchase.notes = payload.get("notes", purchase.notes)
        purchase.purchase_items = lines
        db.session.add(purchase)
        db.session.flush()
        InventoryService.apply_purchase_stock(purchase, lines, user_id)
        if account:
            account.current_balance -= paid
        supplier.opening_balance += purchase.balance_due
        AccountingService.create_purchase_entry(purchase, created_by_id=user_id)

    @staticmethod
    @atomic_commerce
    def create_purchase(payload: dict, user_id: int) -> dict:
        require_fields(payload, ["supplier_id", "purchase_items"])
        purchase = Purchase(invoice_number=InvoiceNumberService.generate(Purchase, "PINV"), created_by_id=user_id)
        PurchaseService._populate(purchase, payload, user_id)
        db.session.commit()
        return PurchaseService.serialize_purchase(purchase)

    @staticmethod
    def _reverse(purchase, user_id):
        if purchase.supplier_payments:
            raise ValueError("Reverse linked supplier payments before editing or deleting this purchase.")
        InventoryService.reverse_purchase_stock(purchase, user_id)
        AccountingService.reverse_purchase_entry(purchase)
        purchase.supplier.opening_balance -= purchase.balance_due
        if purchase.payment_account:
            purchase.payment_account.current_balance += purchase.paid_amount

    @staticmethod
    @atomic_commerce
    def update_purchase(purchase_id: int, payload: dict, user_id: int) -> dict:
        purchase = Purchase.query.filter_by(id=purchase_id).with_for_update().first()
        if not purchase:
            raise LookupError("Purchase not found.")
        rows = payload.get("purchase_items")
        if not isinstance(rows, list) or not rows:
            raise ValueError("purchase_items must be a non-empty list.")
        lock_items([line.item_id for line in purchase.purchase_items] + [row["item_id"] for row in rows])
        old_identity = {line.item_id: {name: getattr(line, name) for name in snapshot(line.item)} for line in purchase.purchase_items}
        PurchaseService._reverse(purchase, user_id)
        purchase.purchase_items.clear()
        db.session.flush()
        PurchaseService._populate(purchase, payload, user_id)
        for line in purchase.purchase_items:
            for name, value in old_identity.get(line.item_id, {}).items(): setattr(line, name, value)
        db.session.commit()
        return PurchaseService.serialize_purchase(purchase)

    @staticmethod
    @atomic_commerce
    def delete_purchase(purchase_id: int, user_id: int = None) -> None:
        purchase = Purchase.query.filter_by(id=purchase_id).with_for_update().first()
        if not purchase:
            raise LookupError("Purchase not found.")
        lock_items([line.item_id for line in purchase.purchase_items])
        PurchaseService._reverse(purchase, user_id or purchase.created_by_id)
        db.session.delete(purchase)
        db.session.commit()

    @staticmethod
    def _resolve_payment_status(paid_amount: Decimal, total_amount: Decimal) -> PaymentStatus:
        if paid_amount == total_amount and total_amount > 0:
            return PaymentStatus.PAID
        if paid_amount > 0:
            return PaymentStatus.PARTIAL
        return PaymentStatus.UNPAID

    @staticmethod
    def serialize_purchase(purchase: Purchase) -> dict:
        return {
            "id": purchase.id,
            "invoice_number": purchase.invoice_number,
            "purchase_date": purchase.purchase_date.isoformat(),
            "supplier": {
                "id": purchase.supplier.id,
                "supplier_name": purchase.supplier.supplier_name,
            },
            "supplier_id": purchase.supplier.id,
            "payment_account_id": purchase.payment_account_id,
            "notes": purchase.notes,
            "payment_method": purchase.payment_method.value if purchase.payment_method else None,
            "subtotal": str(purchase.subtotal),
            "discount_amount": str(purchase.discount_amount),
            "tax_amount": str(purchase.tax_amount),
            "total_amount": str(purchase.total_amount),
            "paid_amount": str(purchase.paid_amount),
            "balance_due": str(purchase.balance_due),
            "payment_status": purchase.payment_status.value,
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

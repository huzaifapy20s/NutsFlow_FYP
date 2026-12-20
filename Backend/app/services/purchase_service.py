from decimal import Decimal

from app.models import FinancialAccount, PaymentStatus, Purchase, PurchaseItem, Supplier, db
from app.services.accounting_service import AccountingService
from app.services.inventory_service import InventoryService
from app.services.invoice_number_service import InvoiceNumberService
from app.services.catalog_service import snapshot, serialize_snapshot
from app.services.uom_service import calculate_line, serialize_line, COST_QUANTUM, money
from app.services.transaction_service import atomic_commerce, lock_items
from app.utils.validators import parse_decimal, parse_int, require_fields


from app.services.pricing_service import change_price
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
        purchase.payment_method = payload.get("payment_method", purchase.payment_method)
        purchase.notes = payload.get("notes", purchase.notes)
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
        if purchase.purchase_status == "cancelled":
            raise ValueError("This purchase has already been cancelled.")
        if purchase.supplier_payments:
            raise ValueError("Reverse linked supplier payments before editing or deleting this purchase.")
        InventoryService.reverse_purchase_stock(purchase, user_id)
        from app.models import PriceChange
        for item_id in {line.item_id for line in purchase.purchase_items}:
            item = next(line.item for line in purchase.purchase_items if line.item_id == item_id)
            for kind in ("purchase", "sale"):
                last = PriceChange.query.filter_by(item_id=item_id, kind=kind).order_by(PriceChange.id.desc()).first()
                if last and last.source == "purchase" and last.reference_id == purchase.id and last.old_rate is not None:
                    first = PriceChange.query.filter_by(item_id=item_id, kind=kind, source="purchase", reference_id=purchase.id).order_by(PriceChange.id).first()
                    change_price(item, kind, first.old_rate, "purchase reversal", user_id, purchase.id)

        AccountingService.reverse_purchase_entry(purchase, user_id)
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
        # Validate the user's snapshot before reversal changes any live rates.
        for row in rows:
            if "sale_price" in row:
                current = next((line.item for line in purchase.purchase_items if line.item_id == int(row["item_id"])), None)
                if current is None:
                    from app.models import Item
                    current = db.session.get(Item, int(row["item_id"]))
                if current and ("expected_sale_price" not in row or decimal_value(row["expected_sale_price"], zero=True) != current.sale_price):
                    raise ValueError("Selling price changed. Reload the item and review the purchase before saving.")
        from app.models import PriceChange
        preserve_purchase_prices = set()
        preserved_sales = {}
        for line in purchase.purchase_items:
            last = PriceChange.query.filter_by(item_id=line.item_id, kind="purchase").order_by(PriceChange.id.desc()).first()
            if not last or last.source != "purchase" or last.reference_id != purchase.id:
                preserve_purchase_prices.add(line.item_id)
            if not any(int(row["item_id"]) == line.item_id and "sale_price" in row for row in rows):
                preserved_sales[line.item_id] = (line.item, line.item.sale_price)
        PurchaseService._reverse(purchase, user_id)
        for item, value in preserved_sales.values():
            change_price(item, "sale", value, "purchase edit", user_id, purchase.id)
        # Reversal can restore this purchase's prior price. The snapshot above
        # was validated under the same locks, so use the post-reversal rate.
        rows = [dict(row) for row in rows]
        for row in rows:
            if "sale_price" in row:
                from app.models import Item
                row["expected_sale_price"] = str(db.session.get(Item, int(row["item_id"])).sale_price)
        payload = {**payload, "purchase_items": rows}
        purchase.purchase_items.clear()
        db.session.flush()
        PurchaseService._populate(purchase, payload, user_id, preserve_purchase_prices)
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
        purchase.purchase_status = "cancelled"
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
            "purchase_status": purchase.purchase_status.value,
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

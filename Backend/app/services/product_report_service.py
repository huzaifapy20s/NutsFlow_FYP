"""Aggregate each source separately: never multiply invoice rows by stock joins."""
from collections import defaultdict
from decimal import Decimal

from app.models import Item, ParentProduct, Category, Sale, Purchase
from app.services.uom_service import money
from app.utils.validators import parse_date_value, parse_int

FILTERS = ("category_id", "parent_product_id", "variety_id", "grade_id", "item_id")


def matches(record, filters, *, historical=False):
    for name in FILTERS:
        if not filters.get(name): continue
        if name == "item_id": value = record.item_id if historical else record.id
        elif historical: value = getattr(record, f"{name}_snapshot")
        elif name == "category_id": value = record.parent_product.category_id if record.parent_product else None
        else: value = getattr(record, name)
        if value != parse_int(filters[name], name): return False
    return True


def allocated_lines(invoice, lines):
    """Allocate invoice discount/tax with an explicit final-line cent residual."""
    assigned = Decimal("0")
    for index, line in enumerate(lines):
        amount = invoice.total_amount - assigned if index == len(lines) - 1 else money(
            line.line_total * invoice.total_amount / invoice.subtotal) if invoice.subtotal else Decimal("0")
        assigned += amount
        yield line, amount


def invoices(model, filters):
    column = model.sale_date if model == Sale else model.purchase_date
    status = model.sale_status if model == Sale else model.purchase_status
    query = model.query.filter(status == "completed")
    for key, operator in (("date_from", "ge"), ("date_to", "le")):
        if filters.get(key):
            from sqlalchemy import func
            value = parse_date_value(filters[key], key)
            query = query.filter(func.date(column) >= value if operator == "ge" else func.date(column) <= value)
    return query.order_by(model.id).all()


class ProductReportService:
    @staticmethod
    def report(filters=None):
        filters = filters or {}
        group_by = filters.get("group_by", "variant")
        if group_by not in ("variant", "parent", "category"):
            raise ValueError("group_by must be variant, parent or category.")
        parents = {row.id: row.name for row in ParentProduct.query.all()}
        categories = {row.id: row.name for row in Category.query.all()}
        groups = {}
        def group(item, line=None):
            historical = line is not None
            parent_id = line.parent_product_id_snapshot if historical else item.parent_product_id
            category_id = line.category_id_snapshot if historical else item.parent_product.category_id if item.parent_product else None
            unit = line.base_unit if historical else item.unit
            entity_id = item.id if group_by == "variant" else parent_id if group_by == "parent" else category_id
            key = (entity_id, unit)
            if key not in groups:
                name = item.item_name if group_by == "variant" else parents.get(parent_id, line.parent_name_snapshot if historical else item.item_name) if group_by == "parent" else categories.get(category_id, line.category_snapshot if historical else item.category)
                groups[key] = {"id": entity_id, "name": name or "Unspecified", "unit": unit,
                    "sku": item.sku if group_by == "variant" else None,
                    "item_id": item.id if group_by == "variant" else None,
                    "parent_product_id": parent_id, "category_id": category_id,
                    **{name: Decimal("0") for name in ("stock_quantity", "inventory_value", "purchased_quantity", "purchase_amount", "sales_quantity", "sales_amount", "cogs")},
                    "low_stock_variants": 0}
            return groups[key]
        for item in Item.query.all():
            if not matches(item, filters): continue
            row = group(item)
            row["stock_quantity"] += item.stock_quantity
            row["inventory_value"] += item.stock_quantity * item.average_cost
            if item.is_sellable and item.is_low_stock: row["low_stock_variants"] += 1
        for sale in invoices(Sale, filters):
            for line, amount in allocated_lines(sale, list(sale.sale_items)):
                if not matches(line, filters, historical=True): continue
                row = group(line.item, line)
                row["sales_quantity"] += line.quantity
                row["sales_amount"] += amount
                row["cogs"] += money(line.quantity * line.unit_cost_snapshot)
        for purchase in invoices(Purchase, filters):
            for line, amount in allocated_lines(purchase, list(purchase.purchase_items)):
                if not matches(line, filters, historical=True): continue
                row = group(line.item, line)
                row["purchased_quantity"] += line.quantity
                row["purchase_amount"] += amount
        result = []
        for row in groups.values():
            row["gross_profit"] = row["sales_amount"] - row["cogs"]
            row["inventory_value"] = money(row["inventory_value"])
            result.append({name: str(value) if isinstance(value, Decimal) else value for name, value in row.items()})
        return sorted(result, key=lambda row: (row["name"].casefold(), row["unit"]))

    @staticmethod
    def period_sales(period, filters):
        if period not in ("daily", "monthly", "yearly"):
            raise ValueError("period must be daily, monthly or yearly.")
        totals = defaultdict(lambda: Decimal("0"))
        for sale in invoices(Sale, filters):
            key = sale.sale_date.strftime({"daily": "%Y-%m-%d", "monthly": "%Y-%m", "yearly": "%Y"}[period])
            for line, amount in allocated_lines(sale, list(sale.sale_items)):
                if matches(line, filters, historical=True): totals[key] += amount
        return [{"period": key, "total_sales": str(money(value))} for key, value in sorted(totals.items(), reverse=True)]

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
    if model == Purchase:
        return purchase_invoices(filters)
    if model == Sale:
        from types import SimpleNamespace
        from datetime import datetime, time
        from app.models import SaleAudit, JournalEntry, db
        audits=SaleAudit.query.order_by(SaleAudit.id).all()
        ids={a.sale_id for a in audits if a.action in ("created","corrected","cancelled")}
        rows=Sale.query.filter(Sale.sale_status=="completed",~Sale.id.in_(ids)).all()
        seen=set()
        def emit(snapshot, sign, stamp):
            if not snapshot:return
            lines=[]
            for source in snapshot["sale_items"]:
                item=db.session.get(Item,source["item_id"])
                lines.append(SimpleNamespace(item=item,item_id=item.id,base_unit=source["base_unit"],
                    quantity=sign*Decimal(source["base_quantity"]),unit_cost_snapshot=Decimal(source["unit_cost_snapshot"]),
                    line_total=sign*Decimal(source["line_total"]),
                    parent_product_id_snapshot=source.get("parent_product_id"),category_id_snapshot=source.get("category_id"),
                    variety_id_snapshot=source.get("variety_id"),grade_id_snapshot=source.get("grade_id"),
                    parent_name_snapshot=source.get("parent_product_name"),category_snapshot=source.get("category")))
            rows.append(SimpleNamespace(sale_date=stamp,total_amount=sign*Decimal(snapshot["total_amount"]),
                subtotal=sign*Decimal(snapshot["subtotal"]),sale_items=lines))
        for a in audits:
            if a.action not in ("created","corrected","cancelled"):continue
            if a.sale_id not in seen and a.action!="created":emit(a.old_values,1,datetime.fromisoformat(a.old_values["sale_date"]))
            seen.add(a.sale_id)
            if a.action in ("corrected","cancelled"):
                entry=db.session.get(JournalEntry,a.reversal_id)
                emit(a.old_values,-1,datetime.combine(entry.entry_date,time.min))
            if a.action in ("created","corrected"):
                entry=db.session.get(JournalEntry,a.journal_id) if a.journal_id else None
                stamp=datetime.combine(entry.entry_date,time.min) if entry else datetime.fromisoformat(a.new_values["sale_date"])
                emit(a.new_values,1,stamp)
        rows.extend(return_invoices("sales"))
        return [r for r in rows if (not filters.get("date_from") or r.sale_date.date()>=parse_date_value(filters["date_from"],"date_from")) and (not filters.get("date_to") or r.sale_date.date()<=parse_date_value(filters["date_to"],"date_to"))]
    column = model.sale_date if model == Sale else model.purchase_date
    status = model.sale_status if model == Sale else model.purchase_status
    query = model.query.filter(status == "completed")
    for key, operator in (("date_from", "ge"), ("date_to", "le")):
        if filters.get(key):
            from sqlalchemy import func
            value = parse_date_value(filters[key], key)
            query = query.filter(func.date(column) >= value if operator == "ge" else func.date(column) <= value)
    return query.order_by(model.id).all()


def purchase_invoices(filters):
    from datetime import datetime, time
    from types import SimpleNamespace
    from app.models import db
    from app.services.purchase_history_service import posted_purchase_events
    audited_ids, events = posted_purchase_events()
    rows = Purchase.query.filter(Purchase.purchase_status == "completed", ~Purchase.id.in_(audited_ids)).all()
    for event in events:
        values, sign = event["values"], event["sign"]
        lines = []
        for source in values["purchase_items"]:
            item = db.session.get(Item, source["item_id"])
            lines.append(SimpleNamespace(item=item, item_id=item.id, base_unit=source["base_unit"],
                quantity=sign * Decimal(source["base_quantity"]), line_total=sign * Decimal(source["line_total"]),
                parent_product_id_snapshot=source.get("parent_product_id"), category_id_snapshot=source.get("category_id"),
                variety_id_snapshot=source.get("variety_id"), grade_id_snapshot=source.get("grade_id"),
                parent_name_snapshot=source.get("parent_product_name"), category_snapshot=source.get("category")))
        rows.append(SimpleNamespace(purchase_date=datetime.combine(event["date"], time.min),
            subtotal=sign * Decimal(values["subtotal"]), total_amount=sign * Decimal(values["total_amount"]), purchase_items=lines))
    rows.extend(return_invoices("purchases"))
    start = parse_date_value(filters["date_from"], "date_from") if filters.get("date_from") else None
    end = parse_date_value(filters["date_to"], "date_to") if filters.get("date_to") else None
    return [row for row in rows if (not start or row.purchase_date.date() >= start) and (not end or row.purchase_date.date() <= end)]


class ProductReportService:
    @staticmethod
    def period_purchases():
        totals = defaultdict(lambda: Decimal("0"))
        for purchase in purchase_invoices({}):
            totals[purchase.purchase_date.date().isoformat()] += purchase.total_amount
        return [{"period":key,"total_purchases":str(money(value))} for key,value in sorted(totals.items(), reverse=True)]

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
                row["cogs"] += getattr(line,"return_variance",Decimal("0"))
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


def return_invoices(kind):
    from types import SimpleNamespace
    from datetime import datetime, time
    from app.models import ReturnDocument, JournalEntry, db
    rows=[]
    for document in ReturnDocument.query.filter_by(kind=kind):
        for direction,journal_id in ((-1,document.journal_id),(1,document.reversal_id)):
            if not journal_id:continue
            journal=db.session.get(JournalEntry,journal_id)
            lines=[]
            for source in document.lines:
                q=Decimal(source["quantity"])
                cost=Decimal(source["historical_cost"])/q if kind=="sales" and source["condition"]=="sellable" else Decimal("0")
                lines.append(SimpleNamespace(item=db.session.get(Item,source["item_id"]),item_id=source["item_id"],base_unit=source["base_unit"],
                    quantity=direction*q,line_total=direction*Decimal(source["amount"]),unit_cost_snapshot=cost,
                    return_variance=-direction*(Decimal(source["carrying_value"])-Decimal(source["amount"])) if kind=="purchases" else Decimal("0"),
                    parent_product_id_snapshot=source.get("parent_product_id"),category_id_snapshot=source.get("category_id"),
                    variety_id_snapshot=source.get("variety_id"),grade_id_snapshot=source.get("grade_id"),
                    parent_name_snapshot=source.get("parent_product_name"),category_snapshot=source.get("category")))
            amount=direction*document.amount
            rows.append(SimpleNamespace(**{"sale_date" if kind=="sales" else "purchase_date":datetime.combine(journal.entry_date,time.min),
                "sale_items" if kind=="sales" else "purchase_items":lines},subtotal=amount,total_amount=amount))
    return rows

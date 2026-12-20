from app.models import db, PriceChange, PurchaseItem, Purchase, StockMovement
from app.services.uom_service import factor, decimal_value


def change_price(item, kind, value, source, user_id, reference_id=None, force=False):
    field = "purchase_price" if kind == "purchase" else "sale_price"
    value = decimal_value(value, field, zero=True)
    old = getattr(item, field)
    if force or old != value:
        db.session.add(PriceChange(item_id=item.id, kind=kind,
            old_rate=None if source == "initial" else old, new_rate=value,
            unit=getattr(item, "purchase_pricing_unit" if kind == "purchase" else "sale_pricing_unit"),
            source=source, reference_id=reference_id, created_by_id=user_id))
    setattr(item, field, value)


def effective_price_change(item, kind, exclude_purchase_id=None):
    """Ignore undo markers and purchases whose price contribution is no longer active."""
    for row in PriceChange.query.filter_by(item_id=item.id, kind=kind).order_by(PriceChange.id.desc()):
        if row.source in ("purchase reversal", "purchase edit"):
            continue
        if row.source == "purchase":
            if row.reference_id == exclude_purchase_id:
                continue
            purchase = db.session.get(Purchase, row.reference_id)
            if not purchase or purchase.purchase_status != "completed":
                continue
            if not PurchaseItem.query.filter_by(purchase_id=purchase.id, item_id=item.id).first():
                continue
        return row
    return None


def normalized_price(item, kind, row, *, old=False):
    value = row.old_rate if old else row.new_rate
    if value is None:
        return None
    unit = item.purchase_pricing_unit if kind == "purchase" else item.sale_pricing_unit
    return value / factor(row.unit, item.unit) * factor(unit, item.unit)


def purchase_owns_price(item, kind, purchase_id):
    row = effective_price_change(item, kind)
    value = getattr(item, "purchase_price" if kind == "purchase" else "sale_price")
    return bool(row and row.source == "purchase" and row.reference_id == purchase_id
                and normalized_price(item, kind, row) == value)


def newer_price_update(item, kind, purchase):
    row = effective_price_change(item, kind)
    if not row:
        return False
    if row.source == "purchase":
        return row.reference_id > purchase.id
    if row.source == "manual":
        # Both timestamps originate from the database; normalize aware/naive
        # representations before comparing legacy SQLite/PostgreSQL fixtures.
        from datetime import timezone
        stamp = lambda value: value.astimezone(timezone.utc).replace(tzinfo=None) if value.tzinfo else value
        return stamp(row.created_at) >= stamp(purchase.created_at)
    return False


def reverse_purchase_prices(purchase, user_id):
    for item in {line.item_id: line.item for line in purchase.purchase_items}.values():
        for kind in ("purchase", "sale"):
            if not purchase_owns_price(item, kind, purchase.id):
                continue
            previous = effective_price_change(item, kind, exclude_purchase_id=purchase.id)
            if previous:
                rate = normalized_price(item, kind, previous)
            else:
                first = PriceChange.query.filter_by(item_id=item.id, kind=kind).order_by(PriceChange.id).first()
                rate = normalized_price(item, kind, first, old=True) if first else None
            if rate is not None:
                change_price(item, kind, rate, "purchase reversal", user_id, purchase.id)


def actual_rates(item):
    rows = (PurchaseItem.query.join(Purchase).filter(PurchaseItem.item_id == item.id, Purchase.purchase_status == "completed")
            .order_by(Purchase.purchase_date.desc(), Purchase.id.desc(), PurchaseItem.id.desc()).limit(2).all())
    return [row.purchase_rate / factor(row.pricing_unit, item.unit) * factor(item.purchase_pricing_unit, item.unit) for row in rows]


def pricing_details(item):
    rates = actual_rates(item)
    initial = PriceChange.query.filter_by(item_id=item.id, kind="purchase", source="initial").order_by(PriceChange.id).first()
    cost_available = bool(rates) or StockMovement.query.filter_by(item_id=item.id).first() is not None
    display_unit = "kg" if item.unit == "g" else item.unit
    average = item.average_cost * factor(display_unit, item.unit)
    selling = item.sale_price / factor(item.sale_pricing_unit, item.unit) * factor(display_unit, item.unit)
    return dict(cost_available=cost_available, cost_display_unit=display_unit,
        average_cost_display=str(average) if cost_available else None,
        gross_profit_display=str(selling - average) if cost_available else None,
        initial_purchase_price=str(initial.new_rate / factor(initial.unit, item.unit) * factor(item.purchase_pricing_unit, item.unit)) if initial else None,
        latest_purchase_price=str(rates[0]) if rates else None,
        previous_purchase_price=str(rates[1]) if len(rates) > 1 else None,
        purchase_rate_difference=str(rates[0]-rates[1]) if len(rates)>1 else None)

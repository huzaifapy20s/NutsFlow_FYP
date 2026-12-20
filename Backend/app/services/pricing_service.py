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

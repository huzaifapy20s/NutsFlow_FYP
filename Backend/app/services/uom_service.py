"""Authoritative decimal UOM arithmetic. Quantities are grams for weight items.

Currency is rounded per line to cents using ROUND_HALF_UP. Measured quantities
must be exact multiples of the product's base-unit weighing increment. Amount
targets are rounded to that increment and the resulting payable is explicit.
"""
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

FACTORS = {"kg": Decimal("1000"), "g": Decimal("1"), "mg": Decimal("0.001")}
QUANTUM = Decimal("0.000001")
COST_QUANTUM = Decimal("0.000000000001")


def decimal_value(value, name="value", *, zero=False):
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError(f"{name} must be a valid decimal.") from exc
    if not result.is_finite() or result < 0 or (not zero and result == 0):
        raise ValueError(f"{name} must be {'non-negative' if zero else 'greater than zero'} and finite.")
    if result > Decimal("999999999999"):
        raise ValueError(f"{name} is too large.")
    return result


def money(value):
    result = Decimal(value)
    if not result.is_finite() or abs(result) > Decimal("99999999.99"):
        raise ValueError("Monetary amount exceeds the supported invoice limit of 99,999,999.99.")
    return result.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def factor(unit, base_unit="g"):
    if base_unit == "g":
        if unit not in FACTORS:
            raise ValueError(f"Unsupported weight unit: {unit}.")
        return FACTORS[unit]
    if unit != base_unit:
        raise ValueError(f"Unit must be {base_unit} for this product.")
    return Decimal("1")


def to_base(value, unit, base_unit="g", *, zero=False):
    quantity = decimal_value(value, "quantity", zero=zero) * factor(unit, base_unit)
    if quantity != quantity.quantize(QUANTUM):
        raise ValueError("Quantity exceeds six decimal places in the base unit.")
    return quantity


def configuration(payload, item=None):
    base = payload.get("base_unit", payload.get("unit", item.unit if item else "g"))
    if not isinstance(base, str) or not base.strip() or len(base) > 30:
        raise ValueError("A valid base unit is required.")
    # The legacy create API may still supply kg/mg as its entry unit.
    base = "g" if base in FACTORS else base.strip()
    if item and base != item.unit:
        raise ValueError("An existing product's base unit cannot be changed. Create a new product.")
    weight = base == "g"
    result = {"unit": base}
    for operation, default_name in (("purchase", "default_purchase_unit"), ("selling", "default_selling_unit")):
        allowed_name = f"allowed_{operation}_units"
        allowed = payload.get(allowed_name, getattr(item, allowed_name, None) or (list(FACTORS) if weight else [base]))
        if not isinstance(allowed, list) or not allowed or len(allowed) != len(set(allowed)):
            raise ValueError(f"{allowed_name} must be a non-empty list of distinct units.")
        for unit in allowed:
            factor(unit, base)
        default = payload.get(default_name, getattr(item, default_name, None) or ("kg" if weight else base))
        if default not in allowed:
            raise ValueError(f"{default_name} must be one of the allowed units.")
        result[allowed_name], result[default_name] = allowed, default
    for name in ("sale_pricing_unit", "purchase_pricing_unit"):
        unit = payload.get(name, getattr(item, name, None) or ("kg" if weight else base))
        factor(unit, base)
        result[name] = unit
    precision = decimal_value(payload.get("weight_precision", getattr(item, "weight_precision", None) or "0.001"), "weight_precision")
    if precision < QUANTUM or precision != precision.quantize(QUANTUM):
        raise ValueError("Weighing increment must be at least 0.000001 base units with at most six decimal places.")
    result["weight_precision"] = precision
    return result


def calculate_line(item, row, *, purchase=False):
    base = item.unit
    selected = row.get("selected_unit") or (item.default_purchase_unit if purchase else item.default_selling_unit)
    allowed = item.allowed_purchase_units if purchase else item.allowed_selling_units
    if selected not in allowed:
        raise ValueError(f"Unit {selected} is not allowed for {item.item_name}.")
    conversion = factor(selected, base)
    if "conversion_factor" in row and decimal_value(row["conversion_factor"], "conversion_factor") != conversion:
        raise ValueError("Invalid conversion factor for the selected unit.")
    pricing = row.get("pricing_unit") or (item.purchase_pricing_unit if purchase else item.sale_pricing_unit)
    price_factor = factor(pricing, base)
    rate = decimal_value(row.get("unit_cost" if purchase else "unit_price", item.purchase_price if purchase else item.sale_price), "rate")
    if rate != rate.quantize(Decimal("0.00000001")):
        raise ValueError("Rate supports at most eight decimal places.")
    mode = "weight" if purchase else row.get("selling_mode", "weight")
    if mode not in ("weight", "amount") or (mode == "amount" and base != "g"):
        raise ValueError("Invalid selling mode for this product.")
    requested = None
    if mode == "amount":
        requested = decimal_value(row.get("requested_amount"), "requested_amount")
        if requested != money(requested):
            raise ValueError("Requested amount supports at most two decimal places.")
        target = requested * price_factor / rate
        measured_base = (target / item.weight_precision).quantize(Decimal("1"), rounding=ROUND_HALF_UP) * item.weight_precision
        entered = measured_base / conversion
    else:
        entered = decimal_value(row.get("quantity"), "quantity")
        measured_base = to_base(entered, selected, base)
        target = measured_base
    actual = row.get("actual_measured_quantity")
    if not purchase and actual not in (None, ""):
        measured_base = to_base(actual, selected, base)
    if measured_base <= 0:
        raise ValueError("Weight rounds to zero. Increase the amount or use a finer weighing increment.")
    if not purchase and measured_base % item.weight_precision != 0:
        raise ValueError(f"Measured quantity must match the {item.weight_precision} {base} weighing increment.")
    if measured_base != measured_base.quantize(QUANTUM):
        raise ValueError("Quantity exceeds storage precision.")
    if entered != entered.quantize(Decimal("0.000000001")) or measured_base / conversion != (measured_base / conversion).quantize(Decimal("0.000000001")):
        raise ValueError("Entered quantities support at most nine decimal places.")
    total = money(measured_base * rate / price_factor)
    if total <= 0:
        raise ValueError("Line amount must be at least 0.01.")
    return dict(quantity=measured_base, entered_quantity=entered,
                actual_measured_quantity=measured_base / conversion,
                selected_unit=selected, base_unit=base, conversion_factor=conversion,
                pricing_unit=pricing, rate=rate, line_total=total,
                selling_mode=mode, requested_amount=requested,
                target_base_quantity=target)


def serialize_line(line):
    names = ("entered_quantity", "actual_measured_quantity", "conversion_factor", "requested_amount")
    data = {name: str(getattr(line, name)) if getattr(line, name, None) is not None else None for name in names}
    data.update({name: getattr(line, name) for name in ("selected_unit", "base_unit", "pricing_unit")})
    data["base_quantity"] = str(line.quantity)
    data["quantity"] = str(line.actual_measured_quantity)
    if hasattr(line, "selling_mode"):
        data["selling_mode"] = line.selling_mode
    return data

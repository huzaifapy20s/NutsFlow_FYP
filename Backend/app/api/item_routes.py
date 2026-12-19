from datetime import date
from decimal import Decimal

from flask import Blueprint, request
from flask_jwt_extended import get_jwt_identity, jwt_required

from app.models import ParentProduct, SkuChange, Item, StockMovement, MovementType, ReferenceType, db
from app.services.sku_service import generate_sku, register_sku
from app.services.catalog_service import CatalogService, metadata
from app.auth.decorators import role_required
from sqlalchemy.exc import IntegrityError
from app.services.uom_service import configuration, decimal_value, to_base, money, COST_QUANTUM, FACTORS, factor
from app.services.transaction_service import atomic_commerce, lock_items
from app.services.accounting_service import AccountingService
from app.utils.api_response import error_response, success_response
from app.utils.validators import require_fields, parse_int
from app.services.listing_service import listing_response
from app.utils.pagination import query_response

item_bp = Blueprint("item_bp", __name__)


def serialize_item(item):
    data = {name: getattr(item, name) for name in (
        "id", "item_name", "sku", "category", "unit", "default_purchase_unit", "default_selling_unit",
        "allowed_purchase_units", "allowed_selling_units", "sale_pricing_unit", "purchase_pricing_unit", "is_active")}
    data.update({name: str(getattr(item, name)) for name in (
        "average_cost", "sale_price", "purchase_price", "stock_quantity", "low_stock_threshold", "weight_precision")})
    data.update(metadata(item))
    data["sku_aliases"] = [identifier.sku for identifier in item.sku_identifiers]
    data["inventory_value"] = str(money(item.stock_quantity * item.average_cost))
    data.update(base_unit=item.unit, is_weight_based=item.unit == "g", is_low_stock=item.is_low_stock)
    return data


def record_stock_change(item, old_quantity, user_id, opening=False):
    change = item.stock_quantity - old_quantity
    if not change:
        return
    db.session.add(StockMovement(item=item,
        movement_type=MovementType.ADJUSTMENT_IN if change > 0 else MovementType.ADJUSTMENT_OUT,
        reference_type=ReferenceType.MANUAL, reference_id=item.id, quantity=abs(change),
        unit_cost=item.average_cost, created_by_id=user_id,
        note="Opening stock" if opening else "Manual stock adjustment"))
    value = money(abs(change) * item.average_cost)
    if value:
        inventory = AccountingService.get_chart_account_by_code("1200")
        offset = AccountingService.get_chart_account_by_code("3000" if opening else "6000")
        debit, credit = (inventory, offset) if change > 0 else (offset, inventory)
        AccountingService.create_journal_entry(entry_date=date.today(), reference_type=ReferenceType.MANUAL,
            reference_id=item.id, description="Opening stock" if opening else "Stock adjustment",
            created_by_id=user_id, lines=[
                {"account_id": debit.id, "debit_amount": value},
                {"account_id": credit.id, "credit_amount": value}])


@item_bp.get("")
@jwt_required()
def list_items():
    if request.args.get("lookup") != "true":
        return listing_response("items")
    query = Item.query
    if request.args.get("include_inactive") != "true":
        query = query.filter(Item.is_active.is_(True))
    try:
        for field in ("parent_product_id", "variety_id", "grade_id"):
            if request.args.get(field):
                query = query.filter(getattr(Item, field) == parse_int(request.args[field], field))
        if request.args.get("category_id"):
            query = query.join(ParentProduct).filter(ParentProduct.category_id == parse_int(request.args["category_id"], "category_id"))
    except ValueError as exc:
        return error_response(str(exc), 400)
    if request.args.get("stock_status") == "low": query = query.filter(Item.stock_quantity <= Item.low_stock_threshold)
    if request.args.get("stock_status") == "out": query = query.filter(Item.stock_quantity <= 0)
    if request.args.get("stock_status") == "available": query = query.filter(Item.stock_quantity > 0)
    items = query.order_by(Item.created_at.asc(), Item.id.asc()).all()
    term = request.args.get("q", "").strip().casefold()
    data = [serialize_item(item) for item in items]
    if request.args.get("include_inactive") != "true": data = [row for row in data if row["is_sellable"]]
    if term:
        data = [row for row in data if term in " ".join(str(row.get(name) or "") for name in
            ("item_name", "sku", "category", "parent_product_name", "variety_name", "grade_name", "origin", "size", "processing", "form")).casefold()
            or any(term in alias.casefold() for alias in row["sku_aliases"])]
    return success_response(data, "Items fetched successfully.")


@item_bp.post("")
@role_required("admin")
def create_item():
    try:
        return _create_item(request.get_json() or {}, int(get_jwt_identity()))
    except ValueError as exc:
        return error_response(str(exc), 400)
    except IntegrityError:
        db.session.rollback()
        return error_response("This SKU or variant identity already exists. Select the existing item.", 400)
    except Exception:
        db.session.rollback()
        return error_response("Failed to create item.", 500)


@atomic_commerce
def _create_item(payload, user_id):
    require_fields(payload, [])
    payload = dict(payload)
    if not payload.get("parent_product_id"):
        require_fields(payload, ["item_name", "category"])
        payload["parent_product_id"] = CatalogService.legacy_parent(payload)
    parent, variety, grade, attributes, key = CatalogService.resolve(payload)
    legacy = "stock_unit" not in payload and "base_unit" not in payload and not any(
        name in payload for name in ("default_purchase_unit", "default_selling_unit", "sale_pricing_unit", "purchase_pricing_unit"))
    legacy_unit = payload.get("unit") if legacy else None
    config_payload = dict(payload)
    if legacy_unit in FACTORS:
        for name in ("default_purchase_unit", "default_selling_unit", "sale_pricing_unit", "purchase_pricing_unit"):
            config_payload[name] = legacy_unit
    config = configuration(config_payload)
    entry_unit = payload.get("stock_unit", payload.get("unit", config["unit"]))
    cost = decimal_value(payload.get("average_cost", 0), "average_cost", zero=True)
    if legacy_unit in FACTORS:
        cost /= factor(legacy_unit, config["unit"])
    item = Item(sku=generate_sku(parent, variety, grade), **config,
        average_cost=cost.quantize(COST_QUANTUM),
        sale_price=decimal_value(payload.get("sale_price", 0), "sale_price", zero=True),
        purchase_price=decimal_value(payload.get("purchase_price", payload.get("average_cost", 0) if legacy else 0), "purchase_price", zero=True),
        stock_quantity=to_base(payload.get("stock_quantity", 0), entry_unit, config["unit"], zero=True),
        low_stock_threshold=to_base(payload.get("low_stock_threshold", 0), entry_unit, config["unit"], zero=True))
    CatalogService.apply_identity(item, payload)
    if "is_active" in payload:
        if not isinstance(payload["is_active"], bool): raise ValueError("is_active must be true or false.")
        item.is_active = payload["is_active"]
    db.session.add(item)
    db.session.flush()
    register_sku(item)
    record_stock_change(item, Decimal("0"), user_id, opening=True)
    db.session.commit()
    return success_response(serialize_item(item), "Item created successfully.", 201)


@item_bp.get("/<int:item_id>")
@jwt_required()
def get_item(item_id):
    item = db.session.get(Item, item_id)
    return success_response(serialize_item(item), "Item fetched successfully.") if item else error_response("Item not found.", 404)


@item_bp.put("/<int:item_id>")
@role_required("admin")
def update_item(item_id):
    try:
        return _update_item(item_id, request.get_json() or {}, int(get_jwt_identity()))
    except ValueError as exc:
        return error_response(str(exc), 400)
    except IntegrityError:
        db.session.rollback()
        return error_response("An equivalent variant already exists.", 400)
    except Exception:
        db.session.rollback()
        return error_response("Failed to update item.", 500)


@atomic_commerce
def _update_item(item_id, payload, user_id):
    require_fields(payload, [])
    item = lock_items([item_id]).get(item_id)
    if not item:
        return error_response("Item not found.", 404)
    old_quantity = item.stock_quantity
    config = configuration(payload, item)
    for name, value in config.items():
        setattr(item, name, value)
    if "sku" in payload and payload["sku"] != item.sku:
        raise ValueError("Use the administrator SKU correction action with a reason to change an existing SKU.")
    if any(name in payload for name in ("parent_product_id", "variety_id", "grade_id", "origin", "size", "processing", "form")):
        CatalogService.apply_identity(item, payload)
    for name in (() if item.parent_product_id else ("item_name", "category")):
        if name in payload:
            require_fields(payload, [name])
            setattr(item, name, payload[name].strip())
    for name in ("sale_price", "purchase_price"):
        if name in payload:
            setattr(item, name, decimal_value(payload[name], name, zero=True))
    if "average_cost" in payload:
        cost = decimal_value(payload["average_cost"], "average_cost", zero=True).quantize(COST_QUANTUM)
        if "stock_unit" not in payload and payload.get("unit") in FACTORS:
            cost = (cost / factor(payload["unit"], item.unit)).quantize(COST_QUANTUM)
        if cost != item.average_cost and (item.stock_quantity or item.stock_movements):
            raise ValueError("Average cost is maintained by purchases; it cannot be overwritten on an existing stock ledger.")
        item.average_cost = cost
    entry_unit = payload.get("stock_unit", payload.get("unit", item.unit))
    for name in ("stock_quantity", "low_stock_threshold"):
        if name in payload:
            setattr(item, name, to_base(payload[name], entry_unit, item.unit, zero=True))
    if "is_active" in payload:
        if not isinstance(payload["is_active"], bool): raise ValueError("is_active must be true or false.")
        item.is_active = payload["is_active"]
    record_stock_change(item, old_quantity, user_id)
    db.session.commit()
    return success_response(serialize_item(item), "Item updated successfully.")


@item_bp.delete("/<int:item_id>")
@role_required("admin")
def delete_item(item_id):
    return update_active(item_id)


@atomic_commerce
def update_active(item_id):
    item = lock_items([item_id]).get(item_id)
    if not item:
        return error_response("Item not found.", 404)
    item.is_active = False
    db.session.commit()
    return success_response({"id": item.id}, "Item deactivated successfully.")


@item_bp.post("/sku-preview")
@jwt_required()
def preview_sku():
    try:
        return success_response(CatalogService.preview(request.get_json() or {}))
    except ValueError as exc:
        return error_response(str(exc), 400)


@item_bp.post("/<int:item_id>/sku-correction")
@role_required("admin")
def correct_sku(item_id):
    try:
        item = CatalogService.correct_sku(item_id, request.get_json() or {}, int(get_jwt_identity()))
        return success_response(serialize_item(item), "SKU corrected. Historical aliases and invoices preserved.")
    except (ValueError, LookupError) as exc:
        return error_response(str(exc), 404 if isinstance(exc, LookupError) else 400)


@item_bp.get("/<int:item_id>/sku-history")
@role_required("admin")
def sku_history(item_id):
    if request.args.get("lookup") != "true":
        try:
            return query_response(SkuChange.query.filter_by(item_id=item_id), lambda row: {"id": row.id,
                "old_sku": row.old_sku, "new_sku": row.new_sku, "reason": row.reason, "created_by_id": row.created_by_id,
                "created_at": row.created_at.isoformat()}, sorts={"id": SkuChange.id, "date": SkuChange.created_at})
        except ValueError as exc:
            return error_response(str(exc), 400)
    return success_response([{"old_sku": row.old_sku, "new_sku": row.new_sku, "reason": row.reason,
        "created_by_id": row.created_by_id, "created_at": row.created_at.isoformat()}
        for row in SkuChange.query.filter_by(item_id=item_id).order_by(SkuChange.id).all()])


@item_bp.get("/<int:item_id>/movements")
@jwt_required()
def item_movements(item_id):
    if request.args.get("lookup") != "true":
        try:
            query = StockMovement.query.filter_by(item_id=item_id)
            return query_response(query, lambda row: {"id": row.id, "movement_type": row.movement_type.value,
                "quantity": str(row.quantity), "unit": row.item.unit, "unit_cost": str(row.unit_cost) if row.unit_cost is not None else None,
                "reference_type": row.reference_type.value, "reference_id": row.reference_id, "note": row.note, "created_at": row.created_at.isoformat()},
                sorts={"id": StockMovement.id, "date": StockMovement.created_at})
        except ValueError as exc:
            return error_response(str(exc), 400)
    return success_response([{"id": row.id, "movement_type": row.movement_type.value, "quantity": str(row.quantity),
        "unit": row.item.unit, "unit_cost": str(row.unit_cost) if row.unit_cost is not None else None,
        "reference_type": row.reference_type.value, "reference_id": row.reference_id, "note": row.note,
        "created_at": row.created_at.isoformat()} for row in StockMovement.query.filter_by(item_id=item_id).order_by(StockMovement.id.desc()).all()])

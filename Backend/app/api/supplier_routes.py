from datetime import date

from flask import Blueprint, request
from flask_jwt_extended import get_jwt_identity, jwt_required

from app.models import Supplier, db
from app.services.accounting_service import AccountingService, ZERO, strict_money
from app.services.listing_service import listing_response
from app.services.transaction_service import acquire_commerce_lock
from app.services.uom_service import money
from app.utils.api_response import error_response, success_response

supplier_bp = Blueprint("supplier_bp", __name__)


def _serialize_supplier(supplier: Supplier) -> dict:
    return {
        "id": supplier.id,
        "supplier_name": supplier.supplier_name,
        "contact_person": supplier.contact_person,
        "phone": supplier.phone,
        "email": supplier.email,
        "address": supplier.address,
        "opening_balance": str(money(supplier.opening_balance)),
        "current_balance": str(money(supplier.current_balance)),
        "opening_journal_id": supplier.opening_journal_id,
        "is_active": supplier.is_active,
    }


@supplier_bp.get("")
@jwt_required()
def list_suppliers():
    if request.args.get("lookup") != "true":
        return listing_response("suppliers")
    suppliers = (
        Supplier.query.filter_by(is_active=True)
        .order_by(Supplier.created_at.asc(), Supplier.id.asc())
        .all()
    )
    return success_response(
        [_serialize_supplier(supplier) for supplier in suppliers],
        "Suppliers fetched successfully.",
    )


@supplier_bp.post("")
@jwt_required()
def create_supplier():
    try:
        acquire_commerce_lock()
        payload = request.get_json() or {}
        opening_balance = strict_money(
            payload.get("opening_balance", 0), "opening_balance", allow_zero=True
        )
        supplier = Supplier(
            supplier_name=payload["supplier_name"].strip(),
            contact_person=payload.get("contact_person"),
            phone=payload.get("phone"),
            email=payload.get("email"),
            address=payload.get("address"),
            opening_balance=opening_balance,
            current_balance=opening_balance,
        )
        db.session.add(supplier)
        db.session.flush()

        if opening_balance > ZERO:
            AccountingService.create_opening_balance_entry(
                entity_type="supplier",
                entity=supplier,
                amount=opening_balance,
                entry_date=date.today(),
                created_by_id=int(get_jwt_identity()),
            )

        db.session.commit()
        return success_response(
            _serialize_supplier(supplier), "Supplier created successfully.", 201
        )
    except KeyError as exc:
        db.session.rollback()
        return error_response(f"Missing required field: {exc.args[0]}", 400)
    except ValueError as exc:
        db.session.rollback()
        return error_response(str(exc), 400)
    except LookupError as exc:
        db.session.rollback()
        return error_response(str(exc), 404)
    except Exception:
        db.session.rollback()
        return error_response("Failed to create supplier.", 500)


@supplier_bp.get("/<int:supplier_id>")
@jwt_required()
def get_supplier(supplier_id: int):
    supplier = db.session.get(Supplier, supplier_id)
    if not supplier:
        return error_response("Supplier not found.", 404)

    return success_response(
        _serialize_supplier(supplier),
        "Supplier fetched successfully.",
    )


@supplier_bp.put("/<int:supplier_id>")
@jwt_required()
def update_supplier(supplier_id: int):
    try:
        supplier = db.session.get(Supplier, supplier_id)
        if not supplier:
            return error_response("Supplier not found.", 404)

        payload = request.get_json() or {}

        if "opening_balance" in payload:
            requested_opening = strict_money(
                payload["opening_balance"], "opening_balance", allow_zero=True
            )
            if requested_opening != money(supplier.opening_balance):
                return error_response(
                    "Opening balance is immutable and cannot be modified after creation.",
                    400,
                )
        if "current_balance" in payload:
            requested_current = strict_money(
                payload["current_balance"],
                "current_balance",
                allow_zero=True,
                allow_negative=True,
            )
            if requested_current != money(supplier.current_balance):
                return error_response(
                    "Supplier current_balance is ledger-derived and cannot be edited directly.",
                    400,
                )

        if "supplier_name" in payload:
            supplier.supplier_name = payload["supplier_name"].strip()
        if "contact_person" in payload:
            supplier.contact_person = payload["contact_person"]
        if "phone" in payload:
            supplier.phone = payload["phone"]
        if "email" in payload:
            supplier.email = payload["email"]
        if "address" in payload:
            supplier.address = payload["address"]
        if "is_active" in payload:
            supplier.is_active = bool(payload["is_active"])

        db.session.commit()
        return success_response(
            _serialize_supplier(supplier), "Supplier updated successfully.", 200
        )
    except ValueError as exc:
        db.session.rollback()
        return error_response(str(exc), 400)
    except Exception:
        db.session.rollback()
        return error_response("Failed to update supplier.", 500)


@supplier_bp.delete("/<int:supplier_id>")
@jwt_required()
def delete_supplier(supplier_id: int):
    supplier = db.session.get(Supplier, supplier_id)
    if not supplier:
        return error_response("Supplier not found.", 404)

    supplier.is_active = False
    db.session.commit()
    return success_response({"id": supplier.id}, "Supplier deactivated successfully.", 200)

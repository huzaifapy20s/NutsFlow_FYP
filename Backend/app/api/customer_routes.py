from datetime import date

from flask import Blueprint, request
from flask_jwt_extended import get_jwt_identity, jwt_required

from app.models import Customer, db
from app.services.accounting_service import AccountingService, ZERO, strict_money
from app.services.listing_service import listing_response
from app.services.transaction_service import acquire_commerce_lock
from app.services.uom_service import money
from app.utils.api_response import error_response, success_response
from app.utils.validators import require_fields, validate_email, validate_phone

customer_bp = Blueprint("customer_bp", __name__)


def _serialize_customer(customer: Customer) -> dict:
    return {
        "id": customer.id,
        "full_name": customer.full_name,
        "phone": customer.phone,
        "email": customer.email,
        "address": customer.address,
        "opening_balance": str(money(customer.opening_balance)),
        "current_balance": str(money(customer.current_balance)),
        "opening_journal_id": customer.opening_journal_id,
        "is_active": customer.is_active,
    }


@customer_bp.get("")
@jwt_required()
def list_customers():
    if request.args.get("lookup") != "true":
        return listing_response("customers")
    customers = (
        Customer.query.filter_by(is_active=True)
        .order_by(Customer.created_at.asc(), Customer.id.asc())
        .all()
    )
    return success_response(
        [_serialize_customer(customer) for customer in customers],
        "Customers fetched successfully.",
    )


@customer_bp.post("")
@jwt_required()
def create_customer():
    try:
        acquire_commerce_lock()
        payload = request.get_json() or {}
        require_fields(payload, ["full_name", "phone", "email", "address", "opening_balance"])
        validate_email(payload["email"])
        validate_phone(payload["phone"])
        opening_balance = strict_money(
            payload["opening_balance"], "opening_balance", allow_zero=True
        )
        customer = Customer(
            full_name=payload["full_name"].strip(),
            phone=payload["phone"],
            email=payload["email"],
            address=payload["address"],
            opening_balance=opening_balance,
            current_balance=opening_balance,
        )
        db.session.add(customer)
        db.session.flush()

        if opening_balance > ZERO:
            AccountingService.create_opening_balance_entry(
                entity_type="customer",
                entity=customer,
                amount=opening_balance,
                entry_date=date.today(),
                created_by_id=int(get_jwt_identity()),
            )

        db.session.commit()
        return success_response(
            _serialize_customer(customer), "Customer created successfully.", 201
        )
    except ValueError as exc:
        db.session.rollback()
        return error_response(str(exc), 400)
    except LookupError as exc:
        db.session.rollback()
        return error_response(str(exc), 404)
    except Exception:
        db.session.rollback()
        return error_response("Failed to create customer.", 500)


@customer_bp.get("/<int:customer_id>")
@jwt_required()
def get_customer(customer_id: int):
    customer = db.session.get(Customer, customer_id)
    if not customer:
        return error_response("Customer not found.", 404)

    return success_response(
        _serialize_customer(customer),
        "Customer fetched successfully.",
    )


@customer_bp.put("/<int:customer_id>")
@jwt_required()
def update_customer(customer_id: int):
    try:
        customer = db.session.get(Customer, customer_id)
        if not customer:
            return error_response("Customer not found.", 404)

        payload = request.get_json() or {}

        if "opening_balance" in payload:
            requested_opening = strict_money(
                payload["opening_balance"], "opening_balance", allow_zero=True
            )
            if requested_opening != money(customer.opening_balance):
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
            if requested_current != money(customer.current_balance):
                return error_response(
                    "Customer current_balance is ledger-derived and cannot be edited directly.",
                    400,
                )

        if "full_name" in payload:
            customer.full_name = payload["full_name"].strip()
        if "phone" in payload:
            customer.phone = payload["phone"]
        if "email" in payload:
            customer.email = payload["email"]
        if "address" in payload:
            customer.address = payload["address"]
        if "is_active" in payload:
            customer.is_active = bool(payload["is_active"])

        db.session.commit()
        return success_response(
            _serialize_customer(customer), "Customer updated successfully.", 200
        )
    except ValueError as exc:
        db.session.rollback()
        return error_response(str(exc), 400)
    except Exception:
        db.session.rollback()
        return error_response("Failed to update customer.", 500)


@customer_bp.delete("/<int:customer_id>")
@jwt_required()
def delete_customer(customer_id: int):
    customer = db.session.get(Customer, customer_id)
    if not customer:
        return error_response("Customer not found.", 404)

    customer.is_active = False
    db.session.commit()
    return success_response({"id": customer.id}, "Customer deactivated successfully.", 200)

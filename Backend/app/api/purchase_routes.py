from flask import Blueprint, request
from flask_jwt_extended import get_jwt_identity

from app.models import Purchase, PurchaseAudit, User, db
from app.services.purchase_service import PurchaseService
from app.utils.api_response import error_response, success_response
from app.services.listing_service import listing_response
from app.utils.pagination import query_response

from app.auth.decorators import role_required

purchase_bp = Blueprint("purchase_bp", __name__)


@purchase_bp.post("/preview")
@role_required("admin")
def preview_purchase():
    try:
        return success_response(PurchaseService.preview(request.get_json() or {}))
    except ValueError as exc:
        return error_response(str(exc), 400)
    except LookupError as exc:
        return error_response(str(exc), 404)


@purchase_bp.post("")
@role_required("admin")
def create_purchase():
    try:
        result = PurchaseService.create_purchase(request.get_json() or {}, int(get_jwt_identity()))
        return success_response(result, "Purchase created successfully.", 201)
    except ValueError as exc:
        db.session.rollback()
        return error_response(str(exc), 400)
    except LookupError as exc:
        db.session.rollback()
        return error_response(str(exc), 404)
    except Exception:
        db.session.rollback()
        return error_response("Failed to create purchase.", 500)


@purchase_bp.get("")
@role_required("admin")
def list_purchases():
    if request.args.get("lookup") != "true": return listing_response("purchases")
    purchases = (
        Purchase.query.order_by(Purchase.created_at.asc(), Purchase.id.asc()).all()
    )
    return success_response(
        [
            {
                "id": purchase.id,
                "invoice_number": purchase.invoice_number,
                "purchase_date": purchase.purchase_date.isoformat(),
                "supplier_name": purchase.supplier.supplier_name,
                "total_amount": str(purchase.total_amount),
                "paid_amount": str(purchase.paid_amount),
                "balance_due": str(purchase.balance_due),
                "payment_status": purchase.payment_status.value,
                "purchase_status": purchase.purchase_status.value,
            }
            for purchase in purchases
        ],
        "Purchases fetched successfully.",
    )


@purchase_bp.get("/<int:purchase_id>")
@role_required("admin")
def get_purchase(purchase_id: int):
    purchase = Purchase.query.get(purchase_id)
    if not purchase:
        return error_response("Purchase not found.", 404)

    return success_response(PurchaseService.serialize_purchase(purchase), "Purchase fetched successfully.", 200)


@purchase_bp.put("/<int:purchase_id>")
@role_required("admin")
def update_purchase(purchase_id: int):
    try:
        result = PurchaseService.update_purchase(purchase_id, request.get_json() or {}, int(get_jwt_identity()))
        return success_response(result, "Purchase updated successfully.", 200)
    except ValueError as exc:
        db.session.rollback()
        return error_response(str(exc), 400)
    except LookupError as exc:
        db.session.rollback()
        return error_response(str(exc), 404)
    except Exception:
        db.session.rollback()
        return error_response("Failed to update purchase.", 500)


@purchase_bp.post("/<int:purchase_id>/cancel")
@purchase_bp.delete("/<int:purchase_id>")
@role_required("admin")
def delete_purchase(purchase_id: int):
    try:
        result = PurchaseService.cancel_purchase(purchase_id, request.get_json(silent=True) or {}, int(get_jwt_identity()))
        return success_response(result, "Purchase cancelled; invoice and audit records retained.", 200)
    except ValueError as exc:
        db.session.rollback()
        return error_response(str(exc), 400)
    except LookupError as exc:
        db.session.rollback()
        return error_response(str(exc), 404)
    except Exception:
        db.session.rollback()
        return error_response("Failed to cancel purchase.", 500)


@purchase_bp.get("/<int:purchase_id>/history")
@role_required("admin")
def purchase_history(purchase_id):
    if not db.session.get(Purchase, purchase_id):
        return error_response("Purchase not found.", 404)
    try:
        return query_response(PurchaseAudit.query.filter_by(purchase_id=purchase_id),
            lambda row: dict(id=row.id, action=row.action, old_values=row.old_values,
                new_values=row.new_values, reason=row.reason, created_at=row.created_at.isoformat(),
                performed_by=db.session.get(User,row.user_id).full_name,
                journal_id=row.journal_id, reversal_id=row.reversal_id,
                original_journal_id=row.original_journal_id, movement_ids=row.movement_ids,
                price_change_ids=row.price_change_ids),
            sorts={"id":PurchaseAudit.id,"date":PurchaseAudit.created_at})
    except ValueError as exc:
        return error_response(str(exc), 400)

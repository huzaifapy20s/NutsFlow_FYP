from flask import Blueprint, request
from flask_jwt_extended import get_jwt_identity, jwt_required

from app.models import Sale, SaleAudit, User, db
from app.auth.decorators import role_required, can_view_costs
from app.utils.pagination import query_response
from app.services.sale_service import SaleService
from app.utils.api_response import error_response, success_response
from app.services.listing_service import listing_response

sale_bp = Blueprint("sale_bp", __name__)


def public_bill(values):
    # Keep full cost snapshots inside the audit; cashier receipts need no COGS.
    if not can_view_costs():
        for line in values.get("sale_items", []):line.pop("unit_cost_snapshot", None)
    return values


@sale_bp.post("")
@jwt_required()
def create_sale():
    try:
        result = SaleService.create_sale(request.get_json() or {}, int(get_jwt_identity()))
        return success_response(public_bill(result), "Sale created successfully.", 201)
    except ValueError as exc:
        db.session.rollback()
        return error_response(str(exc), 400)
    except LookupError as exc:
        db.session.rollback()
        return error_response(str(exc), 404)
    except Exception:
        db.session.rollback()
        return error_response("Failed to create sale.", 500)


@sale_bp.get("")
@jwt_required()
def list_sales():
    if request.args.get("lookup") != "true": return listing_response("sales")
    sales = Sale.query.order_by(Sale.created_at.asc(), Sale.id.asc()).all()
    return success_response(
        [
            {
                "id": sale.id,
                "invoice_number": sale.invoice_number,
                "sale_date": sale.sale_date.isoformat(),
                "customer_name": sale.customer.full_name if sale.customer else "Walk-in Customer",
                "total_amount": str(sale.total_amount),
                "paid_amount": str(sale.paid_amount),
                "balance_due": str(sale.balance_due),
                "payment_status": sale.payment_status.value,
                "sale_status": sale.sale_status.value,
            }
            for sale in sales
        ],
        "Sales fetched successfully.",
    )


@sale_bp.get("/<int:sale_id>")
@jwt_required()
def get_sale(sale_id: int):
    sale = Sale.query.get(sale_id)
    if not sale:
        return error_response("Sale not found.", 404)

    return success_response(public_bill(SaleService.serialize_sale(sale)), "Sale fetched successfully.", 200)


@sale_bp.post("/<int:sale_id>/cancel")
@sale_bp.delete("/<int:sale_id>")
@role_required("admin")
def delete_sale(sale_id: int):
    try:
        result = SaleService.cancel_sale(sale_id, request.get_json() or {}, int(get_jwt_identity()))
        return success_response(result, "Bill cancelled; original records retained.")
    except ValueError as exc:
        db.session.rollback()
        return error_response(str(exc), 400)
    except LookupError as exc:
        db.session.rollback()
        return error_response(str(exc), 404)
    except Exception:
        db.session.rollback()
        return error_response("Failed to cancel bill.", 500)


@sale_bp.put("/<int:sale_id>")
@role_required("admin")
def update_sale(sale_id: int):
    try:
        result = SaleService.update_sale(sale_id, request.get_json() or {}, int(get_jwt_identity()))
        return success_response(result, "Sale updated successfully.")
    except ValueError as exc:
        db.session.rollback()
        return error_response(str(exc), 400)
    except LookupError as exc:
        db.session.rollback()
        return error_response(str(exc), 404)
    except Exception:
        db.session.rollback()
        return error_response("Failed to update sale.", 500)


@sale_bp.get("/<int:sale_id>/history")
@role_required("admin")
def sale_history(sale_id):
    try:
        return query_response(SaleAudit.query.filter_by(sale_id=sale_id), lambda r: dict(id=r.id,action=r.action,
            old_values=r.old_values,new_values=r.new_values,reason=r.reason,created_at=r.created_at.isoformat(),
            performed_by=db.session.get(User,r.user_id).full_name,journal_id=r.journal_id,reversal_id=r.reversal_id,
            original_journal_id=r.original_journal_id,movement_ids=r.movement_ids), sorts={"id":SaleAudit.id,"date":SaleAudit.created_at})
    except ValueError as exc:return error_response(str(exc),400)

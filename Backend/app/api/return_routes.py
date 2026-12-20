from flask import Blueprint, request
from flask_jwt_extended import get_jwt_identity
from app.auth.decorators import role_required
from app.models import ReturnDocument, db
from app.services.return_service import ReturnService
from app.utils.api_response import success_response, error_response
from app.utils.pagination import query_response

return_bp=Blueprint("return_bp",__name__)


@return_bp.route("/<kind>/<int:invoice_id>",methods=["GET","POST"])
@role_required("admin")
def invoice_returns(kind,invoice_id):
    try:
        if request.method=="POST":
            return success_response(ReturnService.create(kind,invoice_id,request.get_json(silent=True) or {},int(get_jwt_identity())),"Return recorded.",201)
        invoice=ReturnService.invoice(kind,invoice_id)
        return success_response(dict(invoice_reference=invoice.invoice_number,
            party_name=invoice.customer.full_name if kind=="sales" and invoice.customer else invoice.supplier.supplier_name if kind=="purchases" else "Walk-in",
            return_status=ReturnService.status(kind,invoice),balance_due=str(invoice.balance_due),items=ReturnService.eligibility(kind,invoice)))
    except (ValueError,LookupError) as error:
        db.session.rollback();return error_response(str(error),404 if isinstance(error,LookupError) else 400)


@return_bp.get("/<kind>/<int:invoice_id>/history")
@role_required("admin")
def return_history(kind,invoice_id):
    try:
        ReturnService.invoice(kind,invoice_id)
        return query_response(ReturnService.documents(kind,invoice_id),ReturnService.serialize,
            sorts={"id":ReturnDocument.id,"date":ReturnDocument.created_at})
    except (ValueError,LookupError) as error:return error_response(str(error),400)


@return_bp.post("/<int:document_id>/cancel")
@role_required("admin")
def cancel_return(document_id):
    try:
        return success_response(ReturnService.cancel(document_id,request.get_json(silent=True) or {},int(get_jwt_identity())),"Return cancelled; records retained.")
    except (ValueError,LookupError) as error:
        db.session.rollback();return error_response(str(error),400)

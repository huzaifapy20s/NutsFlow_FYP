from flask import Blueprint, request
from flask_jwt_extended import get_jwt_identity, jwt_required
from sqlalchemy.exc import IntegrityError
from app.auth.decorators import role_required
from app.models import db
from app.services.payment_service import PaymentService
from app.utils.api_response import error_response, success_response

payment_bp = Blueprint("payment_bp", __name__)


@payment_bp.get("/<kind>/invoices/<int:invoice_id>/history")
@jwt_required()
def invoice_history(kind, invoice_id):
    try:
        return success_response(PaymentService.invoice_history(kind, invoice_id))
    except ValueError as exc:
        return error_response(str(exc), 400)
    except LookupError as exc:
        return error_response(str(exc), 404)


def execute(action, *args, status=200):
    try:
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict): raise ValueError("Expected a JSON object.")
        return success_response(action(*args, payload, int(get_jwt_identity())), "Payment operation completed.", status)
    except PermissionError as exc:
        return error_response(str(exc), 403)
    except ValueError as exc:
        return error_response(str(exc), 400)
    except LookupError as exc:
        return error_response(str(exc), 404)
    except IntegrityError:
        db.session.rollback()
        return error_response("Concurrent or duplicate payment request. Retry with the same request key.", 409)
    except Exception:
        db.session.rollback()
        return error_response("Payment operation failed; no changes were saved.", 500)


@payment_bp.post("/<kind>")
@role_required("admin")
def create(kind):
    return execute(PaymentService.create, kind, status=201)


@payment_bp.get("/<kind>/<int:party_id>/context")
@jwt_required()
def context(kind, party_id):
    try:
        return success_response(PaymentService.context(kind, party_id))
    except ValueError as exc:
        return error_response(str(exc), 400)
    except LookupError as exc:
        return error_response(str(exc), 404)


@payment_bp.post("/<kind>/<int:payment_id>/allocate")
@role_required("admin")
def allocate(kind, payment_id):
    return execute(PaymentService.allocate, kind, payment_id)


@payment_bp.post("/<kind>/<int:payment_id>/cancel")
@role_required("admin")
def cancel(kind, payment_id):
    return execute(PaymentService.cancel, kind, payment_id)


@payment_bp.post("/<kind>/adopt-journal")
@role_required("admin")
def adopt(kind):
    return execute(PaymentService.adopt_journal, kind)

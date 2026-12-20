from flask import Blueprint, request
from flask_jwt_extended import get_jwt_identity, jwt_required

from app.models import Expense, ExpenseAudit, User, db
from app.auth.decorators import role_required
from app.utils.pagination import query_response
from app.services.expense_service import ExpenseService
from app.utils.api_response import error_response, success_response
from app.services.listing_service import listing_response

expense_bp = Blueprint("expense_bp", __name__)


@expense_bp.post("")
@jwt_required()
def create_expense():
    try:
        result = ExpenseService.create_expense(request.get_json() or {}, int(get_jwt_identity()))
        return success_response(result, "Expense recorded successfully.", 201)
    except ValueError as exc:
        return error_response(str(exc), 400)
    except LookupError as exc:
        return error_response(str(exc), 404)
    except Exception:
        return error_response("Failed to record expense.", 500)


@expense_bp.get("")
@jwt_required()
def list_expenses():
    if request.args.get("lookup") != "true": return listing_response("expenses")
    expenses = (
        Expense.query.order_by(Expense.created_at.asc(), Expense.id.asc()).all()
    )
    return success_response(
        [
            {
                "id": expense.id,
                "expense_date": expense.expense_date.isoformat(),
                "amount": str(expense.amount),
                "description": expense.description,
                "reference_number": expense.reference_number,
            }
            for expense in expenses
        ],
        "Expenses fetched successfully.",
    )


@expense_bp.get("/<int:expense_id>")
@jwt_required()
def expense_details(expense_id):
    expense = db.session.get(Expense, expense_id)
    return success_response(ExpenseService.serialize(expense)) if expense else error_response("Expense not found.", 404)


def expense_write(operation, expense_id):
    try:
        return success_response(operation(expense_id, request.get_json() or {}, int(get_jwt_identity())))
    except ValueError as exc:
        return error_response(str(exc), 400)
    except LookupError as exc:
        return error_response(str(exc), 404)
    except Exception:
        db.session.rollback()
        return error_response("Expense could not be changed. No changes were saved.", 500)


@expense_bp.put("/<int:expense_id>")
@role_required("admin")
def edit_expense(expense_id):
    return expense_write(ExpenseService.update_expense, expense_id)


@expense_bp.post("/<int:expense_id>/cancel")
@expense_bp.delete("/<int:expense_id>")
@role_required("admin")
def cancel_expense(expense_id):
    return expense_write(ExpenseService.cancel_expense, expense_id)


@expense_bp.get("/<int:expense_id>/history")
@role_required("admin")
def expense_history(expense_id):
    try:
        return query_response(ExpenseAudit.query.filter_by(expense_id=expense_id), lambda r: dict(id=r.id,
            action=r.action, old_values=r.old_values, new_values=r.new_values, reason=r.reason,
            created_at=r.created_at.isoformat(), user_id=r.user_id,
            performed_by=db.session.get(User, r.user_id).full_name, journal_id=r.journal_id,
            reversal_id=r.reversal_id, original_journal_id=r.original_journal_id), sorts={"id":ExpenseAudit.id,"date":ExpenseAudit.created_at})
    except ValueError as exc:
        return error_response(str(exc), 400)

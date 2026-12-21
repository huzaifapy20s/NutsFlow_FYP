from flask import Blueprint, request
from flask_jwt_extended import jwt_required

from app.services.financial_report_service import FinancialReportService
from app.services.listing_service import listing_response
from app.services.product_report_service import ProductReportService
from app.services.report_listing_service import report_listing
from app.services.report_service import ReportService
from app.utils.api_response import error_response, success_response
from app.utils.pagination import paginate_records
from app.utils.validators import parse_date_value

report_bp = Blueprint("report_bp", __name__)


def _parse_date_range():
    start = parse_date_value(request.args["date_from"], "date_from") if request.args.get("date_from") else None
    end = parse_date_value(request.args["date_to"], "date_to") if request.args.get("date_to") else None
    if start and end and start > end:
        raise ValueError("From date cannot be after To date.")
    return start, end


@report_bp.get("/stock")
@jwt_required()
def stock_report():
    if request.args.get("lookup") != "true": return listing_response("stock")
    try:
        return success_response(ReportService.get_stock_report(request.args), "Stock report fetched successfully.")
    except ValueError as exc:
        return error_response(str(exc), 400)


@report_bp.get("/best-selling")
@jwt_required()
def best_selling_report():
    if request.args.get("lookup") != "true": return report_listing("best")
    try:
        limit = int(request.args.get("limit", 10))
        if not 1 <= limit <= 1000: raise ValueError("limit must be between 1 and 1000.")
        return success_response(ReportService.get_best_selling_products(limit=limit, filters=request.args), "Best-selling products report fetched successfully.")
    except ValueError as exc:
        return error_response(str(exc), 400)


@report_bp.get("/sales")
@jwt_required()
def sales_report():
    if request.args.get("lookup") != "true": return report_listing("sales")
    try:
        period = request.args.get("period", "daily")
        return success_response(
            ReportService.get_sales_period_summary(period, request.args),
            "Sales report fetched successfully.",
            200,
        )
    except ValueError as exc:
        return error_response(str(exc), 400)


def financial_report_response(message):
    from app.utils.validators import parse_date_value
    try:
        start = parse_date_value(request.args["date_from"], "date_from") if request.args.get("date_from") else None
        end = parse_date_value(request.args["date_to"], "date_to") if request.args.get("date_to") else None
        if start and end and start > end:
            raise ValueError("From date cannot be after To date.")
        return success_response(ReportService.get_profit_loss_report(start, end), message)
    except ValueError as exc:
        return error_response(str(exc), 400)


@report_bp.get("/profit-loss")
@jwt_required()
def profit_loss_report():
    return financial_report_response("Profit/Loss report fetched successfully.")


@report_bp.get("/income-statement")
@jwt_required()
def income_statement_report():
    return financial_report_response("Income statement fetched successfully.")

@report_bp.get("/products")
@jwt_required()
def product_report():
    if request.args.get("lookup") != "true":
        return report_listing("products")
    try:
        return success_response(ProductReportService.report(request.args))
    except ValueError as exc:
        return error_response(str(exc), 400)


@report_bp.get("/balance-sheet")
@jwt_required()
def balance_sheet_report():
    try:
        as_of = parse_date_value(request.args["as_of"], "as_of") if request.args.get("as_of") else None
        return success_response(
            FinancialReportService.balance_sheet(as_of),
            "Balance sheet fetched successfully.",
        )
    except ValueError as exc:
        return error_response(str(exc), 400)


@report_bp.get("/trial-balance")
@jwt_required()
def trial_balance_report():
    try:
        start, end = _parse_date_range()
        include_zero = request.args.get("include_zero") == "true"
        return success_response(
            FinancialReportService.trial_balance(start, end, include_zero=include_zero),
            "Trial balance fetched successfully.",
        )
    except ValueError as exc:
        return error_response(str(exc), 400)


@report_bp.get("/cash-flow")
@jwt_required()
def cash_flow_report():
    try:
        start, end = _parse_date_range()
        return success_response(
            FinancialReportService.cash_flow(start, end),
            "Cash flow statement fetched successfully.",
        )
    except ValueError as exc:
        return error_response(str(exc), 400)


@report_bp.get("/general-ledger")
@jwt_required()
def general_ledger_report():
    try:
        rows, summary = FinancialReportService.general_ledger_report(request.args)
        page_rows, pagination, _ = paginate_records(rows)
        return success_response(
            page_rows,
            "General ledger report fetched successfully.",
            pagination=pagination,
            summary=summary,
        )
    except ValueError as exc:
        return error_response(str(exc), 400)


@report_bp.get("/parties")
@jwt_required()
def party_summary_and_ageing_report():
    try:
        kind = (request.args.get("kind") or "customer").strip().lower()
        as_of = parse_date_value(request.args["as_of"], "as_of") if request.args.get("as_of") else None
        search = request.args.get("search") or ""
        report = FinancialReportService.party_report(kind, as_of=as_of, search=search)
        if request.args.get("lookup") == "true":
            return success_response(report, "Party report fetched successfully.")
        page_rows, pagination, _ = paginate_records(report["rows"])
        return success_response(
            page_rows,
            "Party report fetched successfully.",
            pagination=pagination,
            summary={
                **report["summary"],
                "as_of": report["as_of"],
                "ageing_basis": report["ageing_basis"],
                "due_date_invoice_count": report["due_date_invoice_count"],
                "legacy_invoice_date_count": report["legacy_invoice_date_count"],
                "due_date_limitation": report["due_date_limitation"],
                "reconciliation": report["reconciliation"],
            },
        )
    except ValueError as exc:
        return error_response(str(exc), 400)


@report_bp.get("/parties/<kind>/<int:party_id>/statement")
@jwt_required()
def party_statement_report(kind: str, party_id: int):
    try:
        start, end = _parse_date_range()
        return success_response(
            FinancialReportService.party_statement(kind, party_id, start, end),
            "Party statement fetched successfully.",
        )
    except ValueError as exc:
        return error_response(str(exc), 400)
    except LookupError as exc:
        return error_response(str(exc), 404)

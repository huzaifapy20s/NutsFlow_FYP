from flask import Blueprint, request
from flask_jwt_extended import jwt_required

from app.services.report_service import ReportService
from app.services.product_report_service import ProductReportService
from app.services.listing_service import listing_response
from app.services.report_listing_service import report_listing
from app.utils.api_response import error_response, success_response

report_bp = Blueprint("report_bp", __name__)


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
    if request.args.get("lookup") != "true": return report_listing("products")
    try:
        return success_response(ProductReportService.report(request.args))
    except ValueError as exc:
        return error_response(str(exc), 400)

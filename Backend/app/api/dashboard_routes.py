from flask import Blueprint
from flask_jwt_extended import jwt_required

from app.services.report_service import ReportService
from app.utils.api_response import error_response, success_response
from app.utils.pagination import paginate_records
from app.services.product_report_service import ProductReportService

dashboard_bp = Blueprint("dashboard_bp", __name__)


@dashboard_bp.get("/summary")
@jwt_required()
def get_dashboard_summary():
    return success_response(
        ReportService.get_dashboard_summary(),
        "Dashboard summary fetched successfully.",
        200,
    )


@dashboard_bp.get("/low-stock")
@jwt_required()
def get_low_stock_items():
    try:
        rows, pagination, _ = paginate_records(ReportService.get_low_stock_items())
        return success_response(rows, "Low stock items fetched successfully.", pagination=pagination)
    except ValueError as exc:
        return error_response(str(exc), 400)


@dashboard_bp.get("/trend")
@jwt_required()
def get_commerce_trend():
    periods = {}
    for row in ReportService.get_sales_period_summary("daily"):
        periods[row["period"]]={"period":row["period"],"sales":row["total_sales"],"purchases":"0"}
    for row in ProductReportService.period_purchases():
        key = row["period"]
        periods.setdefault(key, {"period":key,"sales":"0","purchases":"0"})["purchases"] = row["total_purchases"]
    return success_response([periods[key] for key in sorted(periods)[-12:]])

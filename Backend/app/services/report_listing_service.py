from collections import defaultdict
from decimal import Decimal

from flask import request

from app.services.product_report_service import ProductReportService
from app.services.report_service import ReportService
from app.services.uom_service import money
from app.utils.api_response import error_response, success_response
from app.utils.pagination import paginate_records


def quantities(rows, field):
    grouped = defaultdict(lambda: Decimal("0"))
    for row in rows: grouped[row.get("unit") or "g"] += Decimal(str(row.get(field, 0)))
    return {unit: str(value) for unit, value in grouped.items()}


def report_listing(kind):
    try:
        if kind == "sales":
            rows = ReportService.get_sales_period_summary(request.args.get("period", "daily"), request.args)
        else:
            rows = ProductReportService.report({**request.args, "group_by": request.args.get("group_by", "variant")})
            if kind == "best":
                rows = [{**row, "item_name": row["name"], "total_quantity_sold": row["sales_quantity"], "total_sales_amount": row["sales_amount"]} for row in rows if Decimal(row["sales_quantity"]) > 0]
                rows.sort(key=lambda row: (-Decimal(row["total_sales_amount"]), row["name"].casefold(), row["id"] or 0, row["unit"]))
        def summary(selected):
            result = {"records": len(selected)}
            if kind == "sales":
                amount = sum((Decimal(row["total_sales"]) for row in selected), Decimal("0"))
                result.update(total_sales=str(money(amount)), average_sales=str(money(amount / len(selected))) if selected else "0",
                    best_period=max(selected, key=lambda row: Decimal(row["total_sales"]), default={"period": "—", "total_sales": "0"}))
            else:
                fields = ("inventory_value", "purchase_amount", "sales_amount", "cogs", "gross_profit")
                result.update({field: str(money(sum((Decimal(row[field]) for row in selected), Decimal("0")))) for field in fields})
                result.update(stock_by_unit=quantities(selected, "stock_quantity"), quantity_by_unit=quantities(selected, "sales_quantity"))
                if kind == "best":
                    result.update(total_revenue=result["sales_amount"], average_revenue=str(money(Decimal(result["sales_amount"]) / len(selected))) if selected else "0",
                        top_product=selected[0] if selected else None)
            return result
        sorts = {"name": lambda row: row.get("name", "").casefold(), "sales": lambda row: Decimal(row.get("sales_amount", row.get("total_sales", 0))), "period": lambda row: row.get("period", "")}
        data, pagination, totals = paginate_records(rows, summary=summary, sorts=sorts)
        return success_response(data, "Report fetched successfully.", pagination=pagination, summary=totals)
    except ValueError as exc:
        return error_response(str(exc), 400)

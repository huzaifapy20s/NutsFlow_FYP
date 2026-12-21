from datetime import date
from decimal import Decimal
from app.services.uom_service import money

from sqlalchemy import extract, func, cast
from app.models.base import MONEY_PRECISION

from app.models import (
    ChartAccountType,
    ChartOfAccount,
    Customer,
    Expense,
    Item,
    JournalEntry,
    JournalEntryLine,
    ParentProduct,
    Purchase,
    ReferenceType,
    Sale,
    SaleItem,
    Supplier,
    db,
)
from app.services.catalog_service import metadata
from app.services.product_report_service import ProductReportService, matches


class ReportService:
    @staticmethod
    def get_dashboard_summary() -> dict:
        from app.services.accounting_service import AccountingService
        today = date.today()

        daily = ProductReportService.period_sales("daily", {})
        today_sales = sum((Decimal(r["total_sales"]) for r in daily if r["period"]==today.isoformat()),Decimal("0"))
        month_sales = sum((Decimal(r["total_sales"]) for r in daily if r["period"].startswith(today.strftime("%Y-%m"))),Decimal("0"))
        year_sales = sum((Decimal(r["total_sales"]) for r in daily if r["period"].startswith(str(today.year))),Decimal("0"))

        total_receivables = db.session.query(func.coalesce(func.sum(Customer.current_balance), 0)).filter(
            Customer.is_active.is_(True)
        ).scalar()

        total_payables = db.session.query(func.coalesce(func.sum(Supplier.current_balance), 0)).filter(
            Supplier.is_active.is_(True)
        ).scalar()

        low_stock_count = len(ReportService.get_low_stock_items())
        from app.auth.decorators import can_view_costs
        profit = {}
        if can_view_costs():
            profit = {
                "today_profit": ReportService.get_profit_loss_report(today, today)["net_profit"],
                "month_profit": ReportService.get_profit_loss_report(today.replace(day=1), today)["net_profit"],
            }


        return {
            **profit,
            **AccountingService.cash_bank_totals(),
            "today_sales": str(today_sales),
            "month_sales": str(month_sales),
            "year_sales": str(year_sales),
            "total_receivables": str(total_receivables),
            "total_payables": str(total_payables),
            "low_stock_count": low_stock_count,
            "parent_product_count": ParentProduct.query.count(),
            "variant_count": Item.query.count(),
        }

    @staticmethod
    def get_low_stock_items() -> list[dict]:
        items = Item.query.filter(
            Item.is_active.is_(True),
            Item.stock_quantity <= Item.low_stock_threshold,
        ).order_by(Item.stock_quantity.asc()).all()

        return [
            {
                **metadata(item),
                "id": item.id,
                "item_name": item.item_name,
                "sku": item.sku,
                "stock_quantity": str(item.stock_quantity),
                "low_stock_threshold": str(item.low_stock_threshold),
                "unit": item.unit,
            }
            for item in items
            if item.is_sellable
        ]

    @staticmethod
    def get_stock_report(filters=None) -> list[dict]:
        items = [item for item in Item.query.order_by(Item.item_name.asc()).all() if matches(item, filters or {})]
        return [
            {
                **metadata(item),
                "id": item.id,
                "item_name": item.item_name,
                "sku": item.sku,
                "category": item.category,
                "unit": item.unit,
                "stock_quantity": str(item.stock_quantity),
                "average_cost": str(item.average_cost),
                "sale_price": str(item.sale_price),
                "sale_pricing_unit": item.sale_pricing_unit,
                "inventory_value": str(money(item.stock_quantity * item.average_cost)),
                "low_stock_threshold": str(item.low_stock_threshold),
                "is_low_stock": item.is_low_stock,
            }
            for item in items
        ]

    @staticmethod
    def get_best_selling_products(limit: int = 10, filters=None) -> list[dict]:
        from app.models import ReturnDocument
        if ReturnDocument.query.first() or filters and any(filters.get(key) for key in ("group_by", "category_id", "parent_product_id", "variety_id", "grade_id", "item_id", "date_from", "date_to")):
            rows = [row for row in ProductReportService.report(filters) if Decimal(row["sales_quantity"]) > 0]
            rows.sort(key=lambda row: Decimal(row["sales_amount"]), reverse=True)
            return [{**row, "item_name": row["name"], "item_id": row["id"], "total_quantity_sold": row["sales_quantity"], "total_sales_amount": row["sales_amount"]} for row in rows[:limit]]
        rows = (
            db.session.query(
                SaleItem.item_id,
                Item.item_name,
                SaleItem.base_unit.label("unit"),
                func.sum(SaleItem.quantity).label("total_quantity_sold"),
                func.sum(SaleItem.line_total).label("total_sales_amount"),
            )
            .join(Item, Item.id == SaleItem.item_id)
            .join(Sale, Sale.id == SaleItem.sale_id)
            .filter(Sale.sale_status == "completed")
            .group_by(SaleItem.item_id, Item.item_name, SaleItem.base_unit)
            .order_by(func.sum(SaleItem.line_total).desc())
            .limit(limit)
            .all()
        )

        return [
            {
                "item_id": row.item_id,
                "item_name": row.item_name,
                "unit": row.unit,
                "total_quantity_sold": str(row.total_quantity_sold),
                "total_sales_amount": str(row.total_sales_amount),
            }
            for row in rows
        ]

    @staticmethod
    def get_sales_period_summary(period: str, filters=None) -> list[dict]:
        return ProductReportService.period_sales(period, filters or {})

    @staticmethod
    def get_profit_loss_report(date_from=None, date_to=None) -> dict:
        from app.services.financial_report_service import FinancialReportService

        return FinancialReportService.profit_and_loss(date_from, date_to)

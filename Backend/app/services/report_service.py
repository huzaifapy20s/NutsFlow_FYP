from datetime import date
from decimal import Decimal
from app.services.uom_service import money

from sqlalchemy import extract, func, cast
from app.models.base import MONEY_PRECISION

from app.models import JournalEntry, JournalEntryLine, ChartOfAccount, ReferenceType, Expense, Item, ParentProduct, Purchase, Sale, SaleItem, db
from app.services.catalog_service import metadata
from app.services.product_report_service import ProductReportService, matches


class ReportService:
    @staticmethod
    def get_dashboard_summary() -> dict:
        today = date.today()

        today_sales = db.session.query(func.coalesce(func.sum(Sale.total_amount), 0)).filter(
            func.date(Sale.sale_date) == today,
            Sale.sale_status == "completed",
        ).scalar()

        month_sales = db.session.query(func.coalesce(func.sum(Sale.total_amount), 0)).filter(
            extract("year", Sale.sale_date) == today.year,
            extract("month", Sale.sale_date) == today.month,
            Sale.sale_status == "completed",
        ).scalar()

        year_sales = db.session.query(func.coalesce(func.sum(Sale.total_amount), 0)).filter(
            extract("year", Sale.sale_date) == today.year,
            Sale.sale_status == "completed",
        ).scalar()

        total_receivables = db.session.query(func.coalesce(func.sum(Sale.balance_due), 0)).filter(
            Sale.sale_status == "completed"
        ).scalar()

        total_payables = db.session.query(func.coalesce(func.sum(Purchase.balance_due), 0)).filter(
            Purchase.purchase_status == "completed"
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
        if filters and any(filters.get(key) for key in ("group_by", "category_id", "parent_product_id", "variety_id", "grade_id", "item_id", "date_from", "date_to")):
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
        if filters and any(filters.get(name) for name in ("category_id", "parent_product_id", "variety_id", "grade_id", "item_id", "date_from", "date_to")):
            return ProductReportService.period_sales(period, filters)
        if period == "daily":
            rows = (
                db.session.query(
                    func.date(Sale.sale_date).label("period"),
                    func.sum(Sale.total_amount).label("total_sales"),
                )
                .filter(Sale.sale_status == "completed")
                .group_by(func.date(Sale.sale_date))
                .order_by(func.date(Sale.sale_date).desc())
                .all()
            )
        elif period == "monthly":
            rows = (
                db.session.query(
                    extract("year", Sale.sale_date).label("year"),
                    extract("month", Sale.sale_date).label("month"),
                    func.sum(Sale.total_amount).label("total_sales"),
                )
                .filter(Sale.sale_status == "completed")
                .group_by(extract("year", Sale.sale_date), extract("month", Sale.sale_date))
                .order_by(extract("year", Sale.sale_date).desc(), extract("month", Sale.sale_date).desc())
                .all()
            )
            return [
                {
                    "period": f"{int(row.year):04d}-{int(row.month):02d}",
                    "total_sales": str(row.total_sales),
                }
                for row in rows
            ]
        elif period == "yearly":
            rows = (
                db.session.query(
                    extract("year", Sale.sale_date).label("year"),
                    func.sum(Sale.total_amount).label("total_sales"),
                )
                .filter(Sale.sale_status == "completed")
                .group_by(extract("year", Sale.sale_date))
                .order_by(extract("year", Sale.sale_date).desc())
                .all()
            )
            return [
                {
                    "period": f"{int(row.year):04d}",
                    "total_sales": str(row.total_sales),
                }
                for row in rows
            ]
        else:
            raise ValueError("period must be one of: daily, monthly, yearly.")

        return [
            {
                "period": str(row.period),
                "total_sales": str(row.total_sales),
            }
            for row in rows
        ]

    @staticmethod
    def get_profit_loss_report(date_from=None, date_to=None) -> dict:
        sales = db.session.query(func.coalesce(func.sum(Sale.total_amount), 0)).filter(Sale.sale_status == "completed")
        cogs = db.session.query(
            cast(func.coalesce(func.sum(func.round(SaleItem.quantity * SaleItem.unit_cost_snapshot, 2)), 0), MONEY_PRECISION)
        ).join(Sale, Sale.id == SaleItem.sale_id).filter(Sale.sale_status == "completed")
        # Journal dates preserve expense corrections across accounting periods.
        expenses = db.session.query(func.coalesce(func.sum(JournalEntryLine.debit_amount - JournalEntryLine.credit_amount), 0)).join(JournalEntry, JournalEntry.id == JournalEntryLine.journal_entry_id).join(ChartOfAccount, ChartOfAccount.id == JournalEntryLine.account_id).filter(JournalEntry.reference_type == ReferenceType.EXPENSE, ChartOfAccount.account_type == "expense")
        legacy_expenses = db.session.query(func.coalesce(func.sum(Expense.amount), 0)).filter(~Expense.journal_entries.any(), Expense.status == "posted")
        for boundary, lower in ((date_from, True), (date_to, False)):
            if boundary is not None:
                sale_day = func.date(Sale.sale_date)
                sales = sales.filter(sale_day >= boundary if lower else sale_day <= boundary)
                cogs = cogs.filter(sale_day >= boundary if lower else sale_day <= boundary)
                expenses = expenses.filter(JournalEntry.entry_date >= boundary if lower else JournalEntry.entry_date <= boundary)
                legacy_expenses = legacy_expenses.filter(Expense.expense_date >= boundary if lower else Expense.expense_date <= boundary)
        total_revenue = sales.scalar()
        total_cogs = cogs.scalar()
        total_expenses = expenses.scalar() + legacy_expenses.scalar()

        gross_profit = total_revenue - total_cogs
        net_profit = gross_profit - total_expenses

        return {
            "total_revenue": str(total_revenue),
            "total_cogs": str(total_cogs),
            "gross_profit": str(gross_profit),
            "total_expenses": str(total_expenses),
            "net_profit": str(net_profit),
        }

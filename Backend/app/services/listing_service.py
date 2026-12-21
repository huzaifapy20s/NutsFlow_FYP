"""Read-only, database-backed listing filters, totals and bounded responses.

Transaction services and financial posting are intentionally not involved here.
"""
from datetime import date
from decimal import Decimal

from flask import request
from sqlalchemy import String, and_, case, cast, func, or_
from sqlalchemy.orm import joinedload, selectinload

from app.models import (db, Item, Category, ParentProduct, ProductVariety, QualityGrade, SkuIdentifier,
                        Customer, Supplier, Sale, Purchase, Expense, ChartOfAccount, FinancialAccount,
                        FinancialAccountType, StockMovement, CustomerPayment, SupplierPayment, PaymentAllocation)
from app.auth.decorators import can_view_costs
from app.services.catalog_service import CatalogService, MODELS
from app.services.uom_service import money
from app.utils.api_response import error_response, success_response
from app.utils.pagination import query_response, search_query
from app.utils.validators import overdue_info, parse_date_value, parse_int


def scalar(query, expression):
    return query.order_by(None).with_entities(expression).scalar()


def total(query, column):
    return str(money(scalar(query, func.coalesce(func.sum(column), 0))))


def catalog_state():
    return and_(Item.is_active.is_(True),
        or_(Item.parent_product_id.is_(None), and_(ParentProduct.is_active.is_(True), Category.is_active.is_(True))),
        or_(Item.variety_id.is_(None), ProductVariety.is_active.is_(True)),
        or_(Item.grade_id.is_(None), QualityGrade.is_active.is_(True)))


def item_query():
    query = Item.query.outerjoin(ParentProduct, Item.parent_product_id == ParentProduct.id).outerjoin(Category, ParentProduct.category_id == Category.id).outerjoin(ProductVariety, Item.variety_id == ProductVariety.id).outerjoin(QualityGrade, Item.grade_id == QualityGrade.id)
    status = request.args.get("status", "all" if request.args.get("include_inactive") == "true" else "active")
    if status == "active": query = query.filter(catalog_state())
    elif status == "inactive": query = query.filter(~catalog_state())
    elif status != "all": raise ValueError("status must be active, inactive or all.")
    for field, column in (("category_id", ParentProduct.category_id), ("parent_product_id", Item.parent_product_id), ("variety_id", Item.variety_id), ("grade_id", Item.grade_id), ("item_id", Item.id)):
        if request.args.get(field): query = query.filter(column == parse_int(request.args[field], field))
    stock = request.args.get("stock_status")
    if stock == "low": query = query.filter(Item.stock_quantity <= Item.low_stock_threshold)
    elif stock == "out": query = query.filter(Item.stock_quantity <= 0)
    elif stock == "available": query = query.filter(Item.stock_quantity > 0)
    elif stock: raise ValueError("stock_status must be low, out or available.")
    term = request.args.get("search", request.args.get("q", "")).strip().lower()
    if term:
        fields = (Item.item_name, Item.sku, Item.category, ParentProduct.name, ProductVariety.name, QualityGrade.name, Item.origin, Item.size, Item.processing, Item.form)
        query = query.filter(or_(*[func.lower(cast(column, String)).contains(term, autoescape=True) for column in fields],
                                Item.sku_identifiers.any(func.lower(SkuIdentifier.sku).contains(term, autoescape=True))))
    return query


def item_summary(query):
    unit_prices = case((Item.sale_pricing_unit == "kg", Decimal("1000")), (Item.sale_pricing_unit == "mg", Decimal("0.001")), else_=Decimal("1"))
    retail = Item.stock_quantity * Item.sale_price / unit_prices
    low = query.filter(Item.stock_quantity <= Item.low_stock_threshold).count()
    count = query.count()
    grouped = query.order_by(None).with_entities(Item.unit, func.sum(Item.stock_quantity)).group_by(Item.unit).all()
    parent_stock = {}
    for parent, unit, quantity in query.order_by(None).with_entities(Item.parent_product_id, Item.unit, func.sum(Item.stock_quantity)).group_by(Item.parent_product_id, Item.unit).all():
        parent_stock.setdefault(str(parent), {})[unit] = str(quantity)
    highest = query.order_by(None).order_by(retail.desc(), Item.id).first()
    return {"records": count, "stock_by_unit": {unit: str(quantity) for unit, quantity in grouped}, "parent_stock": parent_stock,
        "inventory_value": total(query, Item.stock_quantity * Item.average_cost), "retail_value": total(query, retail),
        "low_stock_count": low, "healthy_count": count - low, "low_stock_rate": str(Decimal(low) * 100 / count if count else 0),
        "category_count": scalar(query, func.count(func.distinct(Item.category))),
        "top_value_item": {"name": highest.item_name, "value": str(money(highest.stock_quantity * highest.sale_price / (Decimal("1000") if highest.sale_pricing_unit == "kg" else Decimal("0.001") if highest.sale_pricing_unit == "mg" else 1)))} if highest else {"name": "—", "value": "0"}}


def dated(query, column):
    for key in ("date_from", "date_to"):
        if request.args.get(key):
            value = parse_date_value(request.args[key], key)
            query = query.filter(func.date(column) >= value if key == "date_from" else func.date(column) <= value)
    return query


def invoice_listing(model):
    sale = model is Sale
    party_model, relation, label = (Customer, model.customer, "full_name") if sale else (Supplier, model.supplier, "supplier_name")
    date_column = model.sale_date if sale else model.purchase_date
    query = model.query.outerjoin(relation)
    query = search_query(query, [model.id, model.invoice_number, getattr(party_model, label), date_column, model.total_amount, model.paid_amount, model.balance_due, model.payment_status])
    query = dated(query, date_column)
    status = request.args.get("payment_status")
    if status == "due": query = query.filter(model.balance_due > 0)
    elif status == "paid": query = query.filter(model.balance_due <= 0)
    elif status:
        if status not in ("partial", "unpaid"): raise ValueError("Invalid payment status.")
        query = query.filter(model.payment_status == status)
    party_id = request.args.get("customer_id" if sale else "supplier_id")
    if party_id: query = query.filter((model.customer_id if sale else model.supplier_id) == parse_int(party_id, "party_id"))
    transaction_status = request.args.get("transaction_status")
    if transaction_status:
        valid = ("completed", "voided") if sale else ("completed", "cancelled")
        if transaction_status not in valid: raise ValueError("Invalid transaction status.")
        query = query.filter((Sale.sale_status if sale else Purchase.purchase_status) == transaction_status)
    summary_query = query.filter(Sale.sale_status == "completed") if sale else query.filter(Purchase.purchase_status == "completed")
    summary = {"records": query.count(), "total_amount": total(summary_query, model.total_amount), "paid_amount": total(summary_query, model.paid_amount), "balance_due": total(summary_query, model.balance_due), "with_due": summary_query.filter(model.balance_due > 0).count(), "paid_records": summary_query.filter(model.balance_due <= 0).count()}
    from app.models import ReturnDocument
    returned = db.session.query(func.coalesce(func.sum(ReturnDocument.amount),0),func.coalesce(func.sum(ReturnDocument.refund),0)).filter(
        ReturnDocument.kind == ("sales" if sale else "purchases"), ReturnDocument.status == "completed",
        (ReturnDocument.sale_id if sale else ReturnDocument.purchase_id).in_(summary_query.with_entities(model.id))).one()
    summary["total_amount"] = str(money(Decimal(summary["total_amount"])-returned[0]))
    summary["paid_amount"] = str(money(Decimal(summary["paid_amount"])-returned[1]))
    def serialize(row):
        from app.services.return_service import ReturnService
        from app.services.payment_service import PaymentService
        party = row.customer if sale else row.supplier
        return {**PaymentService.invoice_summary("customer" if sale else "supplier", row.id), "return_status":ReturnService.status("sales" if sale else "purchases",row),"id": row.id, "invoice_number": row.invoice_number, "sale_date" if sale else "purchase_date": getattr(row, "sale_date" if sale else "purchase_date").isoformat(),
            **overdue_info(row.due_date, row.balance_due, is_completed=(row.sale_status.value == "completed" if sale else row.purchase_status.value == "completed")),
            "customer_name" if sale else "supplier_name": getattr(party, label) if party else "Walk-in Customer",
            **{key: str(getattr(row, key)) for key in ("total_amount", "paid_amount", "balance_due")}, "payment_status": row.payment_status.value,
            **({"sale_status": row.sale_status.value} if sale else {"purchase_status": row.purchase_status.value})}
    return query_response(query.options(joinedload(relation)), serialize, summary=summary,
        sorts={"id": model.id, "invoice_number": model.invoice_number, "date": date_column, "total_amount": model.total_amount, "balance_due": model.balance_due, "name": getattr(party_model, label)})


def _listing(resource):
    from app.services.accounting_service import AccountingService
    if resource in ("items", "stock"):
        from app.api.item_routes import serialize_item
        query = item_query()
        summary = item_summary(query)
        if not can_view_costs():
            summary.pop("inventory_value", None)
        query = query.options(joinedload(Item.parent_product).joinedload(ParentProduct.category), joinedload(Item.variety), joinedload(Item.grade), selectinload(Item.sku_identifiers))
        return query_response(query, serialize_item, summary=summary,
            sorts={"id": Item.id, "name": Item.item_name, "sku": Item.sku, "stock": Item.stock_quantity, "price": Item.sale_price, "parent": ParentProduct.name, "category": Item.category})
    if resource in ("customers", "suppliers"):
        model = Customer if resource == "customers" else Supplier
        name = model.full_name if model is Customer else model.supplier_name
        fields = [model.id, name, model.phone, model.email, model.address, model.opening_balance, model.current_balance]
        if model is Supplier: fields.append(model.contact_person)
        query = search_query(model.query.filter_by(is_active=True), fields)
        if request.args.get("balance_status") == "due": query = query.filter(model.current_balance > 0)
        elif request.args.get("balance_status") == "clear": query = query.filter(model.current_balance <= 0)
        advances = _party_advance_map("customer" if model is Customer else "supplier")
        summary = {"records": query.count(), "balance": total(query, model.current_balance), "with_balance": query.filter(model.current_balance > 0).count(), "with_email": query.filter(model.email.isnot(None), model.email != "").count(),
                   "advance_balance": str(money(sum((advances.get(row_id, Decimal("0.00")) for (row_id,) in query.order_by(None).with_entities(model.id).all()), Decimal("0.00"))))}
        def serialize(row):
            keys = ("id", "phone", "email", "address", "is_active", "full_name") if model is Customer else ("id", "phone", "email", "address", "is_active", "supplier_name", "contact_person")
            return {**{key: getattr(row, key) for key in keys}, "opening_balance": str(row.opening_balance), "current_balance": str(row.current_balance), "advance_balance": str(money(advances.get(row.id, Decimal("0.00"))))}
        return query_response(query, serialize, summary=summary, sorts={"id": model.id, "name": name, "balance": model.current_balance})
    if resource in ("sales", "purchases"): return invoice_listing(Sale if resource == "sales" else Purchase)
    if resource == "expenses":
        query = dated(search_query(Expense.query, [Expense.id, Expense.description, Expense.reference_number, Expense.expense_date, Expense.amount]), Expense.expense_date)
        status = request.args.get("status", "all")
        if status not in ("all", "posted", "cancelled"):
            raise ValueError("Invalid expense status.")
        if status != "all": query = query.filter(Expense.status == status)
        active = query.filter(Expense.status == "posted")
        today = date.today()
        month = active.filter(func.extract("year", Expense.expense_date) == today.year, func.extract("month", Expense.expense_date) == today.month)
        summary = {"records":query.count(), "total_amount":total(active, Expense.amount), "current_month":total(month, Expense.amount), "largest_expense":str(scalar(active, func.coalesce(func.max(Expense.amount),0))), "expense_account_count":ChartOfAccount.query.filter(ChartOfAccount.account_type == "expense").count()}
        from app.services.expense_service import ExpenseService
        return query_response(query, ExpenseService.serialize, summary=summary, sorts={"id":Expense.id,"date":Expense.expense_date,"amount":Expense.amount,"description":Expense.description})
    if resource in MODELS:
        model = MODELS[resource]
        query = search_query(model.query, [model.name] + ([model.code] if hasattr(model, "code") else []))
        for field in ("category_id", "parent_product_id"):
            if request.args.get(field) and hasattr(model, field): query = query.filter(getattr(model, field) == parse_int(request.args[field], field))
        if request.args.get("status") in ("active", "inactive"): query = query.filter(model.is_active.is_(request.args["status"] == "active"))
        def serialize(row):
            values = CatalogService.serialize(row)
            if resource == "products": values["category_name"] = row.category.name
            if resource == "varieties": values["parent_product_name"] = row.parent_product.name
            return values
        sorts = {"id": model.id, "name": model.name}
        if hasattr(model, "code"): sorts["code"] = model.code
        return query_response(query, serialize, summary={"records": query.count()}, sorts=sorts)
    if resource in ("chart", "financial"):
        model = ChartOfAccount if resource == "chart" else FinancialAccount
        fields = [model.id, model.account_name, model.account_type]
        fields += [model.account_code] if resource == "chart" else [model.account_number, model.bank_name, model.current_balance]
        query = search_query(model.query, fields)
        if request.args.get("account_type"): query = query.filter(func.lower(cast(model.account_type, String)) == request.args["account_type"].lower())
        def serialize(row):
            keys = ("id", "account_code", "account_name", "parent_account_id", "is_active") if resource == "chart" else ("id", "account_name", "chart_account_id", "account_number", "bank_name", "opening_journal_id", "allow_overdraft", "is_active")
            return {**{key: getattr(row, key) for key in keys}, "account_type": row.account_type.value,
                    **({"opening_balance": str(row.opening_balance), **AccountingService.financial_account_status(row)} if resource == "financial" else {})}
        return query_response(query, serialize, summary={"records": query.count(), **({"current_balance": str(sum((AccountingService.chart_account_net_balance(row.chart_account_id) for row in query.all()), Decimal("0")))} if resource == "financial" else {})}, sorts={"id": model.id, "name": model.account_name, "type": model.account_type})
    raise ValueError("Unknown listing resource.")


def listing_response(resource):
    try:
        return _listing(resource)
    except ValueError as exc:
        return error_response(str(exc), 400)


def _party_advance_map(kind):
    payment_model = CustomerPayment if kind == "customer" else SupplierPayment
    party_col = payment_model.customer_id if kind == "customer" else payment_model.supplier_id
    invoice_col = "sale_id" if kind == "customer" else "purchase_id"
    alloc_fk = PaymentAllocation.customer_payment_id if kind == "customer" else PaymentAllocation.supplier_payment_id

    alloc_totals = dict(
        db.session.query(alloc_fk, func.coalesce(func.sum(PaymentAllocation.amount), 0))
        .filter(alloc_fk.isnot(None))
        .group_by(alloc_fk)
        .all()
    )
    advances = {}
    for payment in payment_model.query.filter(payment_model.cancelled_at.is_(None)).all():
        used = money(alloc_totals.get(payment.id, Decimal("0.00")))
        if payment.source_journal_id is None and getattr(payment, invoice_col):
            used = money(payment.amount)
        unallocated = money(money(payment.amount) - used)
        if unallocated > Decimal("0.00"):
            pid = getattr(payment, party_col.key)
            advances[pid] = money(advances.get(pid, Decimal("0.00")) + unallocated)
    return advances


def account_summary():
    from app.services.accounting_service import AccountingService
    cash_bank = AccountingService.cash_bank_totals()
    active_cash = FinancialAccount.query.filter(
        FinancialAccount.is_active.is_(True),
        FinancialAccount.account_type == FinancialAccountType.CASH,
    )
    active_bank = FinancialAccount.query.filter(
        FinancialAccount.is_active.is_(True),
        FinancialAccount.account_type == FinancialAccountType.BANK,
    )
    active_customers = Customer.query.filter_by(is_active=True)
    active_suppliers = Supplier.query.filter_by(is_active=True)
    active_customer_ids = {row_id for (row_id,) in active_customers.with_entities(Customer.id).all()}
    active_supplier_ids = {row_id for (row_id,) in active_suppliers.with_entities(Supplier.id).all()}
    customer_advances = sum(
        (amount for pid, amount in _party_advance_map("customer").items() if pid in active_customer_ids),
        Decimal("0.00"),
    )
    supplier_advances = sum(
        (amount for pid, amount in _party_advance_map("supplier").items() if pid in active_supplier_ids),
        Decimal("0.00"),
    )
    return {
        "chart_count": ChartOfAccount.query.count(),
        "financial_count": FinancialAccount.query.count(),
        "cash_count": active_cash.count(),
        "bank_count": active_bank.count(),
        "customer_count": active_customers.count(),
        "supplier_count": active_suppliers.count(),
        "cash_balance": cash_bank["cash_balance"],
        "bank_balance": cash_bank["bank_balance"],
        "financial_balance": cash_bank["financial_balance"],
        "receivables": total(active_customers, Customer.current_balance),
        "payables": total(active_suppliers, Supplier.current_balance),
        "customer_advances": str(money(customer_advances)),
        "supplier_advances": str(money(supplier_advances)),
    }

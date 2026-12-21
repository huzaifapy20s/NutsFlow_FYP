from decimal import Decimal as D
from types import SimpleNamespace
import unittest

from app import create_app
from app.models import (db, Item, User, UserRole, Customer, Supplier, FinancialAccount,
                        FinancialAccountType, ChartOfAccount, ChartAccountType, JournalEntry,
                        Sale, Purchase, StockMovement)
from app.config import Config
from app.services.uom_service import calculate_line, configuration, to_base, money
from app.services.sale_service import SaleService
from app.services.purchase_service import PurchaseService
from app.services.report_service import ReportService


class TestConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite://"
    JWT_SECRET_KEY = "test-key-which-is-at-least-thirty-two-characters"


def almond(**overrides):
    return SimpleNamespace(unit="g", item_name="Almonds", sale_price=D("2500"),
        purchase_price=D("1800"), default_purchase_unit="kg", default_selling_unit="kg",
        allowed_purchase_units=["kg", "g", "mg"], allowed_selling_units=["kg", "g", "mg"],
        sale_pricing_unit="kg", purchase_pricing_unit="kg", weight_precision=D(overrides.get("precision", "0.001")))


def bill_change_context(sale_id):
    return dict(expected_revision=SaleService.serialize_sale(db.session.get(Sale,sale_id))["revision"],reason="Correcting an incorrectly recorded bill",stock_recovery_confirmed=True,payment_correction_confirmed=True)


def purchase_change_context(purchase_id):
    return dict(expected_revision=PurchaseService.serialize_purchase(db.session.get(Purchase,purchase_id))["revision"],
                reason="Correcting an incorrectly recorded purchase", payment_correction_confirmed=True)


def move_bill_date(sale_id, stamp):
    from app.models import SaleAudit
    db.session.get(Sale,sale_id).sale_date=stamp
    for entry in JournalEntry.query.filter_by(sale_id=sale_id):entry.entry_date=stamp.date()
    for audit in SaleAudit.query.filter_by(sale_id=sale_id):audit.new_values={**audit.new_values,"sale_date":stamp.isoformat()}

class UomArithmeticTests(unittest.TestCase):
    def test_acceptance_weight_prices(self):
        for q, unit, expected in [("1", "kg", "2500"), ("250", "g", "625"), ("500", "mg", "1.25")]:
            with self.subTest(unit=unit):
                self.assertEqual(calculate_line(almond(), {"quantity": q, "selected_unit": unit})["line_total"], D(expected))

    def test_amount_targets_and_actual(self):
        for amount, expected in [("300", "120"), ("100", "40")]:
            self.assertEqual(calculate_line(almond(), {"selling_mode": "amount", "requested_amount": amount})["quantity"], D(expected))
        line = calculate_line(almond(), {"selling_mode": "amount", "requested_amount": "300", "selected_unit": "g", "actual_measured_quantity": "121"})
        self.assertEqual(line["line_total"], D("302.50"))
        self.assertEqual(line["requested_amount"], D("300"))

    def test_increment_rounding_is_explicit(self):
        line = calculate_line(almond(precision="1"), {"selling_mode": "amount", "requested_amount": "101"})
        self.assertEqual(line["target_base_quantity"], D("40.4"))
        self.assertEqual(line["quantity"], D("40"))
        self.assertEqual(line["line_total"], D("100"))
        self.assertEqual(money(D("1.005")), D("1.01"))

    def test_invalid_inputs(self):
        rows = [{"quantity": q} for q in ("0", "-1", "NaN", "Infinity", "abc")]
        rows += [{"quantity": "1", "unit_price": "0"}, {"quantity": "1", "selected_unit": "oz"},
                 {"selling_mode": "amount", "requested_amount": "-5"},
                 {"quantity": "1", "conversion_factor": "0", "selected_unit": "invalid"}]
        for row in rows:
            with self.subTest(row=row), self.assertRaises(ValueError):
                calculate_line(almond(), row)
        self.assertEqual(to_base("50", "kg"), D("50000"))

    def test_non_weight_configuration(self):
        config = configuration({"unit": "box"})
        self.assertEqual(config["allowed_selling_units"], ["box"])
        self.assertEqual(to_base("2", "box", "box"), D("2"))
        with self.assertRaises(ValueError):
            to_base("2", "kg", "box")


class CommerceTests(unittest.TestCase):
    config_class = TestConfig

    def setUp(self):
        self.app = create_app(self.config_class)
        self.context = self.app.app_context()
        self.context.push()
        db.create_all()
        user = User(full_name="Test", email="test@example.test", password_hash="unused", role=UserRole.ADMIN)
        db.session.add(user)
        charts = {}
        for code, type_ in [("1000", ChartAccountType.ASSET), ("1100", ChartAccountType.ASSET),
            ("1200", ChartAccountType.ASSET), ("2000", ChartAccountType.LIABILITY),
            ("3000", ChartAccountType.EQUITY), ("4000", ChartAccountType.INCOME),
            ("5000", ChartAccountType.COGS), ("6000", ChartAccountType.EXPENSE)]:
            charts[code] = ChartOfAccount(account_code=code, account_name=code, account_type=type_, is_active=True)
            db.session.add(charts[code])
        db.session.flush()
        self.cash = FinancialAccount(account_name="Cash", account_type=FinancialAccountType.CASH,
            chart_account_id=charts["1000"].id, current_balance=D("1000000"), opening_balance=D("1000000"))
        self.customer = Customer(full_name="Customer", opening_balance=D("0"))
        self.supplier = Supplier(supplier_name="Supplier", opening_balance=D("0"))
        self.item = Item(item_name="Almonds", sku="TEST-1", **configuration({}), average_cost=D("0"),
            purchase_price=D("1800"), sale_price=D("2500"), stock_quantity=D("0"), low_stock_threshold=D("1000"))
        db.session.add_all([self.cash, self.customer, self.supplier, self.item])
        db.session.commit()
        self.user_id = user.id

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.context.pop()

    def purchase(self, **overrides):
        return PurchaseService.create_purchase({"supplier_id": self.supplier.id,
            "purchase_items": [{"item_id": self.item.id, "quantity": "50", "selected_unit": "kg", "unit_cost": "1800"}], **overrides}, self.user_id)

    def sale(self, rows=None, **overrides):
        return SaleService.create_sale({"customer_id": self.customer.id,
            "sale_items": rows or [{"item_id": self.item.id, "selling_mode": "amount", "requested_amount": "300", "selected_unit": "g"}], **overrides}, self.user_id)

    def assert_balanced(self):
        for entry in JournalEntry.query.all():
            self.assertEqual(sum(l.debit_amount for l in entry.lines), sum(l.credit_amount for l in entry.lines))

    def test_dashboard_today_and_month_profit_use_historical_costs_and_expenses(self):
        from datetime import date, datetime
        from unittest.mock import patch
        from app.models import Expense
        self.purchase()
        for day in (20, 1):
            sale = self.sale()
            move_bill_date(sale["id"], datetime(2026, 12, day, 12))
            db.session.commit()
        old = self.sale()
        move_bill_date(old["id"], datetime(2026, 11, 30, 12))
        expense_chart = ChartOfAccount.query.filter_by(account_code="6000").one()
        for day, amount in ((date(2026,12,20), "20"), (date(2026,12,1), "30"), (date(2026,11,30), "50")):
            db.session.add(Expense(expense_date=day, amount=D(amount), description="Test expense",
                expense_category_account_id=expense_chart.id, paid_from_account_id=self.cash.id, created_by_id=self.user_id))
        # Current catalogue prices/costs must not rewrite realized sale profit.
        self.item.sale_price = D("9000")
        self.item.average_cost = D("8")
        db.session.commit()
        with patch("app.services.report_service.date", wraps=date) as clock:
            clock.today.return_value = date(2026,12,20)
            summary = ReportService.get_dashboard_summary()
        self.assertEqual(D(summary["today_profit"]), D("64"))
        self.assertEqual(D(summary["month_profit"]), D("118"))
        self.assertEqual(D(summary["today_sales"]), D("300"))
        from flask_jwt_extended import create_access_token
        token = create_access_token(identity=str(self.user_id), additional_claims={"role":"admin"})
        client = self.app.test_client()
        headers = {"Authorization":f"Bearer {token}"}
        url = "/api/reports/profit-loss"
        for query, expected in (({"date_from":"2026-12-20","date_to":"2026-12-20"}, "64"),
                                ({"date_from":"2026-12-01","date_to":"2026-12-20"}, "118"),
                                ({"date_to":"2026-12-01"}, "88"),
                                ({"date_from":"2027-01-01"}, "0"), ({}, "152")):
            response = client.get(url, query_string=query, headers=headers)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(D(response.get_json()["data"]["net_profit"]), D(expected))
        for query in ({"date_from":"invalid"}, {"date_from":"2026-12-20","date_to":"2026-12-01"}):
            self.assertEqual(client.get(url, query_string=query, headers=headers).status_code, 400)

        from flask_jwt_extended import create_access_token
        token = create_access_token(identity=str(self.user_id), additional_claims={"role":"staff"})
        body = self.app.test_client().get("/api/dashboard/summary", headers={"Authorization":f"Bearer {token}"}).get_json()["data"]
        self.assertNotIn("today_profit", body)
        self.assertNotIn("month_profit", body)

    def test_pos_payment_methods_route_to_cash_and_bank_without_account_selection(self):
        self.purchase()
        chart = ChartOfAccount(account_code="1010", account_name="Bank", account_type=ChartAccountType.ASSET, is_active=True)
        db.session.add(chart)
        db.session.flush()
        bank = FinancialAccount(account_name="Bank", account_type=FinancialAccountType.BANK,
            chart_account_id=chart.id, current_balance=D("0"), opening_balance=D("0"))
        db.session.add(bank)
        db.session.commit()
        opening_cash = self.cash.current_balance
        cash_sale = self.sale(paid_amount="100", payment_method="cash")
        self.assertEqual(cash_sale["receipt_account_id"], self.cash.id)
        self.assertEqual(self.cash.current_balance, opening_cash + D("100"))
        self.assertEqual(bank.current_balance, D("0"))
        bank_sale = self.sale(paid_amount="300", payment_method="bank_transfer")
        self.assertEqual(bank_sale["receipt_account_id"], bank.id)
        self.assertEqual(bank.current_balance, D("300"))
        self.assertEqual(self.cash.current_balance, opening_cash + D("100"))
        self.assert_balanced()
        SaleService.delete_sale(bank_sale["id"], self.user_id, bill_change_context(bank_sale["id"]))
        self.assertEqual(bank.current_balance, D("0"))
        self.assertEqual(self.cash.current_balance, opening_cash + D("100"))
        self.assert_balanced()

    def test_missing_bank_or_wrong_account_rolls_back_sale(self):
        self.purchase()
        stock = self.item.stock_quantity
        cash = self.cash.current_balance
        journals = JournalEntry.query.count()
        with self.assertRaises(LookupError):
            self.sale(paid_amount="300", payment_method="bank_transfer")
        with self.assertRaises(ValueError):
            self.sale(paid_amount="300", payment_method="bank_transfer", receipt_account_id=self.cash.id)
        self.assertEqual(self.item.stock_quantity, stock)
        self.assertEqual(self.cash.current_balance, cash)
        self.assertEqual(Sale.query.count(), 0)
        self.assertEqual(JournalEntry.query.count(), journals)

    def test_pos_bill_update_resolves_changed_payment_method_without_new_invoice(self):
        self.purchase()
        chart=ChartOfAccount(account_code="1010",account_name="Bank",account_type=ChartAccountType.ASSET,is_active=True)
        db.session.add(chart);db.session.flush()
        bank=FinancialAccount(account_name="Bank",account_type=FinancialAccountType.BANK,chart_account_id=chart.id,current_balance=D("0"),opening_balance=D("0"))
        db.session.add(bank);db.session.commit()
        opening=self.cash.current_balance
        original=self.sale(paid_amount="300",payment_method="cash")
        updated=SaleService.update_sale(original["id"], {**bill_change_context(original["id"]), "receipt_account_id":None,"payment_method":"bank_transfer","paid_amount":"300","discount_amount":"0","tax_amount":"0",
            "sale_items":[{"item_id":self.item.id,"quantity":"120","selected_unit":"g","pricing_unit":"kg","unit_price":"2500"}]},self.user_id)
        self.assertEqual(updated["id"],original["id"])
        self.assertEqual(updated["invoice_number"],original["invoice_number"])
        self.assertEqual(Sale.query.count(),1)
        self.assertEqual(updated["receipt_account_id"],bank.id)
        self.assertEqual(self.cash.current_balance,opening)
        self.assertEqual(bank.current_balance,D("300"))
        self.assertEqual(self.item.stock_quantity,D("49880"))
        self.assert_balanced()

    def test_purchase_amount_sale_cogs_profit_and_accounting(self):
        purchase = self.purchase()
        self.assertEqual(self.item.stock_quantity, D("50000"))
        self.assertEqual(self.item.average_cost, D("1.8"))
        self.assertEqual(D(purchase["total_amount"]), D("90000"))
        sale = self.sale(paid_amount="300", receipt_account_id=self.cash.id, payment_method="cash")
        self.assertEqual(D(sale["sale_items"][0]["base_quantity"]), D("120"))
        report = ReportService.get_profit_loss_report()
        self.assertEqual(D(report["total_cogs"]), D("216"))
        self.assertEqual(D(report["gross_profit"]), D("84"))
        self.assert_balanced()

    def test_mixed_invoice_and_remaining_stock(self):
        self.purchase()
        sale = self.sale(rows=[{"item_id": self.item.id, "quantity": "2", "selected_unit": "kg"},
            {"item_id": self.item.id, "quantity": "250", "selected_unit": "g"},
            {"item_id": self.item.id, "selling_mode": "amount", "requested_amount": "300", "selected_unit": "g"}])
        self.assertEqual(self.item.stock_quantity, D("47630"))
        self.assertEqual(len(sale["sale_items"]), 3)
        self.assert_balanced()

    def test_oversell_duplicate_lines_rolls_back_all_changes(self):
        self.purchase()
        before = (Sale.query.count(), JournalEntry.query.count(), StockMovement.query.count())
        with self.assertRaises(ValueError):
            self.sale(rows=[{"item_id": self.item.id, "quantity": "30"}, {"item_id": self.item.id, "quantity": "30"}])
        self.assertEqual(self.item.stock_quantity, D("50000"))
        self.assertEqual(before, (Sale.query.count(), JournalEntry.query.count(), StockMovement.query.count()))

    def test_sale_edit_delete_reverses_cash_stock_and_ledger(self):
        self.purchase()
        opening_cash = self.cash.current_balance
        sale = self.sale(paid_amount="300", receipt_account_id=self.cash.id)
        SaleService.update_sale(sale["id"], {**bill_change_context(sale["id"]), "sale_items": [{"item_id": self.item.id, "quantity": "250", "selected_unit": "g", "unit_price": "2500"}], "paid_amount": "625"}, self.user_id)
        self.assertEqual(self.item.stock_quantity, D("49750"))
        self.assertEqual(self.cash.current_balance, opening_cash + D("625"))
        self.assert_balanced()
        SaleService.delete_sale(sale["id"], self.user_id, bill_change_context(sale["id"]))
        self.assertEqual(self.item.stock_quantity, D("50000"))
        self.assertEqual(self.cash.current_balance, opening_cash)
        self.assert_balanced()

    def test_purchase_edit_delete_reverses_stock_payables_cash_and_ledger(self):
        opening_cash = self.cash.current_balance
        purchase = self.purchase(paid_amount="1000", payment_account_id=self.cash.id)
        updated = PurchaseService.update_purchase(purchase["id"], {**purchase_change_context(purchase["id"]), "purchase_items": [{"item_id": self.item.id,
            "quantity": "25", "selected_unit": "kg", "unit_cost": "2000"}], "paid_amount": "2000"}, self.user_id)
        self.assertEqual(updated["id"], purchase["id"])
        self.assertEqual(self.item.stock_quantity, D("25000"))
        self.assertEqual(self.item.average_cost, D("2"))
        self.assertEqual(self.supplier.current_balance, D("48000"))
        self.assertEqual(self.supplier.opening_balance, D("0"))
        self.assertEqual(self.cash.current_balance, opening_cash - D("2000"))
        self.assert_balanced()
        PurchaseService.delete_purchase(purchase["id"], self.user_id, purchase_change_context(purchase["id"]))
        self.assertEqual(self.item.stock_quantity, D("0"))
        self.assertEqual(self.supplier.current_balance, D("0"))
        self.assertEqual(self.supplier.opening_balance, D("0"))
        self.assertEqual(self.cash.current_balance, opening_cash)
        self.assertEqual(Purchase.query.count(), 1)
        self.assertEqual(db.session.get(Purchase, purchase["id"]).purchase_status, "cancelled")
        self.assertGreater(JournalEntry.query.count(), 0)
        self.assert_balanced()

    def test_purchase_with_later_activity_rejected_atomically(self):
        purchase = self.purchase()
        self.sale()
        stock = self.item.stock_quantity
        with self.assertRaises(ValueError):
            PurchaseService.delete_purchase(purchase["id"], self.user_id, purchase_change_context(purchase["id"]))
        self.assertEqual(self.item.stock_quantity, stock)
        self.assertEqual(Purchase.query.count(), 1)

    def test_purchase_can_be_reversed_after_downstream_sale_is_reversed(self):
        purchase = self.purchase()
        sale = self.sale()
        SaleService.delete_sale(sale["id"], self.user_id, bill_change_context(sale["id"]))
        PurchaseService.delete_purchase(purchase["id"], self.user_id, purchase_change_context(purchase["id"]))
        self.assertEqual(self.item.stock_quantity, D("0"))
        self.assertEqual(self.supplier.current_balance, D("0"))
        self.assertEqual(self.supplier.opening_balance, D("0"))
        self.assert_balanced()

    def test_historical_units_and_prices_survive_product_changes(self):
        self.purchase()
        sale = self.sale()
        self.item.sale_price = D("4000")
        self.item.default_selling_unit = "mg"
        db.session.commit()
        saved = SaleService.serialize_sale(db.session.get(Sale, sale["id"]))["sale_items"][0]
        self.assertEqual(D(saved["quantity"]), D("120"))
        self.assertEqual(saved["selected_unit"], "g")
        self.assertEqual(saved["pricing_unit"], "kg")
        self.assertEqual(D(saved["unit_price"]), D("2500"))

    def test_landed_cost_includes_invoice_discount_and_tax(self):
        self.purchase(discount_amount="1000", tax_amount="500")
        self.assertEqual(money(self.item.stock_quantity * self.item.average_cost), D("89500"))
        self.assert_balanced()

    def test_fractional_units_are_persisted_and_client_totals_are_not_trusted(self):
        self.purchase()
        sale = self.sale(rows=[
            {"item_id": self.item.id, "quantity": "1", "selected_unit": "kg", "line_total": "0.01", "base_quantity": "1"},
            {"item_id": self.item.id, "quantity": "250", "selected_unit": "g"},
            {"item_id": self.item.id, "quantity": "500", "selected_unit": "mg"},
        ])
        self.assertEqual(D(sale["total_amount"]), D("3126.25"))
        self.assertEqual(D(sale["sale_items"][2]["base_quantity"]), D("0.5"))
        self.assertEqual(D(sale["sale_items"][2]["quantity"]), D("500"))
        self.assertEqual(self.item.stock_quantity, D("48749.5"))
        self.assert_balanced()

    def test_actual_measured_weight_changes_stock_and_payable(self):
        self.purchase()
        sale = self.sale(rows=[{"item_id": self.item.id, "selling_mode": "amount", "requested_amount": "300",
            "selected_unit": "g", "actual_measured_quantity": "121"}])
        self.assertEqual(D(sale["total_amount"]), D("302.50"))
        self.assertEqual(self.item.stock_quantity, D("49879"))
        self.assertEqual(D(sale["sale_items"][0]["requested_amount"]), D("300"))
        self.assert_balanced()

    def test_mixed_products_invoice_matches_acceptance_total(self):
        self.purchase()
        rows = [{"item_id": self.item.id, "selling_mode": "amount", "requested_amount": "300", "selected_unit": "g"}]
        for name, rate, quantity, unit in [("Cashews", "3200", "500", "g"),
                ("Pistachios", "4000", "1", "kg"), ("Walnuts", "1800", "250", "g")]:
            item = Item(item_name=name, sku=name, **configuration({}), average_cost=D("1"),
                sale_price=D(rate), stock_quantity=D("5000"), low_stock_threshold=D("0"))
            db.session.add(item)
            db.session.flush()
            rows.append({"item_id": item.id, "quantity": quantity, "selected_unit": unit})
        db.session.commit()
        sale = self.sale(rows=rows)
        self.assertEqual(D(sale["total_amount"]), D("6350"))
        self.assert_balanced()

    def test_non_weight_purchase_and_sale(self):
        item = Item(item_name="Gift box", sku="BOX", **configuration({"unit": "box", "weight_precision": "1"}),
            average_cost=D("0"), sale_price=D("150"), purchase_price=D("100"), stock_quantity=D("0"), low_stock_threshold=D("1"))
        db.session.add(item)
        db.session.commit()
        self.purchase(purchase_items=[{"item_id": item.id, "quantity": "10", "unit_cost": "100", "selected_unit": "box"}])
        self.sale(rows=[{"item_id": item.id, "quantity": "2", "selected_unit": "box"}])
        self.assertEqual(item.stock_quantity, D("8"))
        self.assertEqual(item.average_cost, D("100"))
        with self.assertRaises(ValueError):
            self.sale(rows=[{"item_id": item.id, "selling_mode": "amount", "requested_amount": "100"}])
        self.assert_balanced()

    def test_invalid_edit_rolls_back_original_invoice(self):
        self.purchase()
        sale = self.sale()
        with self.assertRaises(ValueError):
            SaleService.update_sale(sale["id"], {**bill_change_context(sale["id"]), "sale_items": [{"item_id": self.item.id, "quantity": "999"}]}, self.user_id)
        saved = SaleService.serialize_sale(db.session.get(Sale, sale["id"]))
        self.assertEqual(D(saved["total_amount"]), D("300"))
        self.assertEqual(self.item.stock_quantity, D("49880"))
        self.assertEqual(self.customer.current_balance, D("300"))
        self.assertEqual(self.customer.opening_balance, D("0"))
        self.assert_balanced()

    def test_auth_items_payments_and_expenses_api_regression(self):
        from app.extensions import bcrypt
        user = db.session.get(User, self.user_id)
        user.password_hash = bcrypt.generate_password_hash("testing-password").decode()
        db.session.commit()
        client = self.app.test_client()
        self.assertEqual(client.get("/api/items").status_code, 401)
        login = client.post("/api/auth/login", json={"email": user.email, "password": "testing-password"})
        self.assertEqual(login.status_code, 200, login.get_json())
        token = login.get_json()["data"]["tokens"]["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        for path in ("/api/auth/me", "/api/items", "/api/customers", "/api/suppliers", "/api/accounts/financial-accounts"):
            response = client.get(path, headers=headers)
            self.assertEqual(response.status_code, 200, (path, response.get_json()))
        opening = client.post("/api/items", headers=headers, json={"item_name": "Opening", "category": "Nuts",
            "unit": "g", "stock_unit": "kg", "stock_quantity": "2", "low_stock_threshold": "0.5", "average_cost": "1.8", "sale_price": "2500"})
        self.assertEqual(opening.status_code, 201, opening.get_json())
        self.assertEqual(D(opening.get_json()["data"]["stock_quantity"]), D("2000"))
        legacy = client.post("/api/items", headers=headers, json={"item_name": "Legacy kg", "category": "Nuts",
            "unit": "kg", "stock_quantity": "2", "low_stock_threshold": "0.5", "average_cost": "1800", "sale_price": "2500"})
        self.assertEqual(legacy.status_code, 201, legacy.get_json())
        self.assertEqual(D(legacy.get_json()["data"]["average_cost"]), D("1.8"))
        self.assertEqual(legacy.get_json()["data"]["sale_pricing_unit"], "kg")
        self.purchase()
        sale = self.sale()
        payment = client.post("/api/payments/customer", headers=headers, json={"customer_id": self.customer.id,
            "sale_id": sale["id"], "account_id": self.cash.id, "amount": "100", "payment_method": "cash", "request_key": "receipt-test", "payment_date": "2026-01-01"})
        self.assertEqual(payment.status_code, 201, payment.get_json())
        self.assertEqual(self.customer.current_balance, D("200"))
        self.assertEqual(self.customer.opening_balance, D("0"))
        expense_account = ChartOfAccount.query.filter_by(account_code="6000").one()
        expense = client.post("/api/expenses", headers=headers, json={"expense_date": "2026-12-19",
            "expense_category_account_id": expense_account.id, "paid_from_account_id": self.cash.id,
            "amount": "50", "description": "Test expense"})
        self.assertEqual(expense.status_code, 201, expense.get_json())
        self.assert_balanced()


if __name__ == "__main__":
    unittest.main()

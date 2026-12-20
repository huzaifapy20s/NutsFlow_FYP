from datetime import date
from decimal import Decimal as D
import unittest

from flask_jwt_extended import create_access_token

from app.models import (db, Item, Customer, Supplier, Category, ParentProduct, ProductVariety, QualityGrade,
    SkuIdentifier, Expense, ChartOfAccount, StockMovement, MovementType, ReferenceType)
from app.services.catalog_service import CatalogService, identity_key
from app.services.uom_service import configuration
from app.utils.pagination import ledger_response
import test_uom


class PaginationTests(unittest.TestCase):
    config_class = test_uom.TestConfig

    def setUp(self):
        test_uom.CommerceTests.setUp(self)
        self.client = self.app.test_client()
        self.headers = {"Authorization": "Bearer " + create_access_token(identity=str(self.user_id), additional_claims={"role": "admin"})}
        self.category = CatalogService.save("categories", {"name": "Dry Fruits"})
        self.parent = CatalogService.save("products", {"name": "Almonds", "code": "ALM", "category_id": self.category["id"]})
        for number in range(1, 28):
            item = Item(item_name=f"Page Almonds {number:02d}", sku=f"PAGE-{number:03d}", category="Dry Fruits", parent_product_id=self.parent["id"],
                variant_key=identity_key(self.parent["id"], origin=f"Origin {number}"), origin=f"Origin {number}", **configuration({}),
                stock_quantity=D("1000"), low_stock_threshold=D("100"), average_cost=D("2"), purchase_price=D("1800"), sale_price=D("2500"))
            db.session.add(item)
            db.session.add(Customer(full_name=f"Page customer {number:02d}", phone="03001234567", email=f"c{number}@example.test", opening_balance=D("10")))
            db.session.add(Supplier(supplier_name=f"Page supplier {number:02d}", opening_balance=D("20")))
        db.session.flush()
        self.last = Item.query.filter_by(sku="PAGE-027").one()
        db.session.add(SkuIdentifier(sku="OLD-PAGE-LAST", item_id=self.last.id))
        db.session.commit()

    def tearDown(self):
        test_uom.CommerceTests.tearDown(self)

    def get(self, path, **params):
        response = self.client.get(path, query_string=params, headers=self.headers)
        self.assertEqual(response.status_code, 200, (path, response.get_json()))
        return response.get_json()

    def test_server_page_limit_lookup_exception_and_deterministic_navigation(self):
        first = self.get("/api/items", limit=500)
        self.assertEqual(len(first["data"]), 10)
        self.assertEqual(first["pagination"]["per_page"], 10)
        self.assertEqual(first["pagination"]["total_records"], 28)
        self.assertEqual(D(first["summary"]["inventory_value"]), D("54000"))
        self.assertEqual(D(first["summary"]["stock_by_unit"]["g"]), D("27000"))
        ids = []
        for page in (1, 2, 3): ids += [row["id"] for row in self.get("/api/items", page=page, sort_by="name")["data"]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(len(ids), 28)
        last = self.get("/api/items", page=999)
        self.assertEqual(last["pagination"]["page"], 3)
        self.assertEqual(len(last["data"]), 8)
        self.assertEqual(len(self.get("/api/items", lookup="true")["data"]), 28)

    def test_global_alias_search_catalog_filters_and_parent_stock_totals(self):
        result = self.get("/api/items", search="old-page-last")
        self.assertEqual([row["id"] for row in result["data"]], [self.last.id])
        grouped = self.get("/api/items", parent_product_id=self.parent["id"], sort_by="parent", page=2)
        self.assertEqual(len(grouped["data"]), 10)
        self.assertEqual(grouped["pagination"]["total_records"], 27)
        self.assertEqual(D(grouped["summary"]["parent_stock"][str(self.parent["id"])]["g"]), D("27000"))
        CatalogService.save("categories", {"is_active": False}, self.category["id"])
        self.assertEqual(self.get("/api/items")["pagination"]["total_records"], 1)
        self.assertEqual(self.get("/api/items", status="inactive")["pagination"]["total_records"], 27)

    def test_customer_supplier_and_account_totals_are_not_page_totals(self):
        for endpoint, balance in (("customers", "270"), ("suppliers", "540")):
            first = self.get(f"/api/{endpoint}")
            later = self.get(f"/api/{endpoint}", page=3)
            self.assertEqual(len(first["data"]), 10)
            self.assertEqual(first["summary"], later["summary"])
            self.assertEqual(D(first["summary"]["balance"]), D(balance))
            self.assertEqual(self.get(f"/api/{endpoint}", search=f"Page {'customer' if endpoint == 'customers' else 'supplier'} 27")["pagination"]["total_records"], 1)
        summary = self.get("/api/accounts/summary")["data"]
        self.assertEqual(summary["customer_count"], 28)
        self.assertEqual(D(summary["receivables"]), D("270"))
        self.assertEqual(D(summary["payables"]), D("540"))

    def test_all_catalog_lists_are_bounded_and_search_the_complete_scope(self):
        for number in range(1, 28):
            db.session.add(Category(name=f"Category {number:02d}", name_key=f"category {number:02d}"))
            db.session.add(ParentProduct(name=f"Parent {number:02d}", name_key=f"parent {number:02d}", code=f"P{number}", category_id=self.category["id"]))
            db.session.add(ProductVariety(name=f"Variety {number:02d}", name_key=f"variety {number:02d}", code=f"V{number}", parent_product_id=self.parent["id"]))
            db.session.add(QualityGrade(name=f"Grade {number:02d}", name_key=f"grade {number:02d}", code=f"G{number}"))
        db.session.commit()
        for kind in ("categories", "products", "varieties", "grades"):
            result = self.get(f"/api/catalog/{kind}", page=2)
            self.assertEqual(len(result["data"]), 10)
            self.assertGreaterEqual(result["pagination"]["total_records"], 27)
            self.assertEqual(len(self.get(f"/api/catalog/{kind}", search="27")["data"]), 1)
        self.assertEqual(len(self.get("/api/catalog/lookup")["data"]["grades"]), 27)

    def test_invoices_reports_and_ledger_keep_complete_totals_and_running_balances(self):
        for _ in range(27):
            test_uom.CommerceTests.purchase(self, purchase_items=[{"item_id": self.item.id, "quantity": "1", "selected_unit": "kg", "unit_cost": "1800"}])
            test_uom.CommerceTests.sale(self)
        for endpoint, expected in (("sales", "8100"), ("purchases", "48600")):
            first = self.get(f"/api/{endpoint}")
            third = self.get(f"/api/{endpoint}", page=3)
            self.assertEqual(len(third["data"]), 7)
            self.assertEqual(D(third["summary"]["total_amount"]), D(expected))
            self.assertEqual(first["summary"], third["summary"])
        income = ChartOfAccount.query.filter_by(account_code="4000").one()
        data = self.get(f"/api/accounts/general-ledger/{income.id}", page=3)["data"]
        self.assertEqual(len(data["ledger_entries"]), 7)
        self.assertEqual(D(data["total_credit"]), D("8100"))
        self.assertEqual(D(data["closing_balance"]), D("-8100"))
        self.assertEqual(D(data["ledger_entries"][-1]["balance"]), D("-300"))
        latest = self.get(f"/api/accounts/general-ledger/{income.id}")["data"]
        self.assertEqual(D(latest["ledger_entries"][0]["balance"]), D("-8100"))
        filtered = self.get(f"/api/accounts/general-ledger/{income.id}", search="sale", sort_by="date", sort_order="desc")["data"]
        self.assertEqual(D(filtered["filtered_closing_balance"]), D("-8100"))
        self.assertEqual(D(self.get("/api/reports/products")["summary"]["sales_amount"]), D("8100"))
        self.assertEqual(D(self.get("/api/reports/sales")["summary"]["total_sales"]), D("8100"))
        self.assertEqual(D(self.get("/api/reports/best-selling")["summary"]["total_revenue"]), D("8100"))

    def test_stock_expenses_movements_and_financial_lists_use_full_summaries(self):
        expense_chart = ChartOfAccount.query.filter_by(account_code="6000").one()
        for number in range(1, 28):
            db.session.add(Expense(expense_date=date.today(), expense_category_account_id=expense_chart.id, paid_from_account_id=self.cash.id,
                amount=D("100"), description=f"Expense {number:02d}", created_by_id=self.user_id))
            db.session.add(StockMovement(item_id=self.item.id, movement_type=MovementType.ADJUSTMENT_IN, reference_type=ReferenceType.MANUAL,
                reference_id=number, quantity=D("1"), unit_cost=D("0"), created_by_id=self.user_id))
        db.session.commit()
        expenses = self.get("/api/expenses", page=3)
        self.assertEqual(len(expenses["data"]), 7)
        self.assertEqual(D(expenses["summary"]["total_amount"]), D("2700"))
        self.assertEqual(D(expenses["summary"]["current_month"]), D("2700"))
        self.assertEqual(len(self.get(f"/api/items/{self.item.id}/movements", page=2)["data"]), 10)
        stock = self.get("/api/reports/stock", status="all", page=3)
        self.assertEqual(D(stock["summary"]["inventory_value"]), D("54000"))
        self.assertEqual(D(stock["summary"]["retail_value"]), D("67500"))
        self.assertEqual(self.get("/api/accounts/financial-accounts")["pagination"]["total_records"], 1)

    def test_latest_created_records_are_first_across_pages(self):
        for endpoint, model in (("items", Item), ("customers", Customer), ("suppliers", Supplier)):
            newest = model.query.order_by(model.id.desc()).first().id
            first = self.get(f"/api/{endpoint}")
            self.assertEqual(first["data"][0]["id"], newest)
            ids = []
            for page in (1, 2, 3):
                ids.extend(row["id"] for row in self.get(f"/api/{endpoint}", page=page)["data"])
            self.assertEqual(ids, sorted(ids, reverse=True))
            self.assertEqual(len(ids), len(set(ids)))
            ascending = self.get(f"/api/{endpoint}", sort_by="id", sort_order="asc")
            self.assertEqual(ascending["data"][0]["id"], min(ids))
        for _ in range(2):
            test_uom.CommerceTests.purchase(self)
            test_uom.CommerceTests.sale(self)
        for endpoint in ("purchases", "sales"):
            ids = [row["id"] for row in self.get(f"/api/{endpoint}")["data"]]
            self.assertEqual(len(ids), 2)
            self.assertEqual(ids, sorted(ids, reverse=True))

    def test_all_account_ledgers_show_newest_first_without_recalculating_balances(self):
        for _ in range(3):
            test_uom.CommerceTests.purchase(self)
            test_uom.CommerceTests.sale(self)
        income = ChartOfAccount.query.filter_by(account_code="4000").one()
        for url in (f"/api/accounts/general-ledger/{income.id}",
                    f"/api/accounts/customer-ledger/{self.customer.id}",
                    f"/api/accounts/supplier-ledger/{self.supplier.id}"):
            body = self.get(url)["data"]
            rows = body["ledger_entries"]
            self.assertEqual(D(rows[0]["balance"]), D(body["closing_balance"]))
            self.assertEqual(body["closing_balance"], body["filtered_closing_balance"])
            positions = [int(row["id"].rsplit("_", 1)[1]) for row in rows]
            self.assertEqual(positions, sorted(positions, reverse=True))
            filtered = self.get(url, search=rows[0]["description"])["data"]
            self.assertEqual(filtered["ledger_entries"][0]["id"], rows[0]["id"])
            self.assertEqual(filtered["ledger_entries"][0]["balance"], rows[0]["balance"])

    def test_invalid_empty_and_last_page_after_deletion(self):
        for endpoint in ("/api/items", "/api/customers", "/api/suppliers", "/api/sales", "/api/purchases", "/api/expenses", "/api/catalog/grades", "/api/reports/products", "/api/reports/sales", "/api/accounts/chart-of-accounts", "/api/dashboard/low-stock"):
            for params in ({"page": 0}, {"page": "invalid"}, {"per_page": -1}):
                response = self.client.get(endpoint, query_string=params, headers=self.headers)
                self.assertEqual(response.status_code, 400, (endpoint, params, response.get_json()))
        empty = self.get("/api/items", search="does-not-exist", page=9)
        self.assertEqual(empty["data"], [])
        self.assertEqual(empty["pagination"]["page"], 1)
        self.assertEqual(empty["pagination"]["total_pages"], 0)
        self.assertEqual(self.client.get("/api/items", query_string={"sort_by": "unsupported"}, headers=self.headers).status_code, 400)
        # The server clamps a now-empty final page after a deletion/deactivation.
        for row in Customer.query.order_by(Customer.id.desc()).limit(8): row.is_active = False
        db.session.commit()
        page = self.get("/api/customers", page=3)
        self.assertEqual(page["pagination"]["page"], 2)
        self.assertEqual(len(page["data"]), 10)

    def test_more_than_ten_transaction_lines_remain_supported(self):
        lines = [{"item_id": self.item.id, "quantity": "1", "selected_unit": "kg", "unit_cost": "1800"} for _ in range(12)]
        purchase = test_uom.CommerceTests.purchase(self, purchase_items=lines)
        self.assertEqual(len(purchase["purchase_items"]), 12)
        sale = test_uom.CommerceTests.sale(self, rows=[{"item_id": self.item.id, "quantity": "100", "selected_unit": "g"} for _ in range(12)])
        self.assertEqual(len(self.get(f'/api/sales/{sale["id"]}')["data"]["sale_items"]), 12)
        self.assertEqual(len(self.get(f'/api/purchases/{purchase["id"]}')["data"]["purchase_items"]), 12)


if __name__ == "__main__": unittest.main()

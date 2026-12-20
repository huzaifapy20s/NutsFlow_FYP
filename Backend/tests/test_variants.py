from decimal import Decimal as D
import unittest

from flask_jwt_extended import create_access_token
from sqlalchemy.exc import IntegrityError

from app.models import (db, Item, Sale, Purchase, Category, ParentProduct, ProductVariety, QualityGrade,
                        SkuIdentifier, SkuChange, StockMovement)
from app.api.item_routes import _create_item
from app.services.catalog_service import CatalogService
from app.services.purchase_service import PurchaseService
from app.services.sale_service import SaleService
from app.services.product_report_service import ProductReportService
from app.services.uom_service import configuration
import test_uom


class VariantTests(test_uom.CommerceTests):
    def setUp(self):
        super().setUp()
        self.category = CatalogService.save("categories", {"name": "Dry Fruits"})
        self.parent = CatalogService.save("products", {"name": "Almonds", "code": "alm", "category_id": self.category["id"]})
        self.variety = CatalogService.save("varieties", {"name": "American", "code": "ame", "parent_product_id": self.parent["id"]})
        self.standard = CatalogService.save("grades", {"name": "Standard", "code": "std"})
        self.premium = CatalogService.save("grades", {"name": "Premium", "code": "prm"})

    def variant(self, **changes):
        payload = {"parent_product_id": self.parent["id"], "variety_id": self.variety["id"], "grade_id": self.standard["id"],
                   "unit": "g", "stock_unit": "kg", "purchase_price": "1800", "sale_price": "2500", **changes}
        response, status = _create_item(payload, self.user_id)
        self.assertEqual(status, 201)
        return db.session.get(Item, response.get_json()["data"]["id"])

    def buy_variant(self, variant, quantity="50", rate="1800"):
        return self.purchase(purchase_items=[{"item_id": variant.id, "quantity": quantity, "selected_unit": "kg", "pricing_unit": "kg", "unit_cost": rate}])

    def sell_variant(self, variant, amount="300"):
        return self.sale(rows=[{"item_id": variant.id, "selling_mode": "amount", "requested_amount": amount, "selected_unit": "g"}])

    def headers(self, role="admin"):
        return {"Authorization": "Bearer " + create_access_token(identity=str(self.user_id), additional_claims={"role": role})}

    def test_codes_skus_collision_suffix_and_optional_identity(self):
        first = self.variant()
        self.assertEqual(first.sku, "ALM-AME-STD")
        premium = self.variant(grade_id=self.premium["id"])
        self.assertEqual(premium.sku, "ALM-AME-PRM")
        roasted = self.variant(processing="Roasted")
        self.assertEqual(roasted.sku, "ALM-AME-STD-001")
        self.assertEqual(first.stock_quantity, D("0"))
        self.assertEqual(first.average_cost, D("0"))
        self.assertEqual(len(db.session.get(ParentProduct, self.parent["id"]).items), 3)
        cash = CatalogService.save("products", {"name": "Cashews", "code": "csh", "category_id": self.category["id"]})
        variety = CatalogService.save("varieties", {"name": "W320", "code": "w-320", "parent_product_id": cash["id"]})
        cashew = self.variant(parent_product_id=cash["id"], variety_id=variety["id"])
        self.assertEqual(cashew.sku, "CSH-W320-STD")

    def test_duplicate_variant_sku_and_catalog_names_are_rejected(self):
        first = self.variant(origin=" USA ")
        with self.assertRaises(ValueError): self.variant(origin="usa")
        self.assertEqual(Item.query.filter_by(parent_product_id=self.parent["id"]).count(), 1)
        duplicate = Item(item_name="Duplicate", sku=first.sku, **configuration({}), average_cost=D("0"), sale_price=D("1"), stock_quantity=D("0"), low_stock_threshold=D("0"))
        db.session.add(duplicate)
        with self.assertRaises(IntegrityError): db.session.flush()
        db.session.rollback()
        with self.assertRaises(ValueError): CatalogService.save("categories", {"name": " dry  fruits "})
        with self.assertRaises(ValueError): CatalogService.save("varieties", {"name": " american ", "code": "OTHER", "parent_product_id": self.parent["id"]})

    def test_variant_wac_uses_remaining_base_stock_and_keeps_sku(self):
        first, other = self.variant(), self.variant(grade_id=self.premium["id"])
        sku = first.sku
        self.buy_variant(first)
        self.buy_variant(first, "30", "2000")
        self.assertEqual(first.stock_quantity, D("80000"))
        self.assertEqual(first.average_cost, D("1.875"))
        self.assertEqual(first.sale_price, D("2500"))
        self.assertEqual(first.sku, sku)
        sale = self.sell_variant(first)
        self.assertEqual(first.stock_quantity, D("79880"))
        self.assertEqual(other.stock_quantity, D("0"))
        self.assertEqual(other.average_cost, D("0"))
        report = ProductReportService.report({"item_id": first.id})[0]
        self.assertEqual(D(report["cogs"]), D("225"))
        self.assertEqual(D(report["gross_profit"]), D("75"))
        self.assert_balanced()
        SaleService.delete_sale(sale["id"], self.user_id, test_uom.bill_change_context(sale["id"]))
        self.assertEqual(first.stock_quantity, D("80000"))

    def test_three_variant_purchase_acceptance_and_mixed_pos(self):
        standard = self.variant()
        mamra_variety = CatalogService.save("varieties", {"name": "Mamra", "code": "MAM", "parent_product_id": self.parent["id"]})
        economy_grade = CatalogService.save("grades", {"name": "Economy", "code": "ECO"})
        mamra = self.variant(variety_id=mamra_variety["id"], grade_id=self.premium["id"], sale_price="4500")
        economy = self.variant(grade_id=economy_grade["id"], sale_price="1800")
        purchase = self.purchase(purchase_items=[{"item_id": item.id, "quantity": quantity, "selected_unit": "kg", "unit_cost": rate}
            for item, quantity, rate in [(standard, "50", "1800"), (mamra, "20", "3500"), (economy, "30", "1200")]])
        self.assertEqual(D(purchase["total_amount"]), D("196000"))
        self.assertEqual((standard.stock_quantity, mamra.stock_quantity, economy.stock_quantity), (D("50000"), D("20000"), D("30000")))
        sale = self.sale(rows=[{"item_id": item.id, "selling_mode": "amount", "requested_amount": "300", "selected_unit": "g"} for item in (standard, mamra, economy)])
        self.assertEqual(D(sale["total_amount"]), D("900"))
        self.assertEqual([D(row["base_quantity"]) for row in sale["sale_items"]], [D("120"), D("66.667"), D("166.667")])
        grouped = ProductReportService.report({"parent_product_id": self.parent["id"], "group_by": "parent"})
        self.assertEqual(len(grouped), 1)
        self.assertEqual(D(grouped[0]["purchase_amount"]), D("196000"))
        self.assertEqual(D(grouped[0]["sales_amount"]), D("900"))
        self.assert_balanced()

    def test_invoice_names_skus_grades_and_rates_survive_renaming_and_edits(self):
        item = self.variant()
        purchase = self.buy_variant(item)
        sale = self.sell_variant(item)
        original = sale["sale_items"][0]
        CatalogService.save("products", {"name": "Badam", "code": "BAD", "category_id": self.category["id"]}, self.parent["id"])
        CatalogService.save("grades", {"name": "Everyday", "code": "DAY"}, self.standard["id"])
        self.assertEqual(item.sku, "ALM-AME-STD")
        self.assertIn("Badam", item.item_name)
        self.assertEqual(self.app.test_client().put(f"/api/items/{item.id}", json={"sale_price": "3000"}, headers=self.headers()).status_code, 200)
        self.assertEqual(item.sku, "ALM-AME-STD")
        old = SaleService.serialize_sale(db.session.get(Sale, sale["id"]))["sale_items"][0]
        self.assertEqual(old["item_name"], original["item_name"])
        self.assertEqual(old["grade_name"], "Standard")
        CatalogService.correct_sku(item.id, {"sku": "ALM-AME-STANDARD", "reason": "Correct identifier"}, self.user_id)
        self.assertEqual(SaleService.serialize_sale(db.session.get(Sale, sale["id"]))["sale_items"][0]["sku"], "ALM-AME-STD")
        SaleService.update_sale(sale["id"], {**test_uom.bill_change_context(sale["id"]), "sale_items": [{"item_id": item.id, "quantity": "250", "selected_unit": "g", "unit_price": "2500"}]}, self.user_id)
        edited = SaleService.serialize_sale(db.session.get(Sale, sale["id"]))["sale_items"][0]
        self.assertEqual(edited["sku"], "ALM-AME-STD")
        self.assertEqual(edited["item_name"], original["item_name"])
        self.assertEqual(PurchaseService.serialize_purchase(db.session.get(Purchase, purchase["id"]))["purchase_items"][0]["sku"], "ALM-AME-STD")
        SaleService.delete_sale(sale["id"], self.user_id, test_uom.bill_change_context(sale["id"]))
        edited_purchase = PurchaseService.update_purchase(purchase["id"], {**test_uom.purchase_change_context(purchase["id"]), "purchase_items": [{"item_id": item.id, "quantity": "50", "selected_unit": "kg", "unit_cost": "1900"}]}, self.user_id)
        historical = edited_purchase["purchase_items"][0]
        self.assertEqual(historical["sku"], "ALM-AME-STD")
        self.assertEqual(historical["item_name"], original["item_name"])
        self.assertEqual(historical["grade_name"], "Standard")
        self.assert_balanced()

    def test_sku_correction_is_audited_aliases_reserved_and_searchable(self):
        item, other = self.variant(), self.variant(grade_id=self.premium["id"])
        old = item.sku
        CatalogService.correct_sku(item.id, {"sku": "alm-corrected", "reason": "Label correction"}, self.user_id)
        self.assertEqual(item.sku, "ALM-CORRECTED")
        self.assertEqual(SkuChange.query.filter_by(item_id=item.id).one().reason, "Label correction")
        self.assertEqual(db.session.get(SkuIdentifier, old).item_id, item.id)
        with self.assertRaises(ValueError): CatalogService.correct_sku(other.id, {"sku": old, "reason": "Conflict"}, self.user_id)
        client = self.app.test_client()
        response = client.get("/api/items", query_string={"q": old.lower()}, headers=self.headers("staff"))
        self.assertEqual(response.get_json()["data"][0]["id"], item.id)

    def test_inactive_catalog_and_variants_cannot_be_purchased_or_sold(self):
        item = self.variant()
        self.buy_variant(item)
        CatalogService.save("grades", {"name": "Standard", "code": "STD", "is_active": False}, self.standard["id"])
        with self.assertRaises(LookupError): self.sell_variant(item)
        with self.assertRaises(LookupError): self.buy_variant(item, "1")
        self.assertEqual(item.stock_quantity, D("50000"))
        response = self.app.test_client().get("/api/items", headers=self.headers("staff"))
        self.assertNotIn(item.id, [row["id"] for row in response.get_json()["data"]])

    def test_catalog_permissions_validation_preview_and_safe_delete(self):
        client = self.app.test_client()
        payload = {"parent_product_id": self.parent["id"], "variety_id": self.variety["id"], "grade_id": self.standard["id"]}
        preview = client.post("/api/items/sku-preview", json=payload, headers=self.headers()).get_json()["data"]
        self.assertEqual(preview["sku"], "ALM-AME-STD")
        item = self.variant()
        duplicate = client.post("/api/items/sku-preview", json=payload, headers=self.headers()).get_json()["data"]
        self.assertEqual(duplicate["duplicate"]["id"], item.id)
        for path in ("/api/catalog/categories", "/api/items", f"/api/items/{item.id}/sku-correction"):
            self.assertEqual(client.post(path, json={}, headers=self.headers("staff")).status_code, 403)
        self.assertEqual(client.put(f"/api/items/{item.id}", json={"sku": "ILLEGAL"}, headers=self.headers()).status_code, 400)
        self.assertEqual(client.put(f"/api/items/{item.id}", json={"is_active": "false"}, headers=self.headers()).status_code, 400)
        for path in ("/api/catalog/categories", "/api/items/sku-preview"):
            self.assertEqual(client.post(path, json=["invalid"], headers=self.headers()).status_code, 400)
        for path in ("/api/items?category_id=invalid", "/api/reports/stock?category_id=invalid", "/api/reports/best-selling?limit=0"):
            self.assertEqual(client.get(path, headers=self.headers()).status_code, 400)
        with self.assertRaises(ValueError): CatalogService.delete("products", self.parent["id"])
        with self.assertRaises(ValueError): CatalogService.delete("categories", self.category["id"])
        with self.assertRaises(ValueError): self.variant(variety_id=99999)
        self.assertEqual(item.stock_quantity, D("0"))

    def test_filtered_reports_allocate_invoice_discounts_without_double_counting(self):
        first, second = self.variant(), self.variant(grade_id=self.premium["id"])
        self.buy_variant(first, "2"); self.buy_variant(second, "2")
        sale = self.sale(rows=[{"item_id": item.id, "quantity": "100", "selected_unit": "g"} for item in (first, second)], discount_amount="25")
        rows = ProductReportService.report({"parent_product_id": self.parent["id"]})
        self.assertEqual(sum(D(row["sales_amount"]) for row in rows), D(sale["total_amount"]))
        grouped = ProductReportService.report({"group_by": "category", "category_id": self.category["id"]})
        self.assertEqual(len(grouped), 1)
        self.assertEqual(D(grouped[0]["sales_amount"]), D("475"))
        periods = ProductReportService.period_sales("daily", {"grade_id": self.standard["id"]})
        self.assertEqual(D(periods[0]["total_sales"]), D("237.50"))


if __name__ == "__main__": unittest.main()

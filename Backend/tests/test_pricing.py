from decimal import Decimal as D
import test_uom
from flask_jwt_extended import create_access_token
from app.models import db, PriceChange, Item
from app.services.purchase_service import PurchaseService
from app.services.pricing_service import change_price, pricing_details


class PricingTests(test_uom.CommerceTests):
    def line(self, rate, sale, expected):
        return dict(item_id=self.item.id, quantity="10", selected_unit="kg", unit_cost=rate,
                    sale_price=sale, expected_sale_price=expected)

    def test_weighted_average_and_price_sync(self):
        self.purchase(purchase_items=[dict(self.line("3500", "4000", "2500"), quantity="20")])
        sale = self.sale(rows=[dict(item_id=self.item.id, quantity="5", selected_unit="kg")])

        self.purchase(purchase_items=[self.line("4000", "4200", "4000")])
        self.assertEqual(self.item.stock_quantity, D("25000"))
        self.assertEqual(self.item.average_cost, D("3.7"))
        self.assertEqual(self.item.stock_quantity * self.item.average_cost, D("92500"))
        self.assertEqual(self.item.purchase_price, D("4000"))
        self.assertEqual(self.item.sale_price, D("4200"))
        self.assertEqual(D(pricing_details(self.item)["latest_purchase_price"]), D("4000"))
        self.assertEqual(D(pricing_details(self.item)["gross_profit_display"]), D("500"))
        self.assertEqual(PriceChange.query.filter_by(source="purchase", kind="purchase").count(), 2)

    def test_stale_sale_price_rolls_back_everything(self):
        with self.assertRaises(ValueError):
            self.purchase(purchase_items=[self.line("3500", "4000", "2400")])
        self.assertEqual(self.item.stock_quantity, D("0"))
        self.assertEqual(self.item.sale_price, D("2500"))
        self.assertEqual(PriceChange.query.count(), 0)

    def test_manual_reference_does_not_change_cost_or_stock(self):
        self.purchase()
        before = (self.item.stock_quantity, self.item.average_cost)
        change_price(self.item, "purchase", "1200", "manual", self.user_id)
        db.session.commit()
        self.assertEqual((self.item.stock_quantity, self.item.average_cost), before)
        self.assertEqual(D(pricing_details(self.item)["latest_purchase_price"]), D("1800"))

    def test_reversal_restores_reference_price(self):
        purchase = self.purchase(purchase_items=[self.line("3500", "4000", "2500")])
        PurchaseService.delete_purchase(purchase["id"], self.user_id, test_uom.purchase_change_context(purchase["id"]))
        self.assertEqual(self.item.stock_quantity, D("0"))
        self.assertEqual(self.item.sale_price, D("2500"))
        self.assertEqual(self.item.purchase_price, D("1800"))

    def test_history_pages_have_full_totals(self):
        for n in range(12):
            self.purchase(purchase_items=[self.line("1800", "2500", "2500")])
        token = create_access_token(identity=str(self.user_id), additional_claims={"role":"admin"})
        client = self.app.test_client()
        response = client.get(f"/api/items/{self.item.id}/history/purchases?page=2&per_page=100", headers={"Authorization":f"Bearer {token}"})
        self.assertEqual(response.status_code, 200)
        body = response.get_json()
        self.assertEqual(len(body["data"]), 2)
        self.assertEqual(body["pagination"]["per_page"], 10)
        self.assertEqual(D(body["summary"]["quantity"]), D("120000"))

    def test_edit_with_current_price_snapshot(self):
        purchase = self.purchase(purchase_items=[self.line("3500", "4000", "2500")])
        PurchaseService.update_purchase(purchase["id"], {**test_uom.purchase_change_context(purchase["id"]), "purchase_items": [self.line("3600", "4100", "4000")]}, self.user_id)
        self.assertEqual(self.item.stock_quantity, D("10000"))
        self.assertEqual(self.item.sale_price, D("4100"))
        self.assertEqual(self.item.average_cost, D("3.6"))
        self.assert_balanced()

    def test_reversal_preserves_newer_manual_price(self):
        purchase = self.purchase(purchase_items=[self.line("3500", "4000", "2500")])
        change_price(self.item, "sale", "4300", "manual", self.user_id)
        db.session.commit()
        PurchaseService.delete_purchase(purchase["id"], self.user_id, test_uom.purchase_change_context(purchase["id"]))
        self.assertEqual(self.item.sale_price, D("4300"))

    def test_reference_only_item_has_no_cost_or_actual_purchase(self):
        details = pricing_details(self.item)
        self.assertFalse(details["cost_available"])
        self.assertIsNone(details["latest_purchase_price"])
        self.assertIsNone(details["gross_profit_display"])

    def test_draft_does_not_post(self):
        with self.assertRaises(ValueError):
            self.purchase(purchase_status="draft")
        self.assertEqual(self.item.stock_quantity, D("0"))
        self.assertEqual(PriceChange.query.count(), 0)

    def api_headers(self, role="admin"):
        return {"Authorization": "Bearer " + create_access_token(identity=str(self.user_id), additional_claims={"role": role})}

    def test_staff_item_endpoints_do_not_disclose_costs(self):
        self.purchase()
        client = self.app.test_client()
        headers = self.api_headers("staff")
        restricted = {"purchase_price", "average_cost", "inventory_value", "gross_profit_display", "average_cost_display", "latest_purchase_price", "initial_purchase_price"}
        for url in (f"/api/items/{self.item.id}", "/api/items?lookup=true", "/api/items"):
            body = client.get(url, headers=headers).get_json()
            rows = body["data"] if isinstance(body["data"], list) else [body["data"]]
            for row in rows:
                self.assertFalse(restricted.intersection(row))
                self.assertIn("sale_price", row)
                self.assertIn("stock_quantity", row)
            self.assertNotIn("inventory_value", body.get("summary", {}))
        for url in (f"/api/items/{self.item.id}/movements?lookup=true", f"/api/items/{self.item.id}/history/purchases", "/api/purchases"):
            self.assertEqual(client.get(url, headers=headers).status_code, 403)
        body = client.get(f"/api/items/{self.item.id}", headers=self.api_headers()).get_json()["data"]
        self.assertIn("average_cost", body)
        self.assertIn("purchase_price", body)

    def test_stock_window_balance_and_creators_on_second_page(self):
        for n in range(12):
            self.purchase(purchase_items=[self.line("1800", "2500", "2500")])
        client = self.app.test_client()
        body = client.get(f"/api/items/{self.item.id}/history/stock?page=2", headers=self.api_headers()).get_json()
        self.assertEqual(len(body["data"]), 2)
        self.assertEqual(D(body["data"][0]["balance"]), D("20000"))
        self.assertEqual(D(body["data"][1]["balance"]), D("10000"))
        body = client.get(f"/api/items/{self.item.id}/history/purchases", headers=self.api_headers()).get_json()
        self.assertEqual(body["data"][0]["created_by_id"], self.user_id)
        self.assertEqual(body["data"][0]["created_by_name"], "Test")

    def test_edit_preserves_newer_manual_purchase_default(self):
        purchase = self.purchase()
        change_price(self.item, "purchase", "2200", "manual", self.user_id)
        change_price(self.item, "sale", "3300", "manual", self.user_id)
        db.session.commit()
        PurchaseService.update_purchase(purchase["id"], {**test_uom.purchase_change_context(purchase["id"]), "purchase_items": [{"item_id":self.item.id,"quantity":"20","selected_unit":"kg","unit_cost":"1900"}]}, self.user_id)
        self.assertEqual(self.item.purchase_price, D("2200"))
        self.assertEqual(self.item.sale_price, D("3300"))

    def test_cancellation_retains_invoice_journals_and_is_not_repeated(self):
        from app.models import Purchase, JournalEntry
        purchase = self.purchase()
        original = JournalEntry.query.first().id
        PurchaseService.delete_purchase(purchase["id"], self.user_id, test_uom.purchase_change_context(purchase["id"]))
        saved = db.session.get(Purchase, purchase["id"])
        self.assertEqual(saved.purchase_status, "cancelled")
        self.assertEqual(len(saved.purchase_items), 1)
        self.assertIsNotNone(db.session.get(JournalEntry, original))
        self.assertIsNone(pricing_details(self.item)["latest_purchase_price"])
        self.assert_balanced()
        with self.assertRaises(ValueError):
            PurchaseService.delete_purchase(purchase["id"], self.user_id, test_uom.purchase_change_context(purchase["id"]))
        self.assertEqual(self.item.stock_quantity, D("0"))

    def test_cancelled_purchase_rejects_supplier_payment(self):
        from app.services.payment_service import PaymentService
        purchase = self.purchase()
        PurchaseService.delete_purchase(purchase["id"], self.user_id, test_uom.purchase_change_context(purchase["id"]))
        before = self.cash.current_balance
        with self.assertRaises(ValueError):
            PaymentService.create_supplier_payment({"supplier_id": self.supplier.id, "account_id": self.cash.id,
                "purchase_id": purchase["id"], "amount": "100", "payment_method": "cash"}, self.user_id)
        self.assertEqual(self.cash.current_balance, before)

    def test_live_preview_scenario_and_no_writes(self):
        from app.models import Purchase, StockMovement, JournalEntry
        self.purchase(purchase_items=[dict(self.line("700", "900", "2500"), quantity="20")])
        counts = [model.query.count() for model in (Purchase, StockMovement, JournalEntry, PriceChange)]
        row = self.line("500", "700", "900")
        result = PurchaseService.preview({"purchase_items": [row]})[0]
        self.assertEqual(D(result["average_cost"]).quantize(D("0.01")), D("633.33"))
        self.assertEqual(D(result["gross_profit"]).quantize(D("0.01")), D("66.67"))
        self.assertEqual(result["profit_status"], "profit")
        self.assertFalse(result["below_purchase_rate"])
        loss = PurchaseService.preview({"purchase_items": [{**row, "sale_price":"600"}]})[0]
        self.assertEqual(loss["profit_status"], "loss")
        self.assertEqual(D(loss["gross_profit"]).quantize(D("0.01")), D("-33.33"))
        self.assertEqual([model.query.count() for model in (Purchase, StockMovement, JournalEntry, PriceChange)], counts)
        self.assertEqual(self.item.stock_quantity, D("20000"))
        self.assertEqual(self.item.sale_price, D("900"))
        self.purchase(purchase_items=[row])
        self.assertEqual(self.item.stock_quantity, D("30000"))
        self.assertEqual(self.item.average_cost * D("1000"), D(result["average_cost"]))
        self.assertEqual((self.item.average_cost * self.item.stock_quantity).quantize(D("0.01")), D("19000"))
        self.assert_balanced()

    def test_preview_combined_sku_discounts_tax_and_uom_matches_posting(self):
        rows = [dict(self.line("500", "700", "2500"), quantity="10000", selected_unit="g"),
                dict(self.line("800", "700", "2500"), quantity="5000000", selected_unit="mg")]
        payload = {"purchase_items":rows, "discount_amount":"100", "tax_amount":"200"}
        preview = PurchaseService.preview(payload)
        self.assertEqual(preview[0]["average_cost"], preview[1]["average_cost"])
        self.assertTrue(preview[1]["below_purchase_rate"])
        self.purchase(**payload)
        self.assertEqual(self.item.average_cost * D("1000"), D(preview[0]["average_cost"]))
        self.assertEqual(self.item.stock_quantity, D("15000"))
        self.assert_balanced()

    def test_preview_break_even_first_purchase_increase_and_bad_costs(self):
        equal = PurchaseService.preview({"purchase_items":[self.line("700", "700", "2500")]})[0]
        self.assertEqual(equal["profit_status"], "break_even")
        self.assertEqual(D(equal["gross_profit"]), 0)
        self.purchase()
        increased = PurchaseService.preview({"purchase_items":[self.line("2400", "2500", "2500")]})[0]
        self.assertGreater(D(increased["average_cost"]), D("1800"))
        with self.assertRaises(ValueError):
            PurchaseService.preview({"purchase_items":[self.line("700", "700", "2500")], "discount_amount":"99999"})
        self.assertEqual(self.item.stock_quantity, D("50000"))

    def test_preview_endpoint_permissions(self):
        client = self.app.test_client()
        payload = {"purchase_items":[self.line("700", "700", "2500")]}
        self.assertEqual(client.post("/api/purchases/preview", json=payload, headers=self.api_headers("staff")).status_code, 403)
        response = client.post("/api/purchases/preview", json=payload, headers=self.api_headers())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["data"][0]["profit_status"], "break_even")

    def test_preview_unknown_legacy_cost_is_unavailable(self):
        self.item.stock_quantity = D("20000")
        db.session.commit()
        result = PurchaseService.preview({"purchase_items":[self.line("700", "900", "2500")]})[0]
        self.assertIsNone(result["average_cost"])
        self.assertIsNone(result["gross_profit"])
        self.assertEqual(result["profit_status"], "unavailable")

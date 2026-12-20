"""Opt-in purchase checks create and remove only a new disposable test schema."""
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal as D
import os
from threading import Barrier
import unittest

from app.models import db, Purchase, PurchaseAudit, JournalEntry, Item
from app.services.purchase_service import PurchaseService
import test_purchase_safety
import test_postgres_uom


@unittest.skipUnless(os.getenv("NUTSFLOW_TEST_POSTGRES") == "1", "Set NUTSFLOW_TEST_POSTGRES=1 for isolated PostgreSQL purchase checks")
class PostgresPurchaseSafetyTests(test_purchase_safety.PurchaseSafetyTests):
    @classmethod
    def setUpClass(cls):
        test_postgres_uom.PostgresCommerceTests.setUpClass.__func__(cls)

    @classmethod
    def tearDownClass(cls):
        test_postgres_uom.PostgresCommerceTests.tearDownClass.__func__(cls)

    def tearDown(self):
        super().tearDown()
        with self.app.app_context():db.engine.dispose()

    def race(self, operation):
        db.session.remove()
        barrier=Barrier(2)
        def run(index):
            with self.app.app_context():
                barrier.wait(timeout=10)
                try:return operation(index)
                except ValueError:return "rejected"
                finally:db.session.remove()
        with ThreadPoolExecutor(max_workers=2) as workers:return list(workers.map(run,range(2)))

    def test_concurrent_corrections_accept_only_one_revision(self):
        purchase=self.original();context=self.change_context(purchase["id"]);item_id=self.item.id;user_id=self.user_id
        def correct(index):
            PurchaseService.update_purchase(purchase["id"],{**context,"purchase_items":[dict(item_id=item_id,quantity=str(15+index),selected_unit="kg",unit_cost="700")]},user_id)
            return "corrected"
        self.assertCountEqual(self.race(correct),["corrected","rejected"])
        self.assertEqual(PurchaseAudit.query.count(),2);self.assertEqual(JournalEntry.query.count(),3)
        self.assertIn(db.session.get(Item,item_id).stock_quantity,(D("15000"),D("16000")))
        self.assert_balanced()

    def test_concurrent_cancel_posts_only_one_reversal(self):
        purchase=self.original();context=self.change_context(purchase["id"]);user_id=self.user_id
        def cancel(_):
            PurchaseService.cancel_purchase(purchase["id"],context,user_id)
            return "cancelled"
        self.assertCountEqual(self.race(cancel),["cancelled","rejected"])
        self.assertEqual(PurchaseAudit.query.count(),2);self.assertEqual(JournalEntry.query.count(),2)
        self.assert_balanced()

    def test_concurrent_duplicate_create_posts_only_once(self):
        payload=dict(supplier_id=self.supplier.id,purchase_items=[self.row()],request_key="concurrent-purchase-request")
        user_id=self.user_id
        results=self.race(lambda _:PurchaseService.create_purchase(payload,user_id)["id"])
        self.assertEqual(results[0],results[1]);self.assertEqual(Purchase.query.count(),1)
        self.assertEqual(PurchaseAudit.query.count(),1);self.assertEqual(JournalEntry.query.count(),1)
        self.assert_balanced()

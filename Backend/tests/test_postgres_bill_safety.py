"""Opt-in bill checks use a new disposable PostgreSQL schema, never public data."""
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal as D
import os
from threading import Barrier
import unittest

from app.models import db, Item, Sale, SaleAudit, JournalEntry
from app.services.sale_service import SaleService
import test_bill_safety
import test_postgres_uom


@unittest.skipUnless(os.getenv("NUTSFLOW_TEST_POSTGRES") == "1", "Set NUTSFLOW_TEST_POSTGRES=1 for isolated PostgreSQL bill checks")
class PostgresBillSafetyTests(test_bill_safety.BillSafetyTests):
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
        with ThreadPoolExecutor(max_workers=2) as workers:
            return list(workers.map(run,range(2)))

    def test_concurrent_edits_accept_only_one_revision(self):
        sale=self.original();context=self.change_context(sale["id"]);item_id=self.item.id;user_id=self.user_id
        def edit(index):
            quantity=3+index
            SaleService.update_sale(sale["id"],{**context,"paid_amount":str(quantity*900),"sale_items":[dict(item_id=item_id,quantity=str(quantity),selected_unit="kg",unit_price="900")]},user_id)
            return "corrected"
        self.assertCountEqual(self.race(edit),["corrected","rejected"])
        self.assertEqual(SaleAudit.query.count(),2);self.assertEqual(JournalEntry.query.count(),4)
        self.assertIn(db.session.get(Item,item_id).stock_quantity,(D("16000"),D("17000")))
        self.assert_balanced()

    def test_concurrent_cancellation_posts_only_one_reversal(self):
        sale=self.original();context=self.change_context(sale["id"]);user_id=self.user_id
        def cancel(_):
            SaleService.cancel_sale(sale["id"],context,user_id)
            return "cancelled"
        self.assertCountEqual(self.race(cancel),["cancelled","rejected"])
        self.assertEqual(SaleAudit.query.count(),2);self.assertEqual(JournalEntry.query.count(),3)
        self.assert_balanced()

    def test_concurrent_duplicate_create_posts_only_once(self):
        self.purchase();item_id=self.item.id;customer_id=self.customer.id;user_id=self.user_id
        payload=dict(request_key="concurrent-unique-bill",customer_id=customer_id,sale_items=[dict(item_id=item_id,quantity="1",selected_unit="kg")])
        results=self.race(lambda _:SaleService.create_sale(payload,user_id)["id"])
        self.assertEqual(results[0],results[1]);self.assertEqual(Sale.query.count(),1);self.assertEqual(SaleAudit.query.count(),1)
        self.assert_balanced()

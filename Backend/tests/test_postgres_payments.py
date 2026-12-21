"""Opt-in checks use only disposable schemas, never existing application tables."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date
import os
from threading import Barrier
import unittest
from app.models import db, Purchase, SupplierPayment, PaymentAllocation, Supplier, Customer, FinancialAccount, Item
from app.services.payment_service import PaymentService
import test_payment_allocation
import test_payment_migration
import test_postgres_uom


@unittest.skipUnless(os.getenv("NUTSFLOW_TEST_POSTGRES") == "1", "Requires isolated PostgreSQL checks")
class PostgresPaymentTests(test_payment_allocation.PaymentAllocationTests):
    @classmethod
    def setUpClass(cls): test_postgres_uom.PostgresCommerceTests.setUpClass.__func__(cls)

    @classmethod
    def tearDownClass(cls): test_postgres_uom.PostgresCommerceTests.tearDownClass.__func__(cls)

    def tearDown(self):
        super().tearDown()
        with self.app.app_context(): db.engine.dispose()

    def race(self, operation):
        ids = self.customer.id, self.supplier.id, self.cash.id, self.item.id
        db.session.remove()
        barrier=Barrier(2)
        def run(index):
            with self.app.app_context():
                barrier.wait(timeout=10)
                try: return operation(index)
                except ValueError: return "rejected"
                finally: db.session.remove()
        with ThreadPoolExecutor(max_workers=2) as workers: results = list(workers.map(run,range(2)))
        self.customer, self.supplier, self.cash, self.item = [db.session.get(model, id_) for model, id_ in zip((Customer, Supplier, FinancialAccount, Item), ids)]
        return results

    def payload(self, invoice, amount, key):
        return dict(request_key=key, supplier_id=self.supplier.id, account_id=self.cash.id,
            payment_date=date.today().isoformat(), amount=amount, allocations=[dict(invoice_id=invoice["id"],amount=amount)])

    def test_concurrent_duplicate_posts_once(self):
        invoice=self.purchase();payload=self.payload(invoice,"100","race-duplicate");user=self.user_id
        result=self.race(lambda _:PaymentService.create("supplier",payload,user))
        self.assertEqual(result[0]["id"],result[1]["id"])
        self.assertEqual(SupplierPayment.query.count(),1);self.assertEqual(PaymentAllocation.query.count(),1)
        self.assertEqual(db.session.get(Purchase,invoice["id"]).paid_amount,100);self.ledger("supplier")

    def test_concurrent_payments_cannot_overallocate(self):
        invoice=self.purchase();payloads=[self.payload(invoice,invoice["balance_due"],f"race-{i}") for i in range(2)];user=self.user_id
        result=self.race(lambda i:PaymentService.create("supplier",payloads[i],user))
        self.assertEqual(result.count("rejected"),1);self.assertEqual(SupplierPayment.query.count(),1)
        self.assertEqual(db.session.get(Purchase,invoice["id"]).balance_due,0);self.ledger("supplier")

    def test_concurrent_reversals_only_reverse_once(self):
        invoice=self.purchase();payment=self.pay("supplier","100",[dict(invoice_id=invoice["id"],amount="100")]);user=self.user_id
        result=self.race(lambda i:PaymentService.cancel("supplier",payment["id"],dict(request_key=f"reverse-{i}",reason="Correction"),user))
        self.assertEqual(result.count("rejected"),1)
        self.assertEqual(db.session.get(Purchase,invoice["id"]).paid_amount,0);self.ledger("supplier");self.assert_balanced()


@unittest.skipUnless(os.getenv("NUTSFLOW_TEST_POSTGRES") == "1", "Requires isolated PostgreSQL checks")
class PostgresPaymentMigrationTests(test_payment_migration.PaymentMigrationTests):
    @classmethod
    def setUpClass(cls): test_postgres_uom.PostgresCommerceTests.setUpClass.__func__(cls)

    @classmethod
    def tearDownClass(cls): test_postgres_uom.PostgresCommerceTests.tearDownClass.__func__(cls)

"""Opt-in PostgreSQL accounting tests in disposable, uniquely named schemas."""
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal as D
import os
from threading import Barrier
import unittest

from app.models import FinancialAccount, JournalEntry, db
from app.services.accounting_service import AccountingService
import test_accounting_foundation
import test_accounting_migration
import test_postgres_uom


@unittest.skipUnless(
    os.getenv("NUTSFLOW_TEST_POSTGRES") == "1",
    "Requires isolated PostgreSQL checks",
)
class PostgresAccountingTests(test_accounting_foundation.AccountingFoundationTests):
    @classmethod
    def setUpClass(cls):
        test_postgres_uom.PostgresCommerceTests.setUpClass.__func__(cls)

    @classmethod
    def tearDownClass(cls):
        test_postgres_uom.PostgresCommerceTests.tearDownClass.__func__(cls)

    def tearDown(self):
        super().tearDown()
        with self.app.app_context():
            db.engine.dispose()

    def race(self, operation):
        db.session.remove()
        barrier = Barrier(2)

        def run(index):
            with self.app.app_context():
                barrier.wait(timeout=10)
                try:
                    return operation(index)
                except ValueError:
                    return "rejected"
                finally:
                    db.session.remove()

        with ThreadPoolExecutor(max_workers=2) as workers:
            return list(workers.map(run, range(2)))

    def test_concurrent_transfers_cannot_overdraw_account(self):
        self.reconcile_cash_fixture()
        bank_a = self.create_bank("1010", "Race Bank A", "500.00")
        bank_b = self.create_bank("1020", "Race Bank B", "0.00")
        from_id, to_id, user_id = bank_a.id, bank_b.id, self.user_id

        results = self.race(
            lambda i: AccountingService.post_cash_bank_transfer(
                {
                    "request_key": f"race-transfer-{i}",
                    "from_account_id": from_id,
                    "to_account_id": to_id,
                    "amount": "400.00",
                },
                user_id,
            )
        )
        self.assertEqual(results.count("rejected"), 1)
        self.assertEqual(db.session.get(FinancialAccount, from_id).current_balance, D("100.00"))
        self.assertEqual(db.session.get(FinancialAccount, to_id).current_balance, D("400.00"))
        self.assertTrue(AccountingService.reconcile_ledger()["is_reconciled"])
        self.assert_balanced()

    def test_concurrent_duplicate_transfer_request_key_posts_once(self):
        self.reconcile_cash_fixture()
        bank = self.create_bank("1010", "Idempotent Bank", "0.00")
        from_id, to_id, user_id = self.cash.id, bank.id, self.user_id
        journals_before = JournalEntry.query.count()

        results = self.race(
            lambda _: AccountingService.post_cash_bank_transfer(
                {
                    "request_key": "same-transfer-race",
                    "from_account_id": from_id,
                    "to_account_id": to_id,
                    "amount": "250.00",
                },
                user_id,
            )
        )
        self.assertEqual(results[0]["id"], results[1]["id"])
        self.assertEqual(JournalEntry.query.count(), journals_before + 1)
        self.assertEqual(db.session.get(FinancialAccount, to_id).current_balance, D("250.00"))
        self.assertTrue(AccountingService.reconcile_ledger()["is_reconciled"])
        self.assert_balanced()


@unittest.skipUnless(
    os.getenv("NUTSFLOW_TEST_POSTGRES") == "1",
    "Requires isolated PostgreSQL checks",
)
class PostgresAccountingMigrationTests(test_accounting_migration.AccountingMigrationTests):
    @classmethod
    def setUpClass(cls):
        test_postgres_uom.PostgresCommerceTests.setUpClass.__func__(cls)

    @classmethod
    def tearDownClass(cls):
        test_postgres_uom.PostgresCommerceTests.tearDownClass.__func__(cls)

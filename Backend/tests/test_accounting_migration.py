from datetime import date, datetime
from decimal import Decimal as D
from pathlib import Path
import unittest

from flask_migrate import upgrade
from sqlalchemy import text

from app import create_app
from app.models import Customer, FinancialAccount, Supplier, db
from app.services.accounting_service import AccountingService
from app.services.payment_service import PaymentService
from test_uom import TestConfig


class AccountingMigrationTests(unittest.TestCase):
    config_class = TestConfig

    def test_upgrade_preserves_legacy_balances_without_inventing_opening_entries(self):
        app = create_app(self.config_class)
        directory = str(Path(__file__).resolve().parents[1] / "migrations")
        with app.app_context():
            if db.engine.dialect.name == "sqlite":
                with db.engine.connect() as connection:
                    connection.connection.driver_connection.create_function(
                        "now", 0, lambda: datetime.now().isoformat()
                    )

            upgrade(directory=directory, revision="9c407d8ea516")

            db.session.execute(
                text(
                    "INSERT INTO users (id, full_name, email, password_hash, role) "
                    "VALUES (1, 'Admin', 'acct-mig@test', 'unused', 'ADMIN')"
                )
            )
            db.session.execute(
                text(
                    "INSERT INTO chart_of_accounts (id, account_code, account_name, account_type) VALUES "
                    "(1, '1000', 'Cash', 'ASSET'), "
                    "(2, '1100', 'Accounts Receivable', 'ASSET'), "
                    "(3, '2000', 'Accounts Payable', 'LIABILITY'), "
                    "(4, '3000', 'Capital', 'EQUITY')"
                )
            )
            db.session.execute(
                text(
                    "INSERT INTO financial_accounts (id, account_name, account_type, chart_account_id, opening_balance, current_balance) "
                    "VALUES (1, 'Cash', 'CASH', 1, 5000.00, 4500.00)"
                )
            )
            db.session.execute(
                text(
                    "INSERT INTO customers (id, full_name, opening_balance) "
                    "VALUES (1, 'Legacy Customer', 750.00)"
                )
            )
            db.session.execute(
                text(
                    "INSERT INTO suppliers (id, supplier_name, opening_balance) "
                    "VALUES (1, 'Legacy Supplier', 1200.00)"
                )
            )
            db.session.commit()

            upgrade(directory=directory)

            customer = db.session.get(Customer, 1)
            supplier = db.session.get(Supplier, 1)
            cash = db.session.get(FinancialAccount, 1)

            # Historical values preserved without fabrication.
            self.assertEqual(customer.opening_balance, D("750.00"))
            self.assertEqual(customer.current_balance, D("750.00"))
            self.assertTrue(customer.legacy_balance_migrated)
            self.assertIsNone(customer.opening_journal_id)

            self.assertEqual(supplier.opening_balance, D("1200.00"))
            self.assertEqual(supplier.current_balance, D("1200.00"))
            self.assertTrue(supplier.legacy_balance_migrated)
            self.assertIsNone(supplier.opening_journal_id)

            self.assertEqual(cash.opening_balance, D("5000.00"))
            self.assertEqual(cash.current_balance, D("4500.00"))
            self.assertIsNone(cash.opening_journal_id)

            # Future payment updates current_balance WITHOUT overwriting historical opening_balance!
            PaymentService.create(
                "customer",
                {
                    "request_key": "post-mig-cust-pay",
                    "customer_id": 1,
                    "account_id": 1,
                    "payment_date": date.today().isoformat(),
                    "amount": "250.00",
                    "allow_advance": True,
                },
                1,
            )
            db.session.expire_all()
            customer = db.session.get(Customer, 1)
            self.assertEqual(customer.opening_balance, D("750.00"))
            self.assertEqual(customer.current_balance, D("500.00"))

            # Discrepancy report flags legacy unverified balances without altering records.
            report = AccountingService.reconcile_ledger()
            self.assertFalse(report["is_reconciled"])
            types = {d["type"] for d in report["discrepancies"]}
            self.assertIn("legacy_customer_opening_unverified", types)
            self.assertIn("legacy_supplier_opening_unverified", types)
            self.assertIn("unposted_financial_opening_balance", types)

            db.session.remove()
            db.engine.dispose()


if __name__ == "__main__":
    unittest.main()

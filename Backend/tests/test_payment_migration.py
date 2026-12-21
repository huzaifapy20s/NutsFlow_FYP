from pathlib import Path
from datetime import datetime
import unittest
from flask_migrate import upgrade
from sqlalchemy import text
from app import create_app
from app.models import db
from test_uom import TestConfig


class PaymentMigrationTests(unittest.TestCase):
    config_class = TestConfig
    def test_upgrade_preserves_legacy_payment_without_allocating_invoices(self):
        app=create_app(self.config_class)
        directory=str(Path(__file__).resolve().parents[1]/"migrations")
        with app.app_context():
            # The initial PostgreSQL-oriented revision uses now() in defaults.
            if db.engine.dialect.name == "sqlite":
                with db.engine.connect() as connection:
                    connection.connection.driver_connection.create_function("now", 0, lambda: datetime.now().isoformat())
            upgrade(directory=directory,revision="8b3f6c7d9405")
            db.session.execute(text("INSERT INTO users (id, full_name, email, password_hash, role) VALUES (1,'Admin','migration@test','unused','ADMIN')"))
            db.session.execute(text("INSERT INTO suppliers (id,supplier_name,opening_balance) VALUES (1,'Supplier',400)"))
            db.session.execute(text("INSERT INTO chart_of_accounts (id,account_code,account_name,account_type) VALUES (1,'1000','Cash','ASSET')"))
            db.session.execute(text("INSERT INTO financial_accounts (id,account_name,account_type,chart_account_id,opening_balance,current_balance) VALUES (1,'Cash','CASH',1,1000,900)"))
            db.session.execute(text("INSERT INTO purchases (id,supplier_id,total_amount,paid_amount,balance_due,payment_status,purchase_status,created_by_id) VALUES (1,1,500,0,500,'UNPAID','COMPLETED',1)"))
            db.session.execute(text("INSERT INTO supplier_payments (id,supplier_id,account_id,amount,payment_method,created_by_id) VALUES (1,1,1,100,'CASH',1)"))
            db.session.commit()
            before=[tuple(row) for row in db.session.execute(text("SELECT total_amount,paid_amount,balance_due,payment_status FROM purchases"))]
            upgrade(directory=directory)
            self.assertEqual(before,[tuple(row) for row in db.session.execute(text("SELECT total_amount,paid_amount,balance_due,payment_status FROM purchases"))])
            self.assertEqual(db.session.execute(text("SELECT source_journal_id FROM supplier_payments")).scalar(),None)
            self.assertEqual(db.session.execute(text("SELECT COUNT(*) FROM payment_allocations")).scalar(),0)
            self.assertEqual(db.session.execute(text("SELECT current_balance FROM financial_accounts")).scalar(),900)
            self.assertEqual(db.session.execute(text("SELECT opening_balance FROM suppliers")).scalar(),400)
            db.session.remove();db.engine.dispose()

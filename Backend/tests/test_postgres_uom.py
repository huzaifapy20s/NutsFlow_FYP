"""Opt-in PostgreSQL tests in disposable, uniquely named schemas.

NUTSFLOW_TEST_POSTGRES=1 uses the configured connection but never its public
tables. Each schema is created here and removed in finally/tearDownClass.
"""
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal as D
import os
from pathlib import Path
from threading import Barrier
import unittest
from uuid import uuid4

from flask_migrate import upgrade
from sqlalchemy import create_engine, text

from app import create_app
from app.config import Config
from app.models import db, Item, Sale
from app.services.sale_service import SaleService
import test_uom
from test_uom import TestConfig


@unittest.skipUnless(os.getenv("NUTSFLOW_TEST_POSTGRES") == "1", "Set NUTSFLOW_TEST_POSTGRES=1 for isolated PostgreSQL checks")
class PostgresCommerceTests(test_uom.CommerceTests):
    @classmethod
    def setUpClass(cls):
        cls.schema = "uom_test_" + uuid4().hex
        cls.admin_engine = create_engine(Config.SQLALCHEMY_DATABASE_URI)
        with cls.admin_engine.begin() as connection:
            connection.execute(text(f'CREATE SCHEMA "{cls.schema}"'))
        class PostgresConfig(TestConfig):
            SQLALCHEMY_DATABASE_URI = Config.SQLALCHEMY_DATABASE_URI
            SQLALCHEMY_ENGINE_OPTIONS = {"connect_args": {"options": f"-csearch_path={cls.schema}"}}
        cls.config_class = PostgresConfig

    @classmethod
    def tearDownClass(cls):
        with cls.admin_engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{cls.schema}" CASCADE'))
        cls.admin_engine.dispose()

    def tearDown(self):
        super().tearDown()
        # Release the per-test connection pool before schema cleanup.
        with self.app.app_context():
            db.engine.dispose()

    def test_concurrent_sales_cannot_oversell(self):
        self.purchase()
        item_id, customer_id, user_id = self.item.id, self.customer.id, self.user_id
        barrier = Barrier(2)
        def sell():
            with self.app.app_context():
                barrier.wait(timeout=10)
                try:
                    SaleService.create_sale({"customer_id": customer_id,
                        "sale_items": [{"item_id": item_id, "quantity": "30", "selected_unit": "kg"}]}, user_id)
                    return "sold"
                except ValueError:
                    return "rejected"
                finally:
                    db.session.remove()
        with ThreadPoolExecutor(max_workers=2) as workers:
            results = list(workers.map(lambda _: sell(), range(2)))
        self.assertCountEqual(results, ["sold", "rejected"])
        db.session.expire_all()
        self.assertEqual(db.session.get(Item, item_id).stock_quantity, D("20000"))
        self.assertEqual(Sale.query.count(), 1)
        self.assert_balanced()

    def test_migration_preserves_legacy_records_and_valuation(self):
        # setUp already populated the new model schema: use another schema for
        # a genuine initial-revision -> UOM upgrade of legacy data.
        schema = "uom_migrate_" + uuid4().hex
        with self.admin_engine.begin() as connection:
            connection.execute(text(f'CREATE SCHEMA "{schema}"'))
        class MigrationConfig(TestConfig):
            SQLALCHEMY_DATABASE_URI = Config.SQLALCHEMY_DATABASE_URI
            SQLALCHEMY_ENGINE_OPTIONS = {"connect_args": {"options": f"-csearch_path={schema}"}}
        app = create_app(MigrationConfig)
        directory = str(Path(__file__).resolve().parents[1] / "migrations")
        try:
            with app.app_context():
                upgrade(directory=directory, revision="196aba981137")
                db.session.execute(text("INSERT INTO users (id, full_name, email, password_hash, role) VALUES (1, 'Test', 'migration@example.test', 'unused', 'ADMIN')"))
                db.session.execute(text("INSERT INTO suppliers (id, supplier_name) VALUES (1, 'Supplier')"))
                db.session.execute(text("INSERT INTO items (id, item_name, sku, unit, stock_quantity, average_cost, sale_price, low_stock_threshold) VALUES (1, 'Almonds', 'LEGACY', 'kg', 50, 1800, 2500, 5), (2, 'Box', 'BOX', 'box', 10, 100, 150, 2)"))
                db.session.execute(text("INSERT INTO purchases (id, supplier_id, payment_status, purchase_status, created_by_id) VALUES (1, 1, 'UNPAID', 'COMPLETED', 1)"))
                db.session.execute(text("INSERT INTO purchase_items (purchase_id, item_id, quantity, unit_cost, line_total) VALUES (1, 1, 50, 1800, 90000)"))
                db.session.execute(text("INSERT INTO sales (id, invoice_number, payment_status, sale_status, created_by_id) VALUES (1, 'LEGACY-1', 'UNPAID', 'COMPLETED', 1)"))
                db.session.execute(text("INSERT INTO sale_items (sale_id, item_id, quantity, unit_price, unit_cost_snapshot, line_total) VALUES (1, 1, 0.25, 2500, 1800, 625)"))
                db.session.execute(text("INSERT INTO stock_movements (item_id, movement_type, reference_type, reference_id, quantity, unit_cost, created_by_id) VALUES (1, 'PURCHASE', 'PURCHASE', 1, 50, 1800, 1)"))
                db.session.commit()
                upgrade(directory=directory)
                item = db.session.get(Item, 1)
                self.assertEqual(item.stock_quantity, D("50000"))
                self.assertEqual(item.average_cost, D("1.8"))
                self.assertEqual(item.stock_quantity * item.average_cost, D("90000"))
                self.assertEqual(item.low_stock_threshold, D("5000"))
                self.assertEqual(item.sale_price, D("2500"))
                self.assertEqual(db.session.get(Item, 2).stock_quantity, D("10"))
                sale = SaleService.serialize_sale(db.session.get(Sale, 1))["sale_items"][0]
                self.assertEqual(D(sale["quantity"]), D("0.25"))
                self.assertEqual(D(sale["base_quantity"]), D("250"))
                self.assertEqual(sale["pricing_unit"], "kg")
                self.assertEqual(D(sale["line_total"]), D("625"))
                self.assertEqual(db.session.execute(text("SELECT count(*) FROM purchase_items")).scalar(), 1)
                self.assertEqual(db.session.execute(text("SELECT count(*) FROM stock_movements")).scalar(), 1)
                db.session.remove()
                db.engine.dispose()
        finally:
            with self.admin_engine.begin() as connection:
                connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))

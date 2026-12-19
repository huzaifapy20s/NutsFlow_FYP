from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
import os
from pathlib import Path
from threading import Barrier
import unittest
from uuid import uuid4

from flask_migrate import upgrade
from sqlalchemy import create_engine, text

from app import create_app
from app.config import Config
from app.models import db, Item, ParentProduct, Sale
from app.api.item_routes import _create_item
import test_variants
from test_uom import TestConfig


@unittest.skipUnless(os.getenv("NUTSFLOW_TEST_POSTGRES") == "1", "Set NUTSFLOW_TEST_POSTGRES=1 for isolated PostgreSQL variant tests")
class PostgresVariantTests(test_variants.VariantTests):
    @classmethod
    def setUpClass(cls):
        cls.schema = "variant_test_" + uuid4().hex
        cls.engine = create_engine(Config.SQLALCHEMY_DATABASE_URI)
        with cls.engine.begin() as connection: connection.execute(text(f'CREATE SCHEMA "{cls.schema}"'))
        class PostgresConfig(TestConfig):
            SQLALCHEMY_DATABASE_URI = Config.SQLALCHEMY_DATABASE_URI
            SQLALCHEMY_ENGINE_OPTIONS = {"connect_args": {"options": f"-csearch_path={cls.schema}"}}
        cls.config_class = PostgresConfig

    @classmethod
    def tearDownClass(cls):
        with cls.engine.begin() as connection: connection.execute(text(f'DROP SCHEMA "{cls.schema}" CASCADE'))
        cls.engine.dispose()

    def tearDown(self):
        super().tearDown()
        with self.app.app_context(): db.engine.dispose()

    def test_concurrent_creation_cannot_duplicate_identity_or_sku(self):
        user_id = self.user_id
        payload = {"parent_product_id": self.parent["id"], "variety_id": self.variety["id"], "grade_id": self.standard["id"]}
        barrier = Barrier(2)
        def create(processing):
            with self.app.app_context():
                barrier.wait(timeout=10)
                try:
                    response, _ = _create_item({**payload, "processing": processing}, user_id)
                    return response.get_json()["data"]["sku"]
                except ValueError: return "duplicate"
                finally: db.session.remove()
        with ThreadPoolExecutor(max_workers=2) as workers:
            same = list(workers.map(create, ["Raw", "Raw"]))
        self.assertEqual(same.count("duplicate"), 1)
        with ThreadPoolExecutor(max_workers=2) as workers:
            different = list(workers.map(create, ["Salted", "Unsalted"]))
        self.assertEqual(len(set(different)), 2)
        self.assertNotIn("duplicate", different)
        self.assertEqual(Item.query.filter_by(parent_product_id=self.parent["id"]).count(), 3)

    def test_variant_migration_preserves_ids_skus_stock_uom_and_financial_history(self):
        schema = "variant_migrate_" + uuid4().hex
        with self.engine.begin() as connection: connection.execute(text(f'CREATE SCHEMA "{schema}"'))
        class MigrationConfig(TestConfig):
            SQLALCHEMY_DATABASE_URI = Config.SQLALCHEMY_DATABASE_URI
            SQLALCHEMY_ENGINE_OPTIONS = {"connect_args": {"options": f"-csearch_path={schema}"}}
        app = create_app(MigrationConfig)
        directory = str(Path(__file__).resolve().parents[1] / "migrations")
        try:
            with app.app_context():
                upgrade(directory=directory, revision="2b7f0c9d8e10")
                db.session.execute(text("INSERT INTO users (id, full_name, email, password_hash, role) VALUES (1, 'Test', 'variants@example.test', 'unused', 'ADMIN')"))
                db.session.execute(text("""INSERT INTO items (id,item_name,sku,category,unit,stock_quantity,average_cost,sale_price,low_stock_threshold,default_purchase_unit,default_selling_unit,sale_pricing_unit,purchase_pricing_unit,purchase_price,weight_precision,allowed_purchase_units,allowed_selling_units)
                  VALUES (10,'Legacy Almonds','EXISTING-SKU','Dry Fruits','g',50000,1.8,2500,1000,'kg','kg','kg','kg',1800,0.001,'["kg","g","mg"]','["kg","g","mg"]'),
                         (11,'Legacy Almonds','OTHER-SKU','Dry Fruits','g',10000,2,3000,500,'kg','g','kg','kg',2000,0.01,'["kg","g"]','["kg","g"]')"""))
                db.session.execute(text("INSERT INTO sales (id, invoice_number, payment_status, sale_status, created_by_id,subtotal,total_amount,paid_amount,balance_due) VALUES (1,'OLD-SALE','UNPAID','COMPLETED',1,300,300,0,300)"))
                db.session.execute(text("""INSERT INTO sale_items (sale_id,item_id,quantity,unit_price,unit_cost_snapshot,line_total,entered_quantity,actual_measured_quantity,selected_unit,base_unit,conversion_factor,pricing_unit,selling_mode)
                  VALUES (1,10,120,2500,1.8,300,120,120,'g','g',1,'kg','amount')"""))
                db.session.commit()
                before = db.session.execute(text("SELECT id,sku,stock_quantity,average_cost,unit,default_selling_unit,allowed_selling_units::text FROM items ORDER BY id")).all()
                old_sale = db.session.execute(text("SELECT id,total_amount,balance_due FROM sales")).all()
                db.session.remove()
                upgrade(directory=directory)
                self.assertEqual(before, db.session.execute(text("SELECT id,sku,stock_quantity,average_cost,unit,default_selling_unit,allowed_selling_units::text FROM items ORDER BY id")).all())
                self.assertEqual(old_sale, db.session.execute(text("SELECT id,total_amount,balance_due FROM sales")).all())
                first, second = db.session.get(Item, 10), db.session.get(Item, 11)
                self.assertNotEqual(first.parent_product_id, second.parent_product_id)
                self.assertIsNone(first.variety_id)
                self.assertIsNone(first.grade_id)
                self.assertEqual(ParentProduct.query.count(), 2)
                line = db.session.get(Sale, 1).sale_items[0]
                self.assertEqual(line.item_name_snapshot, "Legacy Almonds")
                self.assertEqual(line.sku_snapshot, "EXISTING-SKU")
                self.assertEqual(line.quantity, Decimal("120"))
                db.session.remove(); db.engine.dispose()
        finally:
            with self.engine.begin() as connection: connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))

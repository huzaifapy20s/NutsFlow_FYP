import os
import unittest
from sqlalchemy import create_engine, text
from uuid import uuid4

from app.config import Config
from app.models import db
import test_pagination
from test_uom import TestConfig


@unittest.skipUnless(os.getenv("NUTSFLOW_TEST_POSTGRES") == "1", "Set NUTSFLOW_TEST_POSTGRES=1 for isolated PostgreSQL pagination tests")
class PostgresPaginationTests(test_pagination.PaginationTests):
    @classmethod
    def setUpClass(cls):
        cls.schema = "pagination_test_" + uuid4().hex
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

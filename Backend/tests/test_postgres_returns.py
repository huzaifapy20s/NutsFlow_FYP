import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from app.models import db,ReturnDocument
from app.services.return_service import ReturnService
import test_returns
import test_postgres_uom

@unittest.skipUnless(os.getenv("NUTSFLOW_TEST_POSTGRES")=="1","Opt-in disposable PostgreSQL return checks")
class PostgresReturns(test_returns.ReturnTests):
    @classmethod
    def setUpClass(cls):test_postgres_uom.PostgresCommerceTests.setUpClass.__func__(cls)
    @classmethod
    def tearDownClass(cls):test_postgres_uom.PostgresCommerceTests.tearDownClass.__func__(cls)
    def tearDown(self):
        super().tearDown()
        with self.app.app_context():db.engine.dispose()
    def race(self,duplicate=False):
        sale=self.setup_invoice("sales");payload=self.payload(sale,"sales","5");user=self.user_id;db.session.remove();barrier=Barrier(2)
        def run(index):
            with self.app.app_context():
                barrier.wait(timeout=10)
                try:return ReturnService.create("sales",sale["id"],{**payload,"request_key":"duplicate" if duplicate else f"return-{index}"},user)["id"]
                except ValueError:return "blocked"
                finally:db.session.remove()
        with ThreadPoolExecutor(max_workers=2) as pool:result=list(pool.map(run,range(2)))
        self.assertEqual(ReturnDocument.query.count(),1);self.assert_balanced();return result
    def test_concurrent_overreturn(self):self.assertEqual(self.race().count("blocked"),1)
    def test_concurrent_duplicate_request(self):
        result=self.race(True);self.assertEqual(result[0],result[1])

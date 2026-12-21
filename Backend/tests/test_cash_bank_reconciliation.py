from datetime import date, datetime, timedelta, timezone
from decimal import Decimal as D
import os
import unittest
from flask_jwt_extended import create_access_token
from app.models import db, ChartOfAccount, JournalEntry, JournalEntryLine, FinancialAccount, ReferenceType
from app.services.accounting_service import AccountingService as Accounting
from app.services.financial_report_service import FinancialReportService as Reports
import test_uom
import test_postgres_uom


class CashBankReconciliationTests(unittest.TestCase):
    def test_add_money_api_posts_800000_and_retry_does_not_duplicate(self):
        self.cash.opening_balance=D("69280");self.cash.current_balance=D("69280");db.session.commit()
        Accounting.post_opening_balance(dict(entity_type="financial_account",entity_id=self.cash.id,amount="69280",confirm_legacy_unposted=True),self.user_id)
        client=self.app.test_client()
        payload=dict(request_key="add-money-800000",account_id=self.cash.id,amount="800000",entry_date=date.today().isoformat(),description="Owner capital added to Cash / Bank")
        first=client.post("/api/accounts/owner-investment",headers=self.headers(),json=payload)
        self.assertEqual(first.status_code,201,first.get_json())
        self.assertEqual(self.cash.current_balance,D("869280"))
        self.assertEqual(Accounting.chart_account_net_balance(self.cash.chart_account_id),D("869280"))
        count=JournalEntry.query.count()
        retry=client.post("/api/accounts/owner-investment",headers=self.headers(),json=payload)
        self.assertEqual(retry.status_code,201,retry.get_json())
        self.assertEqual(JournalEntry.query.count(),count)
        self.assertEqual(self.cash.current_balance,D("869280"))

    config_class = test_uom.TestConfig
    setUp = test_uom.CommerceTests.setUp
    tearDown = test_uom.CommerceTests.tearDown

    def headers(self):
        return {"Authorization":"Bearer "+create_access_token(identity=str(self.user_id),additional_claims={"role":"admin"})}

    def post(self, amount, day):
        equity=ChartOfAccount.query.filter_by(account_code="3000").one()
        journal=Accounting.create_journal_entry(entry_date=day,reference_type=ReferenceType.MANUAL,reference_id=self.cash.id,
            description="Cash movement",created_by_id=self.user_id,lines=[dict(account_id=self.cash.chart_account_id,debit_amount=D(amount),credit_amount=0),dict(account_id=equity.id,debit_amount=0,credit_amount=D(amount))])
        db.session.commit();return journal

    def test_unposted_opening_is_not_synthetic_cash_and_all_reports_use_gl(self):
        self.post("9300",date.today())
        before=self.cash.current_balance;count=JournalEntry.query.count()
        expected,gl,unposted=Accounting.financial_account_ledger_balance(self.cash)
        self.assertEqual(expected,D("9300"));self.assertEqual(gl,expected);self.assertTrue(unposted)
        client=self.app.test_client()
        for url in ("/api/accounts/financial-accounts", "/api/accounts/financial-accounts?lookup=true"):
            row=client.get(url,headers=self.headers()).get_json()["data"][0]
            self.assertEqual(D(row["current_balance"]),gl)
            self.assertEqual(D(row["stored_current_balance"]),before)
        summary=client.get("/api/accounts/summary",headers=self.headers()).get_json()["data"]
        dashboard=client.get("/api/dashboard/summary",headers=self.headers()).get_json()["data"]
        self.assertEqual(D(summary["cash_balance"]),gl);self.assertEqual(D(dashboard["cash_balance"]),gl)
        self.assertEqual(D(Reports.balance_sheet()["assets"]["cash_and_bank"]),gl)
        tb=Reports.trial_balance()
        row=next(r for r in tb["rows"] if r["account_code"]=="1000")
        self.assertEqual(D(row["closing_debit"])-D(row["closing_credit"]),gl)
        self.assertEqual(self.cash.current_balance,before);self.assertEqual(JournalEntry.query.count(),count)

    def test_gl_entry_date_order_precedes_creation_and_display_pagination(self):
        today=date.today()
        for i in range(12):self.post("10",today-timedelta(days=11-i))
        first=JournalEntry.query.order_by(JournalEntry.id).first()
        first.created_at=datetime.now(timezone.utc)+timedelta(days=1);db.session.commit()
        client=self.app.test_client();url=f"/api/accounts/general-ledger/{self.cash.chart_account_id}"
        data=client.get(url+"?per_page=100",headers=self.headers()).get_json()
        self.assertEqual(len(data["data"]["ledger_entries"]),10)
        self.assertEqual(D(data["data"]["closing_balance"]),120)
        self.assertEqual(D(data["data"]["ledger_entries"][0]["balance"]),120)
        data=client.get(url+"?page=2",headers=self.headers()).get_json()["data"]
        self.assertEqual([D(r["balance"]) for r in data["ledger_entries"]],[20,10])
        searched=client.get(url+"?search=Cash",headers=self.headers()).get_json()["data"]
        self.assertEqual(D(searched["closing_balance"]),120)

    def test_future_account_opening_posts_once_and_missing_link_cannot_duplicate(self):
        client=self.app.test_client()
        result=client.post("/api/accounts/financial-accounts",headers=self.headers(),json=dict(account_name="New Bank",account_type="bank",opening_balance="100000",auto_create_chart_account=True))
        self.assertEqual(result.status_code,201,result.get_json())
        bank=db.session.get(FinancialAccount,result.get_json()["data"]["id"])
        self.assertIsNotNone(bank.opening_journal_id)
        self.assertEqual(Accounting.chart_account_net_balance(bank.chart_account_id),D("100000"))
        count=JournalEntry.query.count();bank.opening_journal_id=None;db.session.commit()
        with self.assertRaisesRegex(ValueError,"link is missing"):
            Accounting.post_opening_balance(dict(entity_type="financial_account",entity_id=bank.id,amount="100000",confirm_legacy_unposted=True),self.user_id)
        self.assertEqual(JournalEntry.query.count(),count)

    def test_multi_account_date_range_seeds_each_running_balance(self):
        self.post("100",date.today()-timedelta(days=2));self.post("20",date.today())
        rows,summary=Reports.general_ledger_report({"date_from":date.today().isoformat()})
        row=next(r for r in rows if r["account_id"]==self.cash.chart_account_id)
        self.assertEqual(D(row["running_balance"]),120)


@unittest.skipUnless(os.getenv("NUTSFLOW_TEST_POSTGRES") == "1", "Opt-in disposable PostgreSQL schemas")
class PostgresCashBankReconciliationTests(CashBankReconciliationTests):
    @classmethod
    def setUpClass(cls):
        test_postgres_uom.PostgresCommerceTests.setUpClass.__func__(cls)

    @classmethod
    def tearDownClass(cls):
        test_postgres_uom.PostgresCommerceTests.tearDownClass.__func__(cls)

    def tearDown(self):
        super().tearDown()
        with self.app.app_context(): db.engine.dispose()

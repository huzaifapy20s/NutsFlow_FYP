import unittest
from datetime import date
from decimal import Decimal as D
from unittest.mock import patch
from flask_jwt_extended import create_access_token
import test_uom
from app.models import db, Expense, ExpenseAudit, JournalEntry, FinancialAccount, FinancialAccountType, ChartOfAccount, ChartAccountType
from app.services.expense_service import ExpenseService
from app.services.report_service import ReportService
from app.services.accounting_service import AccountingService


class ExpenseTests(unittest.TestCase):
    config_class = test_uom.TestConfig
    setUp = test_uom.CommerceTests.setUp
    tearDown = test_uom.CommerceTests.tearDown
    assert_balanced = test_uom.CommerceTests.assert_balanced

    def payload(self, **changes):
        return dict(expense_date=date.today().isoformat(), expense_category_account_id=ChartOfAccount.query.filter_by(account_code="6000").one().id,
                    paid_from_account_id=self.cash.id, amount="5000", description="Electricity", **changes)

    def create(self):
        return ExpenseService.create_expense(self.payload(), self.user_id)

    def edit(self, record, **changes):
        return ExpenseService.update_expense(record["id"], {"expected_updated_at":record["updated_at"], "expected_revision":record["revision"], **changes}, self.user_id)

    def test_create_metadata_edit_and_idempotency(self):
        payload = {**self.payload(), "request_key":"test-request-unique"}
        first = ExpenseService.create_expense(payload,self.user_id)
        again = ExpenseService.create_expense(payload,self.user_id)
        self.assertEqual(first["id"],again["id"])
        self.assertEqual(JournalEntry.query.count(),1)
        self.assertEqual(self.cash.current_balance,D("995000"))
        edited = self.edit(first, description="Electricity bill corrected", notes="Shop")
        self.assertEqual(JournalEntry.query.count(),1)
        self.assertEqual(ExpenseAudit.query.count(),2)
        self.assertEqual(edited["notes"],"Shop")
        self.assert_balanced()

    def test_repeated_financial_edits_and_cancel_cash_bank(self):
        first = self.create()
        original = JournalEntry.query.first().id
        second = self.edit(first,amount="3000")
        self.assertEqual(self.cash.current_balance,D("997000"))
        self.assertEqual(JournalEntry.query.count(),3)
        self.assertIsNotNone(db.session.get(JournalEntry,original))
        chart = ChartOfAccount(account_code="1010", account_name="Bank", account_type=ChartAccountType.ASSET, is_active=True)
        db.session.add(chart);db.session.flush()
        bank = FinancialAccount(account_name="Bank",account_type=FinancialAccountType.BANK,
            chart_account_id=chart.id,current_balance=D("10000"),opening_balance=D("10000"))
        db.session.add(bank);db.session.commit()
        third = self.edit(second,amount="1000",paid_from_account_id=bank.id)
        self.assertEqual(self.cash.current_balance,D("1000000"))
        self.assertEqual(bank.current_balance,D("9000"))
        self.assertEqual(JournalEntry.query.count(),5)
        ExpenseService.cancel_expense(third["id"],{"reason":"Duplicate expense"},self.user_id)
        self.assertEqual(bank.current_balance,D("10000"))
        self.assertEqual(JournalEntry.query.count(),6)
        self.assertEqual(Expense.query.count(),1)
        self.assertEqual(D(ReportService.get_profit_loss_report()["total_expenses"]),D("0"))
        self.assertEqual(ExpenseAudit.query.count(),4)
        self.assert_balanced()
        with self.assertRaises(ValueError):ExpenseService.cancel_expense(third["id"],{"reason":"Duplicate expense"},self.user_id)
        with self.assertRaises(ValueError):self.edit(third,amount="900")
        self.assertEqual(JournalEntry.query.count(),6)

    def test_cancellation_reason_and_accounting_failure_roll_back(self):
        expense = self.create()
        with self.assertRaises(ValueError):ExpenseService.cancel_expense(expense["id"],{"reason":"Other"},self.user_id)
        with patch.object(AccountingService,"create_journal_entry",side_effect=ValueError("Accounting unavailable")):
            with self.assertRaises(ValueError):ExpenseService.cancel_expense(expense["id"],{"reason":"Wrong expense entry"},self.user_id)
            with self.assertRaises(ValueError):self.edit(expense,amount="3000")
        self.assertEqual(db.session.get(Expense,expense["id"]).status,"posted")
        self.assertEqual(self.cash.current_balance,D("995000"))
        self.assertEqual(ExpenseAudit.query.count(),1)
        self.assertEqual(JournalEntry.query.count(),1)

    def test_history_permissions_pagination_and_active_totals(self):
        expense = self.create()
        client=self.app.test_client()
        headers=lambda role:{"Authorization":"Bearer "+create_access_token(identity=str(self.user_id),additional_claims={"role":role})}
        admin=headers("admin");staff=headers("staff")
        for _ in range(11):expense=self.edit(expense,notes=str(_))
        for method,url,body in (("put",f"/api/expenses/{expense['id']}",{"amount":"1"}), ("post",f"/api/expenses/{expense['id']}/cancel",{"reason":"Duplicate expense"})):
            self.assertEqual(getattr(client,method)(url,json=body,headers=staff).status_code,403)
        detail=client.get(f"/api/expenses/{expense['id']}",headers=admin)
        self.assertEqual(detail.status_code,200)
        history=client.get(f"/api/expenses/{expense['id']}/history?page=2&per_page=100",headers=admin).get_json()
        self.assertEqual(history["pagination"]["per_page"],10)
        self.assertEqual(len(history["data"]),2)
        self.assertEqual(history["pagination"]["total_records"],12)
        self.assertEqual(client.post(f"/api/expenses/{expense['id']}/cancel",json={"reason":"Duplicate expense"},headers=admin).status_code,200)
        listing=client.get("/api/expenses?status=cancelled",headers=admin).get_json()
        self.assertEqual(listing["pagination"]["total_records"],1)
        self.assertEqual(D(listing["summary"]["total_amount"]),D("0"))

    def test_reversal_uses_today_and_preserves_original_period(self):
        from datetime import timedelta
        yesterday=date.today()-timedelta(days=1)
        expense=ExpenseService.create_expense({**self.payload(),"expense_date":yesterday.isoformat()},self.user_id)
        ExpenseService.cancel_expense(expense["id"],{"reason":"Payment cancelled"},self.user_id)
        self.assertEqual(D(ReportService.get_profit_loss_report(yesterday,yesterday)["total_expenses"]),D("5000"))
        self.assertEqual(D(ReportService.get_profit_loss_report(date.today(),date.today())["total_expenses"]),D("-5000"))

    def test_failed_corrected_posting_rolls_back_refund_and_reversal(self):
        record=self.create()
        with patch.object(AccountingService,"create_expense_entry",side_effect=ValueError("Failed posting")):
            with self.assertRaises(ValueError):self.edit(record,amount="3000")
        self.assertEqual(self.cash.current_balance,D("995000"))
        self.assertEqual(JournalEntry.query.count(),1)
        self.assertEqual(ExpenseAudit.query.count(),1)
        self.assertEqual(db.session.get(Expense,record["id"]).amount,D("5000"))

    def test_stale_edit_does_not_generate_duplicate_correction(self):
        record=self.create()
        self.edit(record,amount="3000")
        with self.assertRaises(ValueError):self.edit(record,amount="2000")
        self.assertEqual(JournalEntry.query.count(),3)
        self.assertEqual(self.cash.current_balance,D("997000"))

    def test_creation_failure_has_no_balance_or_audit_effect(self):
        with patch.object(AccountingService,"create_expense_entry",side_effect=ValueError("Failed posting")):
            with self.assertRaises(ValueError):self.create()
        self.assertEqual(Expense.query.count(),0)
        self.assertEqual(ExpenseAudit.query.count(),0)
        self.assertEqual(self.cash.current_balance,D("1000000"))

    def test_migration_preserves_legacy_records_without_inventing_history(self):
        import importlib.util
        from pathlib import Path
        from sqlalchemy import create_engine, text, inspect
        from alembic.migration import MigrationContext
        from alembic.operations import Operations
        path=Path(__file__).resolve().parents[1]/"migrations/versions/5e0c3f4a6172_expense_audit.py"
        spec=importlib.util.spec_from_file_location("expense_migration",path)
        migration=importlib.util.module_from_spec(spec);spec.loader.exec_module(migration)
        engine=create_engine("sqlite://")
        try:
            with engine.begin() as connection:
                connection.execute(text("CREATE TABLE users (id INTEGER PRIMARY KEY)"))
                connection.execute(text("CREATE TABLE journal_entries (id INTEGER PRIMARY KEY)"))
                connection.execute(text("CREATE TABLE expenses (id INTEGER PRIMARY KEY, description TEXT NOT NULL)"))
                connection.execute(text("INSERT INTO expenses (id,description) VALUES (1,'Legacy electricity')"))
                with Operations.context(MigrationContext.configure(connection)):
                    migration.upgrade()
                row=connection.execute(text("SELECT description,status,notes FROM expenses WHERE id=1")).one()
                self.assertEqual(tuple(row),("Legacy electricity","posted",None))
                self.assertEqual(connection.execute(text("SELECT count(*) FROM expense_audits")).scalar(),0)
                self.assertIn("request_key",[c["name"] for c in inspect(connection).get_columns("expenses")])
        finally:engine.dispose()

    def test_nonfinancial_edit_does_not_require_an_active_old_payment_account(self):
        record=self.create()
        self.cash.is_active=False
        db.session.commit()
        updated=self.edit(record,notes="Document correction only")
        self.assertEqual(updated["notes"],"Document correction only")
        self.assertEqual(JournalEntry.query.count(),1)
        self.assertEqual(self.cash.current_balance,D("995000"))

    def test_category_and_date_correction_retains_original_accounts(self):
        from datetime import timedelta
        record=self.create()
        original=JournalEntry.query.first()
        original_account=original.lines[0].account_id
        category=ChartOfAccount(account_code="6100",account_name="Rent",account_type=ChartAccountType.EXPENSE,is_active=True)
        db.session.add(category);db.session.commit()
        corrected=self.edit(record,expense_category_account_id=category.id,expense_date=(date.today()-timedelta(days=1)).isoformat())
        self.assertEqual(corrected["category"],"Rent")
        self.assertEqual(db.session.get(JournalEntry,original.id).lines[0].account_id,original_account)
        audit=ExpenseAudit.query.order_by(ExpenseAudit.id.desc()).first()
        entry=db.session.get(JournalEntry,audit.journal_id)
        self.assertEqual(entry.lines[0].account_id,category.id)
        self.assertEqual(entry.entry_date,date.today()-timedelta(days=1))
        self.assertEqual(self.cash.current_balance,D("995000"))
        self.assert_balanced()

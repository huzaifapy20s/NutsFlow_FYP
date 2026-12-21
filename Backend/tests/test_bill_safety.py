import unittest
from decimal import Decimal as D
from unittest.mock import patch
from flask_jwt_extended import create_access_token
import test_uom
from app.models import PaymentAllocation, db, Sale, SaleAudit, JournalEntry, StockMovement
from app.services.sale_service import SaleService
from app.services.report_service import ReportService
from app.services.accounting_service import AccountingService

class BillSafetyTests(unittest.TestCase):
    config_class=test_uom.TestConfig
    setUp=test_uom.CommerceTests.setUp
    tearDown=test_uom.CommerceTests.tearDown
    assert_balanced=test_uom.CommerceTests.assert_balanced
    purchase=test_uom.CommerceTests.purchase
    sale=test_uom.CommerceTests.sale
    def change_context(self,id):return test_uom.bill_change_context(id)
    def original(self):
        self.purchase(purchase_items=[dict(item_id=self.item.id,quantity="20",selected_unit="kg",unit_cost="700")])
        return self.sale(rows=[dict(item_id=self.item.id,quantity="5",selected_unit="kg",unit_price="900")],paid_amount="4500",payment_method="cash")
    def test_mandatory_correction_then_cancellation_preserves_every_record(self):
        sale=self.original();original_journal=JournalEntry.query.filter_by(sale_id=sale["id"]).first().id
        corrected=SaleService.update_sale(sale["id"],{**self.change_context(sale["id"]),"paid_amount":"2700","sale_items":[dict(item_id=self.item.id,quantity="3",selected_unit="kg",unit_price="900")]},self.user_id)
        self.assertEqual(corrected["invoice_number"],sale["invoice_number"])
        self.assertEqual(self.item.stock_quantity,D("17000"))
        self.assertEqual(self.cash.current_balance,D("1002700"))
        report=ReportService.get_profit_loss_report()
        self.assertEqual(D(report["total_revenue"]),D("2700"));self.assertEqual(D(report["total_cogs"]),D("2100"));self.assertEqual(D(report["gross_profit"]),D("600"))
        SaleService.cancel_sale(sale["id"],self.change_context(sale["id"]),self.user_id)
        self.assertEqual(self.item.stock_quantity,D("20000"));self.assertEqual(self.cash.current_balance,D("1000000"))
        self.assertEqual(Sale.query.count(),1);self.assertEqual(len(db.session.get(Sale,sale["id"]).sale_items),1)
        self.assertIsNotNone(db.session.get(JournalEntry,original_journal));self.assertEqual(SaleAudit.query.count(),3)
        self.assertEqual(D(ReportService.get_profit_loss_report()["gross_profit"]),0)
        self.assert_balanced()
    def test_metadata_edit_and_stale_requests(self):
        sale=self.original();old=self.change_context(sale["id"]);count=JournalEntry.query.count();moves=StockMovement.query.count()
        SaleService.update_sale(sale["id"],{**old,"notes":"Note only"},self.user_id)
        self.assertEqual(JournalEntry.query.count(),count);self.assertEqual(StockMovement.query.count(),moves)
        with self.assertRaises(ValueError):SaleService.update_sale(sale["id"],{**old,"notes":"Stale"},self.user_id)

    def test_pos_note_only_payload_does_not_reverse_stock_or_journal(self):
        sale=self.original();count=JournalEntry.query.count();moves=StockMovement.query.count()
        payload={key:sale[key] for key in ("customer_id","receipt_account_id","paid_amount","payment_method","discount_amount","tax_amount")}
        payload["sale_items"]=[{**line,"quantity":line["entered_quantity"]} for line in sale["sale_items"]]
        result=SaleService.update_sale(sale["id"],{**payload,**self.change_context(sale["id"]),"stock_recovery_confirmed":False,"notes":"POS note only"},self.user_id)
        self.assertEqual(result["notes"],"POS note only");self.assertEqual(JournalEntry.query.count(),count);self.assertEqual(StockMovement.query.count(),moves)

    def test_mismatched_legacy_journal_requires_reconciliation(self):
        sale=self.original();entry=SaleService.effective_entry(db.session.get(Sale,sale["id"]))
        # Simulate an already inconsistent legacy posting without altering the bill.
        entry.lines[0].debit_amount+=D("1");db.session.commit()
        with self.assertRaisesRegex(ValueError,"accounting does not match"):
            SaleService.cancel_sale(sale["id"],self.change_context(sale["id"]),self.user_id)
        self.assertEqual(db.session.get(Sale,sale["id"]).sale_status,"completed");self.assertEqual(self.item.stock_quantity,D("15000"))
    def test_confirmations_later_activity_and_rollback(self):
        sale=self.original();ctx=self.change_context(sale["id"])
        with self.assertRaises(ValueError):SaleService.cancel_sale(sale["id"],{**ctx,"payment_correction_confirmed":False},self.user_id)
        with patch.object(AccountingService,"create_journal_entry",side_effect=ValueError("Posting failed")):
            with self.assertRaises(ValueError):SaleService.cancel_sale(sale["id"],ctx,self.user_id)
        self.assertEqual(self.item.stock_quantity,D("15000"));self.assertEqual(db.session.get(Sale,sale["id"]).sale_status,"completed")
        self.sale()
        with self.assertRaises(ValueError):SaleService.cancel_sale(sale["id"],ctx,self.user_id)
    def test_permissions_and_no_delete_backdoor(self):
        sale=self.original();client=self.app.test_client()
        token=create_access_token(identity=str(self.user_id),additional_claims={"role":"staff"})
        headers={"Authorization":"Bearer "+token}
        self.assertEqual(client.put(f"/api/sales/{sale['id']}",headers=headers,json=self.change_context(sale["id"])).status_code,403)
        self.assertEqual(client.delete(f"/api/sales/{sale['id']}",headers=headers,json=self.change_context(sale["id"])).status_code,403)
        self.assertEqual(client.post(f"/api/sales/{sale['id']}/cancel",headers=headers,json=self.change_context(sale["id"])).status_code,403)
        self.assertEqual(client.get(f"/api/sales/{sale['id']}/history",headers=headers).status_code,403)
        receipt=client.get(f"/api/sales/{sale['id']}",headers=headers)
        self.assertEqual(receipt.status_code,200);self.assertNotIn("unit_cost_snapshot",receipt.get_json()["data"]["sale_items"][0])
        created=client.post("/api/sales",headers=headers,json=dict(customer_id=self.customer.id,sale_items=[dict(item_id=self.item.id,quantity="1",selected_unit="kg")]))
        self.assertEqual(created.status_code,201);self.assertNotIn("unit_cost_snapshot",created.get_json()["data"]["sale_items"][0])
        self.assertIn("unit_cost_snapshot",SaleAudit.query.filter_by(sale_id=created.get_json()["data"]["id"],action="created").one().new_values["sale_items"][0])
        with self.assertRaises(ValueError):SaleService.delete_sale(sale["id"],self.user_id)

    def test_repeated_edits_credit_payment_guard_and_history_pagination(self):
        sale=self.original()
        for quantity,paid in (("4","3600"),("3","2700")):
            SaleService.update_sale(sale["id"],{**self.change_context(sale["id"]),"paid_amount":paid,"sale_items":[dict(item_id=self.item.id,quantity=quantity,selected_unit="kg",unit_price="900")]},self.user_id)
        self.assertEqual(self.item.stock_quantity,D("17000"));self.assertEqual(self.cash.current_balance,D("1002700"))
        for index in range(11):SaleService.update_sale(sale["id"],{**self.change_context(sale["id"]),"notes":str(index)},self.user_id)
        client=self.app.test_client();token=create_access_token(identity=str(self.user_id),additional_claims={"role":"admin"});headers={"Authorization":"Bearer "+token}
        body=client.get(f"/api/sales/{sale['id']}/history?page=2&per_page=100",headers=headers).get_json()
        self.assertEqual(body["pagination"]["per_page"],10);self.assertEqual(len(body["data"]),4)
        SaleService.cancel_sale(sale["id"],self.change_context(sale["id"]),self.user_id)
        with self.assertRaises(ValueError):SaleService.cancel_sale(sale["id"],self.change_context(sale["id"]),self.user_id)
        self.assertEqual(self.cash.current_balance,D("1000000"));self.assert_balanced()

    def test_credit_cancel_and_insufficient_settlement(self):
        self.purchase()
        credit=self.sale()
        self.assertEqual(self.customer.current_balance,D("300"))
        self.assertEqual(self.customer.opening_balance,0)
        SaleService.cancel_sale(credit["id"],self.change_context(credit["id"]),self.user_id)
        self.assertEqual(self.customer.current_balance,0)
        self.assertEqual(self.customer.opening_balance,0)
        paid=self.sale(paid_amount="300",payment_method="cash")
        self.cash.current_balance=D("0");db.session.commit()
        with self.assertRaises(ValueError):SaleService.cancel_sale(paid["id"],self.change_context(paid["id"]),self.user_id)
        self.assertEqual(db.session.get(Sale,paid["id"]).sale_status,"completed")

    def test_linked_payment_is_preserved(self):
        from app.services.payment_service import PaymentService
        self.purchase();sale=self.sale()
        PaymentService.create_customer_payment(dict(customer_id=self.customer.id,sale_id=sale["id"],account_id=self.cash.id,amount="100",payment_method="cash",request_key="linked-payment",payment_date="2026-01-01"),self.user_id)
        with self.assertRaises(ValueError):SaleService.cancel_sale(sale["id"],self.change_context(sale["id"]),self.user_id)
        self.assertEqual(PaymentAllocation.query.filter_by(sale_id=sale["id"]).count(),1)

    def test_duplicate_create_key_and_failed_corrected_posting(self):
        self.purchase()
        payload=dict(sale_items=[dict(item_id=self.item.id,quantity="1",selected_unit="kg")],customer_id=self.customer.id,request_key="unique-bill-request")
        first=SaleService.create_sale(payload,self.user_id);second=SaleService.create_sale(payload,self.user_id)
        self.assertEqual(first["id"],second["id"]);self.assertEqual(Sale.query.count(),1)
        with self.assertRaises(ValueError):SaleService.create_sale({**payload,"discount_amount":"10"},self.user_id)
        count=JournalEntry.query.count();stock=self.item.stock_quantity
        with patch.object(AccountingService,"create_sale_entry",side_effect=ValueError("Corrected posting failed")):
            with self.assertRaises(ValueError):SaleService.update_sale(first["id"],{**self.change_context(first["id"]),"discount_amount":"10"},self.user_id)
        self.assertEqual(JournalEntry.query.count(),count);self.assertEqual(self.item.stock_quantity,stock)

    def test_legacy_note_edit_remains_in_reports_and_customer_ledger(self):
        self.purchase();sale=self.sale()
        SaleAudit.query.filter_by(sale_id=sale["id"]).delete();db.session.commit()
        SaleService.update_sale(sale["id"],{**self.change_context(sale["id"]),"notes":"Legacy note"},self.user_id)
        self.assertEqual(D(ReportService.get_sales_period_summary("daily")[0]["total_sales"]),D("300"))
        client=self.app.test_client();token=create_access_token(identity=str(self.user_id),additional_claims={"role":"admin"})
        body=client.get(f"/api/accounts/customer-ledger/{self.customer.id}",headers={"Authorization":"Bearer "+token}).get_json()
        self.assertEqual(D(body["data"]["closing_balance"]),D("300"))
        self.assertTrue(any(row["reference_type"]=="sale" for row in body["data"]["ledger_entries"]))
        self.assertEqual(SaleAudit.query.first().action,"edited")

    def test_correction_and_cancellation_preserve_original_reporting_day(self):
        from datetime import date, datetime, timedelta
        from app.services.product_report_service import ProductReportService
        sale=self.original();yesterday=date.today()-timedelta(days=1)
        test_uom.move_bill_date(sale["id"],datetime.combine(yesterday,datetime.min.time()));db.session.commit()
        SaleService.update_sale(sale["id"],{**self.change_context(sale["id"]),"paid_amount":"2700","sale_items":[dict(item_id=self.item.id,quantity="3",selected_unit="kg",unit_price="900")]},self.user_id)
        before=ReportService.get_profit_loss_report(yesterday,yesterday)
        now=ReportService.get_profit_loss_report(date.today(),date.today())
        self.assertEqual((D(before["total_revenue"]),D(before["total_cogs"])),(D("4500"),D("3500")))
        self.assertEqual((D(now["total_revenue"]),D(now["total_cogs"])),(D("-1800"),D("-1400")))
        SaleService.cancel_sale(sale["id"],self.change_context(sale["id"]),self.user_id)
        self.assertEqual(D(ReportService.get_profit_loss_report(yesterday,yesterday)["gross_profit"]),D("1000"))
        self.assertEqual(D(ReportService.get_profit_loss_report(date.today(),date.today())["gross_profit"]),D("-1000"))
        periods={r["period"]:D(r["total_sales"]) for r in ProductReportService.period_sales("daily",{})}
        self.assertEqual(periods[yesterday.isoformat()],D("4500"));self.assertEqual(periods[date.today().isoformat()],D("-4500"))
        self.assertEqual(D(ProductReportService.report()[0]["sales_amount"]),0)
        self.assert_balanced()

    def test_payment_method_switch_selects_matching_account(self):
        from app.models import ChartOfAccount, ChartAccountType, FinancialAccount, FinancialAccountType
        sale=self.original()
        chart=ChartOfAccount(account_code="1010",account_name="Bank",account_type=ChartAccountType.ASSET,is_active=True)
        db.session.add(chart);db.session.flush()
        bank=FinancialAccount(account_name="Bank",account_type=FinancialAccountType.BANK,chart_account_id=chart.id,current_balance=D("0"),opening_balance=D("0"))
        db.session.add(bank);db.session.commit()
        result=SaleService.update_sale(sale["id"],{**self.change_context(sale["id"]),"payment_method":"bank_transfer"},self.user_id)
        self.assertEqual(result["receipt_account_id"],bank.id);self.assertEqual(bank.current_balance,D("4500"));self.assertEqual(self.cash.current_balance,D("1000000"))
        with self.assertRaises(ValueError):
            SaleService.update_sale(sale["id"],{**self.change_context(sale["id"]),"paid_amount":"4000","receipt_account_id":self.cash.id},self.user_id)
        self.assertEqual(bank.current_balance,D("4500"));self.assert_balanced()

    def test_migration_preserves_legacy_bill_without_inventing_history(self):
        import importlib.util
        from pathlib import Path
        from sqlalchemy import create_engine, text, inspect
        from alembic.migration import MigrationContext
        from alembic.operations import Operations
        path=Path(__file__).resolve().parents[1]/"migrations/versions/6f1d4a5b7283_sale_audit.py"
        spec=importlib.util.spec_from_file_location("sale_migration",path)
        migration=importlib.util.module_from_spec(spec);spec.loader.exec_module(migration)
        engine=create_engine("sqlite://")
        try:
            with engine.begin() as connection:
                connection.execute(text("CREATE TABLE users (id INTEGER PRIMARY KEY)"))
                connection.execute(text("CREATE TABLE journal_entries (id INTEGER PRIMARY KEY)"))
                connection.execute(text("CREATE TABLE sales (id INTEGER PRIMARY KEY, invoice_number TEXT NOT NULL)"))
                connection.execute(text("INSERT INTO sales (id,invoice_number) VALUES (1,'LEGACY-1')"))
                with Operations.context(MigrationContext.configure(connection)):migration.upgrade()
                self.assertEqual(connection.execute(text("SELECT invoice_number,cancelled_at,request_key FROM sales WHERE id=1")).one(),("LEGACY-1",None,None))
                self.assertEqual(connection.execute(text("SELECT count(*) FROM sale_audits")).scalar(),0)
                self.assertIn("cancellation_reason",[c["name"] for c in inspect(connection).get_columns("sales")])
        finally:engine.dispose()

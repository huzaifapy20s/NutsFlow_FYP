import unittest
from datetime import date, datetime, timedelta
from decimal import Decimal as D
from unittest.mock import patch

from flask_jwt_extended import create_access_token
from app.models import (PaymentAllocation, db, Purchase, PurchaseAudit, JournalEntry, StockMovement, PriceChange,
                        MovementType, ReferenceType, Supplier, ChartOfAccount, Item)
from app.services.uom_service import configuration
from app.services.purchase_service import PurchaseService
from app.services.pricing_service import change_price, pricing_details
from app.services.accounting_service import AccountingService
from app.services.report_service import ReportService
from app.services.product_report_service import ProductReportService
from app.services.payment_service import PaymentService
import test_uom


class PurchaseSafetyTests(unittest.TestCase):
    config_class = test_uom.TestConfig
    setUp = test_uom.CommerceTests.setUp
    tearDown = test_uom.CommerceTests.tearDown
    purchase = test_uom.CommerceTests.purchase
    sale = test_uom.CommerceTests.sale
    assert_balanced = test_uom.CommerceTests.assert_balanced

    def row(self, quantity="20", rate="700", **extra):
        return dict(item_id=self.item.id, quantity=quantity, selected_unit="kg", unit_cost=rate, **extra)

    def original(self, **extra):
        return self.purchase(purchase_items=[self.row(sale_price="900", expected_sale_price="2500")],
                             paid_amount="10000", payment_account_id=self.cash.id, payment_method="cash", **extra)

    def change_context(self, purchase_id):
        return test_uom.purchase_change_context(purchase_id)

    def edit(self, purchase_id, **extra):
        return PurchaseService.update_purchase(purchase_id, {**self.change_context(purchase_id), **extra}, self.user_id)

    def cancel(self, purchase_id, **extra):
        return PurchaseService.cancel_purchase(purchase_id, {**self.change_context(purchase_id), **extra}, self.user_id)

    def headers(self, role="admin"):
        return {"Authorization":"Bearer " + create_access_token(identity=str(self.user_id), additional_claims={"role":role})}

    def snapshot(self):
        return (self.item.stock_quantity, self.item.average_cost, self.item.purchase_price, self.item.sale_price,
                self.cash.current_balance, self.supplier.current_balance,
                *[model.query.count() for model in (PurchaseAudit, JournalEntry, StockMovement, PriceChange)])

    def test_mandatory_safe_correction_and_valid_cancellation(self):
        purchase = self.original()
        original_journal = PurchaseService.effective_entry(db.session.get(Purchase, purchase["id"])).id
        self.assertEqual(self.supplier.current_balance, D("4000"))
        self.assertEqual(self.supplier.opening_balance, 0)
        corrected = self.edit(purchase["id"], purchase_items=[self.row("15")])
        self.assertEqual(corrected["invoice_number"], purchase["invoice_number"])
        self.assertEqual(D(corrected["total_amount"]), D("10500"))
        self.assertEqual(D(corrected["paid_amount"]), D("10000"))
        self.assertEqual(D(corrected["balance_due"]), D("500"))
        self.assertEqual(self.item.stock_quantity, D("15000"));self.assertEqual(self.item.average_cost,D("0.7"))
        self.assertEqual(self.cash.current_balance, D("990000"));self.assertEqual(self.supplier.current_balance,D("500"));self.assertEqual(self.supplier.opening_balance,0)
        self.assertEqual(JournalEntry.query.count(),3)
        correction = PurchaseAudit.query.order_by(PurchaseAudit.id.desc()).first()
        self.assertEqual(correction.original_journal_id,original_journal)
        self.assertEqual(D(correction.old_values["purchase_items"][0]["base_quantity"]),D("20000"))
        self.assertTrue(correction.movement_ids);self.assertTrue(correction.price_change_ids)
        self.cancel(purchase["id"])
        self.assertEqual(self.item.stock_quantity,0);self.assertEqual(self.item.average_cost,0)
        self.assertEqual(self.cash.current_balance,D("1000000"));self.assertEqual(self.supplier.current_balance,0);self.assertEqual(self.supplier.opening_balance,0)
        saved=db.session.get(Purchase,purchase["id"])
        self.assertEqual(saved.purchase_status,"cancelled");self.assertEqual(len(saved.purchase_items),1)
        self.assertIsNotNone(db.session.get(JournalEntry,original_journal));self.assertEqual(PurchaseAudit.query.count(),3)
        self.assertEqual(saved.cancelled_by_id,self.user_id);self.assertTrue(saved.cancellation_reason)
        self.assert_balanced()

    def test_mandatory_sale_blocks_cancellation_without_touching_cogs(self):
        purchase=self.original()
        self.sale(rows=[dict(item_id=self.item.id,quantity="15",selected_unit="kg",unit_price="900")])
        before=self.snapshot();profit=ReportService.get_profit_loss_report()
        with self.assertRaisesRegex(ValueError,"This purchase has subsequent stock activity and cannot be edited or cancelled safely"):
            self.cancel(purchase["id"])
        self.assertEqual(self.snapshot(),before);self.assertEqual(ReportService.get_profit_loss_report(),profit)
        self.assertEqual(self.item.stock_quantity,D("5000"))
        with self.assertRaisesRegex(ValueError,"subsequent stock activity"):
            self.edit(purchase["id"],purchase_items=[self.row("15")])
        self.assertEqual(self.snapshot(),before)

    def test_later_purchase_and_stock_adjustment_block_financial_changes(self):
        purchase=self.original()
        later=self.purchase(purchase_items=[self.row("5","800")])
        before=self.snapshot()
        with self.assertRaisesRegex(ValueError,"subsequent stock activity"):self.cancel(purchase["id"])
        self.assertEqual(self.snapshot(),before)
        self.cancel(later["id"])
        db.session.add(StockMovement(item_id=self.item.id,movement_type=MovementType.ADJUSTMENT_IN,
            reference_type=ReferenceType.MANUAL,reference_id=99,quantity=D("1"),unit_cost=D("0.7"),created_by_id=self.user_id))
        self.item.stock_quantity+=1;db.session.commit();before=self.snapshot()
        with self.assertRaisesRegex(ValueError,"subsequent stock activity"):self.cancel(purchase["id"])
        self.assertEqual(self.snapshot(),before)

    def test_repeated_edits_reverse_only_effective_posting_and_stale_requests_fail(self):
        purchase=self.original();stale=self.change_context(purchase["id"])
        for quantity in ("18","15","16"):
            self.edit(purchase["id"],purchase_items=[self.row(quantity)])
        self.assertEqual(self.item.stock_quantity,D("16000"));self.assertEqual(self.item.average_cost,D("0.7"))
        self.assertEqual(self.supplier.current_balance,D("1200"));self.assertEqual(self.supplier.opening_balance,0);self.assertEqual(self.cash.current_balance,D("990000"))
        self.assertEqual(JournalEntry.query.count(),7)
        before=self.snapshot()
        with self.assertRaisesRegex(ValueError,"changed"):
            PurchaseService.update_purchase(purchase["id"],{**stale,"notes":"Stale"},self.user_id)
        self.assertEqual(self.snapshot(),before)
        self.cancel(purchase["id"]);self.assertEqual(JournalEntry.query.count(),8)
        before=self.snapshot()
        with self.assertRaises(ValueError):self.cancel(purchase["id"])
        self.assertEqual(self.snapshot(),before);self.assert_balanced()

    def test_note_only_update_allows_later_activity_inactive_items_and_linked_payments(self):
        purchase=self.purchase(purchase_items=[self.row()])
        PaymentService.create_supplier_payment(dict(supplier_id=self.supplier.id,purchase_id=purchase["id"],
            account_id=self.cash.id,amount="100",payment_method="cash",request_key="linked-payment",payment_date="2026-01-01"),self.user_id)
        self.sale();self.item.is_active=False;db.session.commit();before=self.snapshot()
        current=PurchaseService.serialize_purchase(db.session.get(Purchase,purchase["id"]))
        payload={key:current[key] for key in ("supplier_id","payment_account_id","payment_method","paid_amount","tax_amount","discount_amount")}
        payload["purchase_items"]=[{**line,"quantity":line["entered_quantity"]} for line in current["purchase_items"]]
        edited=self.edit(purchase["id"],**payload,notes="Supplier reference clarified")
        self.assertEqual(edited["notes"],"Supplier reference clarified")
        after=self.snapshot();self.assertEqual(before[:6],after[:6]);self.assertEqual(before[7:],after[7:])
        self.assertEqual(after[6],before[6]+1)

    def test_newer_manual_defaults_are_not_overwritten_even_by_autofill(self):
        purchase=self.original()
        change_price(self.item,"sale","1100","manual",self.user_id)
        change_price(self.item,"purchase","850","manual",self.user_id);db.session.commit()
        self.edit(purchase["id"],purchase_items=[self.row("15","750",sale_price="1100",expected_sale_price="1100")])
        self.assertEqual(self.item.sale_price,D("1100"));self.assertEqual(self.item.purchase_price,D("850"))
        self.assertEqual(D(pricing_details(self.item)["latest_purchase_price"]),D("750"))
        self.assertEqual(self.item.average_cost,D("0.75"))
        with self.assertRaisesRegex(ValueError,"newer or independent selling price"):
            self.edit(purchase["id"],purchase_items=[self.row("15","750",sale_price="1000",expected_sale_price="1100")])
        self.cancel(purchase["id"])
        self.assertEqual(self.item.sale_price,D("1100"));self.assertEqual(self.item.purchase_price,D("850"))
        self.assertIsNone(pricing_details(self.item)["latest_purchase_price"])

    def test_cancel_newer_purchase_then_older_restores_price_ownership(self):
        first=self.original()
        second=self.purchase(purchase_items=[self.row("5","800",sale_price="1000",expected_sale_price="900")])
        self.cancel(second["id"])
        self.assertEqual(self.item.sale_price,D("900"));self.assertEqual(self.item.purchase_price,D("700"))
        self.cancel(first["id"])
        self.assertEqual(self.item.sale_price,D("2500"));self.assertEqual(self.item.purchase_price,D("1800"))
        self.assert_balanced()

    def test_added_sku_preserves_its_newer_purchase_and_manual_prices(self):
        first=self.original()
        other=Item(item_name="Walnuts",sku="OTHER-1",**configuration({}),average_cost=D("0"),
            purchase_price=D("900"),sale_price=D("1000"),stock_quantity=D("0"),low_stock_threshold=D("0"))
        db.session.add(other);db.session.commit()
        self.purchase(purchase_items=[dict(item_id=other.id,quantity="10",selected_unit="kg",unit_cost="900")])
        change_price(other,"sale","1100","manual",self.user_id);db.session.commit()
        self.edit(first["id"],purchase_items=[self.row(),dict(item_id=other.id,quantity="1",selected_unit="kg",unit_cost="800",sale_price="1100",expected_sale_price="1100")])
        self.assertEqual(other.purchase_price,D("900"));self.assertEqual(other.sale_price,D("1100"))
        self.assertEqual(D(pricing_details(other)["latest_purchase_price"]),D("900"))
        self.cancel(first["id"])
        self.assertEqual(other.stock_quantity,D("10000"));self.assertEqual(other.average_cost,D("0.9"))
        self.assertEqual(other.purchase_price,D("900"));self.assertEqual(other.sale_price,D("1100"))
        self.assertEqual(self.item.stock_quantity,0);self.assert_balanced()

    def test_linked_payments_and_unsettled_refunds_block_reversal(self):
        purchase=self.original();before=self.snapshot()
        with self.assertRaisesRegex(ValueError,"refund"):
            self.cancel(purchase["id"],payment_correction_confirmed=False)
        with self.assertRaisesRegex(ValueError,"refund"):
            self.edit(purchase["id"],paid_amount="9000",payment_correction_confirmed=False)
        self.assertEqual(self.snapshot(),before)
        PaymentService.create_supplier_payment(dict(supplier_id=self.supplier.id,purchase_id=purchase["id"],
            account_id=self.cash.id,amount="100",payment_method="cash",request_key="linked-payment",payment_date="2026-01-01"),self.user_id)
        before=self.snapshot()
        with self.assertRaisesRegex(ValueError,"linked invoice payments"):self.cancel(purchase["id"])
        with self.assertRaisesRegex(ValueError,"linked invoice payments"):self.edit(purchase["id"],purchase_items=[self.row("15")])
        self.assertEqual(self.snapshot(),before);self.assertEqual(PaymentAllocation.query.filter_by(purchase_id=purchase["id"]).count(),1)

    def test_failed_posting_or_price_sync_rolls_back_every_effect(self):
        purchase=self.original();before=self.snapshot()
        for target in ("app.services.purchase_service.change_price", "app.services.accounting_service.AccountingService.create_purchase_entry"):
            with patch(target,side_effect=ValueError("Posting failed")):
                with self.assertRaises(ValueError):self.edit(purchase["id"],purchase_items=[self.row("15")])
            self.assertEqual(self.snapshot(),before)
        with patch.object(AccountingService,"create_journal_entry",side_effect=ValueError("Reversal failed")):
            with self.assertRaises(ValueError):self.cancel(purchase["id"])
        self.assertEqual(self.snapshot(),before)

    def test_permissions_no_delete_backdoor_and_history_limit(self):
        purchase=self.original();client=self.app.test_client();staff=self.headers("staff")
        for method,url in (("put",f"/api/purchases/{purchase['id']}"),("post",f"/api/purchases/{purchase['id']}/cancel"),
                           ("delete",f"/api/purchases/{purchase['id']}"),("get",f"/api/purchases/{purchase['id']}/history")):
            self.assertEqual(getattr(client,method)(url,headers=staff,json=self.change_context(purchase["id"])).status_code,403)
        with self.assertRaises(ValueError):PurchaseService.delete_purchase(purchase["id"],self.user_id)
        self.assertEqual(client.delete(f"/api/purchases/{purchase['id']}",headers=self.headers()).status_code,400)
        for index in range(11):self.edit(purchase["id"],notes=str(index))
        response=client.get(f"/api/purchases/{purchase['id']}/history?page=2&per_page=100",headers=self.headers()).get_json()
        self.assertEqual(response["pagination"]["per_page"],10);self.assertEqual(len(response["data"]),2)
        self.cancel(purchase["id"])
        listing=client.get("/api/purchases?transaction_status=cancelled",headers=self.headers()).get_json()
        self.assertEqual(listing["pagination"]["total_records"],1);self.assertEqual(D(listing["summary"]["total_amount"]),0)

    def test_duplicate_creation_is_idempotent_and_changed_request_is_rejected(self):
        payload=dict(supplier_id=self.supplier.id,purchase_items=[self.row()],request_key="purchase-request-one")
        first=PurchaseService.create_purchase(payload,self.user_id);before=self.snapshot()
        again=PurchaseService.create_purchase(payload,self.user_id)
        self.assertEqual(first["id"],again["id"]);self.assertEqual(self.snapshot(),before)
        with self.assertRaises(ValueError):PurchaseService.create_purchase({**payload,"notes":"Different"},self.user_id)
        self.assertEqual(self.snapshot(),before)

    def test_uom_sku_independence_and_net_payment_balance(self):
        purchase=self.original()
        self.cash.current_balance=D("0");db.session.commit()
        self.edit(purchase["id"],purchase_items=[{**self.row("15000000"),"selected_unit":"mg"}])
        self.assertEqual(self.item.stock_quantity,D("15000"));self.assertEqual(self.cash.current_balance,0)
        before=self.snapshot()
        with self.assertRaisesRegex(ValueError,"Insufficient balance"):
            self.edit(purchase["id"],paid_amount="10500")
        self.assertEqual(self.snapshot(),before)
        self.assert_balanced()

    def test_supplier_ledger_and_reports_retain_posting_dates(self):
        purchase=self.original();yesterday=date.today()-timedelta(days=1)
        saved=db.session.get(Purchase,purchase["id"]);saved.purchase_date=datetime.combine(yesterday,datetime.min.time())
        for entry in saved.journal_entries:entry.entry_date=yesterday
        for audit in PurchaseAudit.query.filter_by(purchase_id=saved.id):
            audit.new_values={**audit.new_values,"purchase_date":saved.purchase_date.isoformat()}
        db.session.commit()
        self.edit(saved.id,purchase_items=[self.row("15")])
        periods={row["period"]:D(row["total_purchases"]) for row in ProductReportService.period_purchases()}
        self.assertEqual(periods[yesterday.isoformat()],D("14000"));self.assertEqual(periods[date.today().isoformat()],D("-3500"))
        self.assertEqual(D(ProductReportService.report({"date_from":yesterday.isoformat(),"date_to":yesterday.isoformat()})[0]["purchase_amount"]),D("14000"))
        client=self.app.test_client()
        ledger=client.get(f"/api/accounts/supplier-ledger/{self.supplier.id}",headers=self.headers()).get_json()["data"]
        self.assertEqual(D(ledger["closing_balance"]),D("500"));self.assertEqual(D(ledger["account"]["derived_opening_balance"]),0)
        self.cancel(saved.id)
        periods={row["period"]:D(row["total_purchases"]) for row in ProductReportService.period_purchases()}
        self.assertEqual(periods[yesterday.isoformat()],D("14000"));self.assertEqual(periods[date.today().isoformat()],D("-14000"))
        self.assertEqual(D(ProductReportService.report()[0]["purchase_amount"]),0)
        ledger=client.get(f"/api/accounts/supplier-ledger/{self.supplier.id}",headers=self.headers()).get_json()["data"]
        self.assertEqual(D(ledger["closing_balance"]),0);self.assertEqual(D(ledger["account"]["derived_opening_balance"]),0)
        self.assertEqual(D(ReportService.get_profit_loss_report()["gross_profit"]),0)
        self.assert_balanced()

    def test_supplier_change_preserves_old_and_new_ledger_effects(self):
        purchase=self.original()
        other=Supplier(supplier_name="Other supplier",opening_balance=D("0"))
        db.session.add(other);db.session.commit()
        self.edit(purchase["id"],supplier_id=other.id)
        self.assertEqual(self.supplier.current_balance,0);self.assertEqual(other.current_balance,D("4000"));self.assertEqual(other.opening_balance,0)
        client=self.app.test_client()
        for supplier,expected in ((self.supplier,"0"),(other,"4000")):
            data=client.get(f"/api/accounts/supplier-ledger/{supplier.id}",headers=self.headers()).get_json()["data"]
            self.assertEqual(D(data["closing_balance"]),D(expected));self.assertEqual(D(data["account"]["derived_opening_balance"]),0)
        self.cancel(purchase["id"]);self.assertEqual(other.current_balance,0);self.assertEqual(other.opening_balance,0)
        self.assert_balanced()

    def test_supplier_ledger_keeps_invoice_and_initial_payment_rows(self):
        purchase=self.original();client=self.app.test_client()
        data=client.get(f"/api/accounts/supplier-ledger/{self.supplier.id}",headers=self.headers()).get_json()["data"]
        self.assertEqual(D(data["total_credit"]),D("14000"));self.assertEqual(D(data["total_debit"]),D("10000"))
        self.assertEqual({row["reference_type"] for row in data["ledger_entries"]},{"purchase","purchase_payment"})
        self.cancel(purchase["id"])
        data=client.get(f"/api/accounts/supplier-ledger/{self.supplier.id}",headers=self.headers()).get_json()["data"]
        self.assertEqual(D(data["closing_balance"]),0);self.assertEqual(len(data["ledger_entries"]),4)
        self.assertEqual(D(data["account"]["derived_opening_balance"]),0)

    def test_legacy_note_audit_does_not_remove_purchase_from_reports(self):
        purchase=self.original()
        PurchaseAudit.query.filter_by(purchase_id=purchase["id"]).delete();db.session.commit()
        self.edit(purchase["id"],notes="Legacy note only")
        self.assertEqual(D(ProductReportService.report()[0]["purchase_amount"]),D("14000"))
        self.assertEqual(D(ProductReportService.period_purchases()[0]["total_purchases"]),D("14000"))
        self.assertEqual(PurchaseAudit.query.one().action,"edited")

    def test_migration_preserves_legacy_records_without_creating_history(self):
        import importlib.util
        from pathlib import Path
        from sqlalchemy import create_engine, text
        from alembic.migration import MigrationContext
        from alembic.operations import Operations
        path=Path(__file__).resolve().parents[1]/"migrations/versions/7a2e5b6c8394_purchase_audit.py"
        spec=importlib.util.spec_from_file_location("purchase_migration",path)
        migration=importlib.util.module_from_spec(spec);spec.loader.exec_module(migration)
        engine=create_engine("sqlite://")
        try:
            with engine.begin() as connection:
                connection.execute(text("CREATE TABLE users (id INTEGER PRIMARY KEY)"))
                connection.execute(text("CREATE TABLE journal_entries (id INTEGER PRIMARY KEY)"))
                connection.execute(text("CREATE TABLE purchases (id INTEGER PRIMARY KEY, invoice_number TEXT NOT NULL)"))
                connection.execute(text("CREATE TABLE purchase_items (id INTEGER PRIMARY KEY, purchase_id INTEGER REFERENCES purchases(id), quantity NUMERIC, line_total NUMERIC)"))
                connection.execute(text("INSERT INTO purchases (id,invoice_number) VALUES (1,'LEGACY-P1')"))
                connection.execute(text("INSERT INTO purchase_items (id,purchase_id,quantity,line_total) VALUES (1,1,20,14000)"))
                with Operations.context(MigrationContext.configure(connection)):migration.upgrade()
                self.assertEqual(tuple(connection.execute(text("SELECT invoice_number,cancelled_at,request_key FROM purchases WHERE id=1")).one()),("LEGACY-P1",None,None))
                self.assertEqual(tuple(connection.execute(text("SELECT quantity,line_total FROM purchase_items WHERE id=1")).one()),(20,14000))
                self.assertEqual(connection.execute(text("SELECT count(*) FROM purchase_audits")).scalar(),0)
        finally:engine.dispose()

    def test_journal_and_inventory_valuation_match_corrected_purchase(self):
        purchase=self.original();self.edit(purchase["id"],purchase_items=[self.row("15")])
        for code,expected in (("1200","10500"),("2000","-500"),("1000","-10000")):
            account=ChartOfAccount.query.filter_by(account_code=code).one()
            amount=sum((line.debit_amount-line.credit_amount for entry in JournalEntry.query.all() for line in entry.lines if line.account_id==account.id),D("0"))
            self.assertEqual(amount,D(expected))
        self.assertEqual(self.item.stock_quantity*self.item.average_cost,D("10500"))
        self.assert_balanced()

    def test_inconsistent_legacy_journal_or_unknown_cost_requires_reconciliation(self):
        purchase=self.original()
        entry=PurchaseService.effective_entry(db.session.get(Purchase,purchase["id"]))
        entry.lines[0].debit_amount+=D("1");db.session.commit();before=self.snapshot()
        with self.assertRaisesRegex(ValueError,"accounting does not match"):self.cancel(purchase["id"])
        self.assertEqual(self.snapshot(),before)
        entry.lines[0].debit_amount-=D("1");db.session.commit()
        StockMovement.query.filter_by(reference_type=ReferenceType.PURCHASE,reference_id=purchase["id"]).first().unit_cost=None
        db.session.commit();before=self.snapshot()
        with self.assertRaisesRegex(ValueError,"inventory cost is unavailable"):self.cancel(purchase["id"])
        self.assertEqual(self.snapshot(),before)

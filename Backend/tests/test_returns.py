import unittest
from decimal import Decimal as D
from unittest.mock import patch
from flask_jwt_extended import create_access_token
from app.models import db,ReturnDocument,JournalEntry,StockMovement,Sale,Purchase
from app.services.return_service import ReturnService
from app.services.sale_service import SaleService
from app.services.purchase_service import PurchaseService
from app.services.report_service import ReportService
from app.services.product_report_service import ProductReportService
import test_uom

class ReturnTests(unittest.TestCase):
    config_class=test_uom.TestConfig
    setUp=test_uom.CommerceTests.setUp
    tearDown=test_uom.CommerceTests.tearDown
    purchase=test_uom.CommerceTests.purchase
    sale=test_uom.CommerceTests.sale
    assert_balanced=test_uom.CommerceTests.assert_balanced
    def setup_invoice(self,kind):
        purchase=self.purchase(purchase_items=[dict(item_id=self.item.id,quantity="20",selected_unit="kg",unit_cost="700")],paid_amount="10000",payment_account_id=self.cash.id)
        if kind=="purchases":return purchase
        return self.sale(rows=[dict(item_id=self.item.id,quantity="5",selected_unit="kg",unit_price="900")],paid_amount="4500",payment_method="cash")
    def payload(self,invoice,kind,quantity="2",**extra):
        return dict(request_key="test-return",reason="Goods returned",goods_received=True,settlement="cash",settled=True,account_id=self.cash.id,
            lines=[dict(line_id=invoice["sale_items" if kind=="sales" else "purchase_items"][0]["id"],quantity=quantity,unit="kg",condition="sellable")],**extra)
    def test_mandatory_sales_return_and_linked_cancellation(self):
        sale=self.setup_invoice("sales");before=self.cash.current_balance
        result=ReturnService.create("sales",sale["id"],self.payload(sale,"sales"),self.user_id)
        self.assertEqual(self.item.stock_quantity,D("17000"));self.assertEqual(self.cash.current_balance,before-D("1800"))
        report=ReportService.get_profit_loss_report()
        self.assertEqual((D(report["total_revenue"]),D(report["total_cogs"]),D(report["gross_profit"])),(D("2700"),D("2100"),D("600")))
        self.assertEqual(D(ProductReportService.period_sales("daily",{})[0]["total_sales"]),D("2700"))
        self.assertEqual(Sale.query.count(),1)
        self.assertEqual(SaleService.serialize_sale(db.session.get(Sale,sale["id"]))["return_status"],"partially_returned")
        with self.assertRaises(ValueError):SaleService.update_sale(sale["id"],{**test_uom.bill_change_context(sale["id"]),"discount_amount":"1"},self.user_id)
        ReturnService.cancel(result["id"],dict(expected_revision=1,reason="Wrong return",correction_confirmed=True,settled=True),self.user_id)
        self.assertEqual(self.item.stock_quantity,D("15000"));self.assertEqual(self.cash.current_balance,before)
        self.assertEqual(D(ReportService.get_profit_loss_report()["total_revenue"]),D("4500"));self.assert_balanced()
    def test_mandatory_purchase_return(self):
        purchase=self.setup_invoice("purchases");payload=self.payload(purchase,"purchases","5");payload["settlement"]="outstanding"
        ReturnService.create("purchases",purchase["id"],payload,self.user_id)
        self.assertEqual(self.item.stock_quantity,D("15000"));self.assertEqual(self.item.average_cost,D("0.7"))
        self.assertEqual(self.item.stock_quantity*self.item.average_cost,D("10500"));self.assertEqual(self.supplier.current_balance,D("500"));self.assertEqual(self.supplier.opening_balance,0)
        self.assertEqual(db.session.get(Purchase,purchase["id"]).balance_due,D("500"));self.assertEqual(Purchase.query.count(),1)
        self.assertEqual(D(ProductReportService.period_purchases()[0]["total_purchases"]),D("10500"));self.assert_balanced()
    def test_full_partial_overreturn_and_idempotency(self):
        sale=self.setup_invoice("sales");payload=self.payload(sale,"sales")
        first=ReturnService.create("sales",sale["id"],payload,self.user_id)
        self.assertEqual(ReturnService.create("sales",sale["id"],payload,self.user_id)["id"],first["id"])
        payload["request_key"]="second";payload["lines"][0]["quantity"]="4"
        with self.assertRaises(ValueError):ReturnService.create("sales",sale["id"],payload,self.user_id)
        payload["lines"][0]["quantity"]="3";ReturnService.create("sales",sale["id"],payload,self.user_id)
        self.assertEqual(ReturnService.status("sales",db.session.get(Sale,sale["id"])),"fully_returned")
        self.assertEqual(D(ReportService.get_profit_loss_report()["total_revenue"]),0);self.assert_balanced()
    def test_damaged_and_pending_refund(self):
        sale=self.setup_invoice("sales");payload=self.payload(sale,"sales");payload["settlement"]="pending"
        with self.assertRaisesRegex(ValueError,"credit settlement"):ReturnService.create("sales",sale["id"],payload,self.user_id)
        self.assertEqual(ReturnDocument.query.count(),0)
        payload["settlement"]="cash";payload["lines"][0]["condition"]="damaged"
        ReturnService.create("sales",sale["id"],payload,self.user_id)
        self.assertEqual(self.item.stock_quantity,D("15000"));self.assertEqual(D(ReportService.get_profit_loss_report()["total_cogs"]),D("3500"));self.assert_balanced()
    def test_weighted_cost_variance_and_no_price_changes(self):
        purchase=self.setup_invoice("purchases")
        self.purchase(purchase_items=[dict(item_id=self.item.id,quantity="20",selected_unit="kg",unit_cost="900")])
        prices=(self.item.purchase_price,self.item.sale_price)
        payload=self.payload(purchase,"purchases","5");payload["settlement"]="outstanding"
        ReturnService.create("purchases",purchase["id"],payload,self.user_id)
        self.assertEqual(self.item.average_cost,D("0.8"));self.assertEqual(self.item.stock_quantity,D("35000"))
        self.assertEqual((self.item.purchase_price,self.item.sale_price),prices)
        self.assertEqual(D(ReportService.get_profit_loss_report()["total_cogs"]),D("500"));self.assert_balanced()
    def test_refund_confirmation_permissions_and_rollback(self):
        sale=self.setup_invoice("sales");payload=self.payload(sale,"sales");payload["settled"]=False
        with self.assertRaises(ValueError):ReturnService.create("sales",sale["id"],payload,self.user_id)
        payload["settled"]=True;before=(self.item.stock_quantity,self.cash.current_balance,JournalEntry.query.count())
        with patch("app.services.accounting_service.AccountingService.create_journal_entry",side_effect=ValueError("Failed")):
            with self.assertRaises(ValueError):ReturnService.create("sales",sale["id"],payload,self.user_id)
        self.assertEqual((self.item.stock_quantity,self.cash.current_balance,JournalEntry.query.count()),before)
        token=create_access_token(identity=str(self.user_id),additional_claims={"role":"staff"})
        self.assertEqual(self.app.test_client().post(f"/api/returns/sales/{sale['id']}",json=payload,headers={"Authorization":"Bearer "+token}).status_code,403)

    def test_discount_tax_allocations_and_final_cent_residual(self):
        self.setup_invoice("purchases")
        sale=self.sale(rows=[dict(item_id=self.item.id,quantity="3",selected_unit="g",unit_price="900")],discount_amount="0.07",tax_amount="0.02",paid_amount="2.65",payment_method="cash")
        amounts=[]
        for index in range(3):
            payload=self.payload(sale,"sales","1");payload["request_key"]=f"cents-{index}";payload["lines"][0]["unit"]="g"
            amounts.append(D(ReturnService.create("sales",sale["id"],payload,self.user_id)["amount"]))
        self.assertEqual(sum(amounts),D("2.65"));self.assert_balanced()
    def test_customer_outstanding_and_supplier_ledger(self):
        self.setup_invoice("purchases")
        sale=self.sale(rows=[dict(item_id=self.item.id,quantity="5",selected_unit="kg",unit_price="900")])
        payload=self.payload(sale,"sales");payload["settlement"]="outstanding"
        ReturnService.create("sales",sale["id"],payload,self.user_id)
        self.assertEqual(self.customer.current_balance,D("2700"));self.assertEqual(self.customer.opening_balance,0)
        token=create_access_token(identity=str(self.user_id),additional_claims={"role":"admin"})
        headers={"Authorization":"Bearer "+token};client=self.app.test_client()
        ledger=client.get(f"/api/accounts/customer-ledger/{self.customer.id}",headers=headers).get_json()["data"]
        self.assertEqual(D(ledger["closing_balance"]),D("2700"));self.assertEqual(D(ledger["account"]["derived_opening_balance"]),0)
        listing=client.get("/api/sales",headers=headers).get_json()
        self.assertEqual(D(listing["summary"]["total_amount"]),D("2700"))
    def test_supplier_cash_refund_and_cancel(self):
        purchase=self.setup_invoice("purchases");before=self.cash.current_balance
        result=ReturnService.create("purchases",purchase["id"],self.payload(purchase,"purchases","10"),self.user_id)
        self.assertEqual(D(result["due_applied"]),D("4000"));self.assertEqual(D(result["refund"]),D("3000"))
        self.assertEqual(self.cash.current_balance,before+D("3000"))
        ReturnService.cancel(result["id"],dict(expected_revision=1,reason="Wrong return",correction_confirmed=True,settled=True),self.user_id)
        self.assertEqual(self.cash.current_balance,before);self.assertEqual(self.supplier.current_balance,D("4000"));self.assertEqual(self.supplier.opening_balance,0);self.assert_balanced()
    def test_insufficient_stock_or_refund_balance(self):
        purchase=self.setup_invoice("purchases")
        self.sale(rows=[dict(item_id=self.item.id,quantity="19",selected_unit="kg",unit_price="900")])
        payload=self.payload(purchase,"purchases","2")
        with self.assertRaisesRegex(ValueError,"available stock"):ReturnService.create("purchases",purchase["id"],payload,self.user_id)
        self.assertEqual(ReturnDocument.query.count(),0)
    def test_historical_period_and_cancelled_return_not_double_reversed(self):
        from datetime import date,timedelta
        sale=self.setup_invoice("sales")
        original=db.session.get(Sale,sale["id"])
        for journal in original.journal_entries:journal.entry_date=date.today()-timedelta(days=1)
        db.session.commit()
        result=ReturnService.create("sales",sale["id"],self.payload(sale,"sales"),self.user_id)
        self.assertEqual(D(ReportService.get_profit_loss_report(date.today(),date.today())["total_revenue"]),D("-1800"))
        body=dict(expected_revision=1,reason="Wrong",correction_confirmed=True,settled=True)
        ReturnService.cancel(result["id"],body,self.user_id)
        with self.assertRaises(ValueError):ReturnService.cancel(result["id"],body,self.user_id)
        self.assertEqual(D(ReportService.get_profit_loss_report(date.today(),date.today())["total_revenue"]),0)

    def test_bank_refund_received_and_insufficient_reversal_balance(self):
        from app.models import ChartOfAccount,ChartAccountType,FinancialAccount,FinancialAccountType
        purchase=self.setup_invoice("purchases")
        chart=ChartOfAccount(account_code="1010",account_name="Bank",account_type=ChartAccountType.ASSET,is_active=True)
        db.session.add(chart);db.session.flush()
        bank=FinancialAccount(account_name="Bank",chart_account_id=chart.id,account_type=FinancialAccountType.BANK,current_balance=D("0"),opening_balance=D("0"))
        db.session.add(bank);db.session.commit()
        payload=self.payload(purchase,"purchases","10");payload.update(settlement="bank",account_id=bank.id)
        result=ReturnService.create("purchases",purchase["id"],payload,self.user_id)
        self.assertEqual(bank.current_balance,D("3000"))
        bank.current_balance=D("0");db.session.commit()
        with self.assertRaisesRegex(ValueError,"Insufficient balance"):
            ReturnService.cancel(result["id"],dict(expected_revision=1,reason="Wrong",correction_confirmed=True,settled=True),self.user_id)
        self.assertEqual(self.item.stock_quantity,D("10000"));self.assertEqual(ReturnDocument.query.one().status,"completed")
    def test_later_activity_blocks_return_cancellation(self):
        sale=self.setup_invoice("sales")
        result=ReturnService.create("sales",sale["id"],self.payload(sale,"sales"),self.user_id)
        self.sale(rows=[dict(item_id=self.item.id,quantity="1",selected_unit="kg",unit_price="900")])
        before=self.item.stock_quantity
        with self.assertRaisesRegex(ValueError,"Later stock"):
            ReturnService.cancel(result["id"],dict(expected_revision=1,reason="Wrong",correction_confirmed=True,settled=True),self.user_id)
        self.assertEqual(self.item.stock_quantity,before);self.assert_balanced()
    def test_return_history_pagination_and_original_purchase_guard(self):
        purchase=self.setup_invoice("purchases");payload=self.payload(purchase,"purchases","1");payload["settlement"]="outstanding"
        for index in range(3):
            payload["request_key"]=f"partial-{index}";ReturnService.create("purchases",purchase["id"],payload,self.user_id)
        with self.assertRaisesRegex(ValueError,"return history"):
            PurchaseService.cancel_purchase(purchase["id"],test_uom.purchase_change_context(purchase["id"]),self.user_id)
        client=self.app.test_client()
        for role,status in (("staff",403),("admin",200)):
            token=create_access_token(identity=str(self.user_id),additional_claims={"role":role})
            response=client.get(f"/api/returns/purchases/{purchase['id']}/history?per_page=100",headers={"Authorization":"Bearer "+token})
            self.assertEqual(response.status_code,status)
            if role=="admin":self.assertEqual(response.get_json()["pagination"]["per_page"],10)

    def test_fractional_purchase_return_exhausts_inventory_without_penny_residual(self):
        purchase=self.purchase(purchase_items=[dict(item_id=self.item.id,quantity="3",selected_unit="g",unit_cost="333.33")])
        for index in range(3):
            payload=self.payload(purchase,"purchases","1");payload.update(request_key=f"rounding-{index}",settlement="outstanding")
            payload["lines"][0]["unit"]="g";ReturnService.create("purchases",purchase["id"],payload,self.user_id)
        self.assertEqual(self.item.stock_quantity,0)
        from app.models import ChartOfAccount
        inventory_id=ChartOfAccount.query.filter_by(account_code="1200").one().id
        net=sum((line.debit_amount-line.credit_amount for journal in JournalEntry.query.all() for line in journal.lines if line.account_id==inventory_id),D("0"))
        self.assertEqual(net,0);self.assertEqual(self.supplier.current_balance,0);self.assertEqual(self.supplier.opening_balance,0);self.assert_balanced()

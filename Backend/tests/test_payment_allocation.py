from datetime import date
from decimal import Decimal as D
from unittest.mock import patch
import unittest
from flask_jwt_extended import create_access_token
from app.models import (db, Purchase, Sale, PaymentAllocation, PaymentCommand, JournalEntry,
    CustomerPayment, SupplierPayment, ReferenceType, ChartOfAccount)
from app.services.payment_service import PaymentService as Payments
from app.services.accounting_service import AccountingService
from app.services.purchase_service import PurchaseService
from app.services.sale_service import SaleService
from app.services.report_service import ReportService
import test_uom


class PaymentAllocationTests(unittest.TestCase):
    def test_single_full_settlement_after_creation_is_paid_later_even_on_same_day(self):
        self.purchase()
        for kind in ("supplier", "customer"):
            invoice=self.purchase() if kind=="supplier" else self.sale()
            self.assertFalse(Payments.invoice_summary(kind,invoice["id"])["paid_later"])
            payment=self.pay(kind,invoice["balance_due"],[dict(invoice_id=invoice["id"],amount=invoice["balance_due"])])
            summary=Payments.invoice_summary(kind,invoice["id"])
            self.assertTrue(summary["paid_later"])
            self.assertFalse(summary["paid_in_installments"])
            self.assertEqual(summary["payment_count"],1)
            Payments.cancel(kind,payment["id"],dict(request_key=f"reverse-paid-later-{kind}",reason="Incorrect payment"),self.user_id)
            self.assertFalse(Payments.invoice_summary(kind,invoice["id"])["paid_later"])

    def test_paid_at_creation_does_not_get_paid_later_label(self):
        invoice=self.purchase(purchase_items=[dict(item_id=self.item.id,quantity="10",selected_unit="kg",unit_cost="500")],paid_amount="5000",payment_account_id=self.cash.id,payment_method="cash")
        sale=self.sale(paid_amount="300",payment_method="cash")
        self.assertFalse(Payments.invoice_summary("supplier",invoice["id"])["paid_later"])
        self.assertFalse(Payments.invoice_summary("customer",sale["id"])["paid_later"])

    def test_installment_history_and_label_exclude_reversals(self):
        invoice=self.purchase(purchase_items=[dict(item_id=self.item.id,quantity="10",selected_unit="kg",unit_cost="500")])
        first=self.pay("supplier","3000",[dict(invoice_id=invoice["id"],amount="3000")])
        history=Payments.invoice_history("supplier",invoice["id"])
        self.assertFalse(history["paid_in_installments"])
        self.assertTrue(history["payments"][0]["recorded_at"])
        self.assertEqual(history["payments"][0]["payment_date"],date.today().isoformat())
        self.pay("supplier","2000",[dict(invoice_id=invoice["id"],amount="2000")])
        self.assertTrue(Payments.invoice_summary("supplier",invoice["id"])["paid_in_installments"])
        Payments.cancel("supplier",first["id"],dict(request_key="history-reversal",reason="Incorrect payment"),self.user_id)
        history=Payments.invoice_history("supplier",invoice["id"])
        self.assertFalse(history["paid_in_installments"])
        self.assertEqual(history["payment_count"],1)
        self.assertEqual(history["payments"][0]["status"],"reversed")

    def test_customer_initial_payment_and_later_payment_are_installments(self):
        self.purchase()
        sale=self.sale(paid_amount="100",payment_method="cash")
        self.pay("customer","200",[dict(invoice_id=sale["id"],amount="200")])
        history=Payments.invoice_history("customer",sale["id"])
        self.assertEqual(history["payment_count"],2)
        self.assertTrue(history["paid_in_installments"])
        self.assertEqual(history["payments"][0]["amount"],"100.00")

    def test_deferred_correction_failure_restores_original_payment(self):
        invoice=self.purchase()
        original=self.pay("supplier","5000",[dict(invoice_id=invoice["id"],amount="3000")],allow_advance=True)
        before=self.snapshot()
        Payments.cancel("supplier",original["id"],dict(request_key="deferred-reverse",reason="Correct amount"),self.user_id,_commit=False)
        with self.assertRaises(ValueError):
            Payments.create("supplier",dict(request_key="bad-replacement",supplier_id=self.supplier.id,account_id=self.cash.id,
                payment_date=date.today().isoformat(),amount="100",allocations=[dict(invoice_id=invoice["id"],amount="3000")]),self.user_id,_commit=False)
        self.assertEqual(before,self.snapshot())
        self.assertIsNone(db.session.get(SupplierPayment,original["id"]).cancelled_at)

    config_class = test_uom.TestConfig
    setUp = test_uom.CommerceTests.setUp
    tearDown = test_uom.CommerceTests.tearDown
    purchase = test_uom.CommerceTests.purchase
    sale = test_uom.CommerceTests.sale
    assert_balanced = test_uom.CommerceTests.assert_balanced

    def pay(self, kind, amount, rows=None, **extra):
        payload = dict(request_key=f"pay-{PaymentCommand.query.count()}", account_id=self.cash.id,
            payment_date=date.today().isoformat(), amount=str(amount), allocations=rows or [],
            **{f"{kind}_id":self.customer.id if kind == "customer" else self.supplier.id})
        payload.update(extra)
        return Payments.create(kind, payload, self.user_id)

    def headers(self, role="admin"):
        return {"Authorization":"Bearer " + create_access_token(identity=str(self.user_id), additional_claims={"role":role})}

    def ledger(self, kind):
        party = self.customer if kind == "customer" else self.supplier
        response = self.app.test_client().get(f"/api/accounts/{kind}-ledger/{party.id}", headers=self.headers())
        self.assertEqual(response.status_code, 200, response.get_json())
        data = response.get_json()["data"]
        self.assertEqual(D(data["closing_balance"]), party.current_balance)
        self.assertEqual(D(data["account"]["derived_opening_balance"]), party.opening_balance)
        from app.models import FinancialAccount, JournalEntryLine
        control=ChartOfAccount.query.filter_by(account_code="1100" if kind=="customer" else "2000").one()
        net=sum((line.debit_amount-line.credit_amount for line in JournalEntryLine.query.filter_by(account_id=control.id)),D("0"))
        self.assertEqual(net if kind=="customer" else -net,party.current_balance)
        for account in FinancialAccount.query.all():
            movement=sum((line.debit_amount-line.credit_amount for line in JournalEntryLine.query.filter_by(account_id=account.chart_account_id)),D("0"))
            self.assertEqual(account.current_balance,account.opening_balance+movement)
        return data

    def snapshot(self):
        return (self.cash.current_balance, self.customer.current_balance, self.supplier.current_balance,
            self.item.stock_quantity, self.item.average_cost, JournalEntry.query.count(), PaymentAllocation.query.count(),
            PaymentCommand.query.count(), CustomerPayment.query.count(), SupplierPayment.query.count())

    def test_full_supplier_payment_reconciles_without_stock_or_profit_change(self):
        purchase = self.purchase(); invoice = db.session.get(Purchase, purchase["id"])
        stock = (self.item.stock_quantity, self.item.average_cost)
        profit = ReportService.get_profit_loss_report()
        initial = self.cash.current_balance
        result = self.pay("supplier", invoice.balance_due, [dict(invoice_id=invoice.id, amount=str(invoice.balance_due))])
        self.assertEqual(invoice.balance_due, 0); self.assertEqual(invoice.payment_status, "paid")
        self.assertEqual(self.cash.current_balance, initial-invoice.total_amount)
        self.assertEqual(self.supplier.current_balance, 0)
        self.assertEqual(self.supplier.opening_balance, 0)
        self.assertEqual(result["unallocated_amount"], "0.00")
        self.assertEqual(stock, (self.item.stock_quantity, self.item.average_cost))
        self.assertEqual(profit, ReportService.get_profit_loss_report()); self.ledger("supplier"); self.assert_balanced()

    def test_partial_multiple_customer_invoices_and_full_settlement(self):
        self.purchase(); first=self.sale(); second=self.sale()
        initial = self.cash.current_balance
        self.pay("customer", "400", [dict(invoice_id=first["id"],amount="300"),dict(invoice_id=second["id"],amount="100")])
        self.assertEqual(db.session.get(Sale,first["id"]).payment_status,"paid")
        self.assertEqual(db.session.get(Sale,second["id"]).payment_status,"partial")
        self.assertEqual(self.customer.current_balance,D("200"));self.assertEqual(self.customer.opening_balance,0);self.assertEqual(self.cash.current_balance,initial+D("400"))
        self.pay("customer","200",[dict(invoice_id=second["id"],amount="200")])
        self.assertEqual(self.customer.current_balance,0);self.assertEqual(self.customer.opening_balance,0);self.ledger("customer");self.assert_balanced()

    def test_supplier_multiple_partial_invoices(self):
        first=self.purchase();second=self.purchase()
        self.pay("supplier","400",[dict(invoice_id=first["id"],amount="300"),dict(invoice_id=second["id"],amount="100")])
        self.assertEqual(db.session.get(Purchase,first["id"]).payment_status,"partial")
        self.assertEqual(self.supplier.current_balance,D(first["balance_due"])+D(second["balance_due"])-400)
        self.assertEqual(self.supplier.opening_balance,0)
        self.ledger("supplier");self.assert_balanced()

    def test_advance_then_allocation_moves_no_cash_or_party_balance(self):
        for kind in ("customer","supplier"):
            payment=self.pay(kind,"100",allow_advance=True)
            self.assertEqual(D(payment["unallocated_amount"]),100)
            invoice=self.purchase() if kind=="supplier" else (self.purchase() and self.sale())
            before=self.snapshot()
            result=Payments.allocate(kind,payment["id"],dict(request_key=f"allocate-{kind}",allocations=[dict(invoice_id=invoice["id"],amount="75")]),self.user_id)
            self.assertEqual(before[:6],self.snapshot()[:6]);self.assertEqual(D(result["unallocated_amount"]),25)
            self.ledger(kind)

    def test_payment_and_allocation_retries_are_idempotent(self):
        purchase=self.purchase(); payload=dict(request_key="same",supplier_id=self.supplier.id,account_id=self.cash.id,
            payment_date=date.today().isoformat(),amount="100",allow_advance=True)
        payment=Payments.create("supplier",payload,self.user_id);before=self.snapshot()
        self.assertEqual(Payments.create("supplier",payload,self.user_id),payment);self.assertEqual(before,self.snapshot())
        with self.assertRaisesRegex(ValueError,"different"): Payments.create("supplier",{**payload,"amount":"101"},self.user_id)
        allocation=dict(request_key="same-allocation",allocations=[dict(invoice_id=purchase["id"],amount="100")])
        Payments.allocate("supplier",payment["id"],allocation,self.user_id);before=self.snapshot()
        Payments.allocate("supplier",payment["id"],allocation,self.user_id);self.assertEqual(before,self.snapshot())

    def test_reversal_restores_all_invoices_cash_party_and_history(self):
        self.purchase();first=self.sale();second=self.sale()
        initial=self.cash.current_balance
        payment=self.pay("customer","650",[dict(invoice_id=first["id"],amount="300"),dict(invoice_id=second["id"],amount="200")],allow_advance=True)
        result=Payments.cancel("customer",payment["id"],dict(request_key="cancel",reason="Incorrect receipt"),self.user_id)
        self.assertEqual(result["status"],"cancelled");self.assertTrue(result["reversal_id"])
        self.assertEqual(self.cash.current_balance,initial);self.assertEqual(self.customer.current_balance,600);self.assertEqual(self.customer.opening_balance,0)
        for id_ in (first["id"],second["id"]):self.assertEqual(db.session.get(Sale,id_).payment_status,"unpaid")
        self.assertEqual(PaymentAllocation.query.count(),2);self.ledger("customer");self.assert_balanced()
        before=self.snapshot();Payments.cancel("customer",payment["id"],dict(request_key="cancel",reason="Incorrect receipt"),self.user_id)
        self.assertEqual(before,self.snapshot())
        with self.assertRaisesRegex(ValueError,"cancelled"):Payments.cancel("customer",payment["id"],dict(request_key="cancel-again",reason="Again"),self.user_id)

    def legacy(self, kind, amount="100"):
        party=self.customer if kind=="customer" else self.supplier
        control=AccountingService.get_chart_account_by_code("1100" if kind=="customer" else "2000")
        value=D(amount)
        lines=[dict(account_id=control.id,debit_amount=0 if kind=="customer" else value,credit_amount=value if kind=="customer" else 0,line_description=f"manual_gje:{kind}:{party.id}"),
            dict(account_id=self.cash.chart_account_id,debit_amount=value if kind=="customer" else 0,credit_amount=0 if kind=="customer" else value,line_description=f"manual_gje_offset:{kind}:{party.id}")]
        journal=AccountingService.create_journal_entry(entry_date=date.today(),reference_type=ReferenceType.MANUAL,reference_id=party.id,
            description="Legacy verified payment",created_by_id=self.user_id,lines=lines)
        party.current_balance-=value;self.cash.current_balance+=value if kind=="customer" else -value
        db.session.commit();return journal

    def test_verified_existing_journals_allocate_without_double_posting_and_can_reverse(self):
        self.purchase();sale=self.sale()
        for kind,invoice in (("supplier",Purchase.query.first()),("customer",db.session.get(Sale,sale["id"]))):
            journal=self.legacy(kind);before=self.snapshot()
            payload=dict(request_key=f"adopt-{kind}",journal_id=journal.id,account_id=self.cash.id,verification_note="Matched cash statement and party ledger",
                verified_cash_posting=True,allocations=[dict(invoice_id=invoice.id,amount="100")],**{f"{kind}_id":getattr(self,kind).id})
            result=Payments.adopt_journal(kind,payload,self.user_id)
            self.assertEqual(before[:6],self.snapshot()[:6]);self.ledger(kind)
            with self.assertRaisesRegex(ValueError,"already linked"):Payments.adopt_journal(kind,{**payload,"request_key":f"adopt-again-{kind}"},self.user_id)
            Payments.cancel(kind,result["id"],dict(request_key=f"reverse-{kind}",reason="Verified correction"),self.user_id)
            self.ledger(kind);self.assert_balanced()

    def test_unverified_or_ambiguous_journal_not_modified(self):
        purchase=self.purchase();journal=self.legacy("supplier")
        payload=dict(request_key="unverified",supplier_id=self.supplier.id,journal_id=journal.id,account_id=self.cash.id,
            verification_note="Evidence",allocations=[dict(invoice_id=purchase["id"],amount="100")])
        before=self.snapshot()
        with self.assertRaisesRegex(ValueError,"Verify historical"):Payments.adopt_journal("supplier",payload,self.user_id)
        self.assertEqual(before,self.snapshot())
        journal.lines[0].line_description="Ambiguous";db.session.commit()
        with self.assertRaisesRegex(ValueError,"tags"):Payments.adopt_journal("supplier",{**payload,"verified_cash_posting":True},self.user_id)
        self.assertEqual(db.session.get(Purchase,purchase["id"]).paid_amount,0)

    def test_overallocation_duplicate_invoice_and_missing_advance_confirmation_rollback(self):
        purchase=self.purchase();before=self.snapshot()
        for rows in ([dict(invoice_id=purchase["id"],amount="101")],
                     [dict(invoice_id=purchase["id"],amount="10"),dict(invoice_id=purchase["id"],amount="10")], []):
            with self.assertRaises(ValueError): self.pay("supplier","100",rows)
            self.assertEqual(before,self.snapshot());self.assertEqual(db.session.get(Purchase,purchase["id"]).paid_amount,0)

    def test_posting_failure_rolls_back_cash_invoice_party_and_idempotency(self):
        purchase=self.purchase();before=self.snapshot()
        with patch.object(AccountingService,"create_supplier_payment_entry",side_effect=RuntimeError("forced failure")):
            with self.assertRaises(RuntimeError):self.pay("supplier","100",[dict(invoice_id=purchase["id"],amount="100")])
        self.assertEqual(before,self.snapshot());self.assertEqual(db.session.get(Purchase,purchase["id"]).paid_amount,0)

    def test_second_bad_allocation_rolls_back_first(self):
        first=self.purchase();second=self.purchase();before=self.snapshot()
        with self.assertRaisesRegex(ValueError,"outstanding"):
            self.pay("supplier","100000",[dict(invoice_id=first["id"],amount="100"),dict(invoice_id=second["id"],amount="99900")])
        self.assertEqual(before,self.snapshot());self.assertEqual(db.session.get(Purchase,first["id"]).paid_amount,0)

    def test_api_admin_required_and_generic_journal_payment_bypass_blocked(self):
        client=self.app.test_client()
        for path in ("/api/payments/supplier","/api/payments/customer/1/cancel","/api/payments/customer/adopt-journal"):
            response=client.post(path,headers=self.headers("staff"),json={});self.assertEqual(response.status_code,403)
        for kind,side in (("supplier","debit"),("customer","credit")):
            before=self.snapshot()
            response=client.post("/api/accounts/general-journal-entry",headers=self.headers(),json=dict(ledger_type=kind,side=side,amount="10",entity_id=1))
            self.assertEqual(response.status_code,400);self.assertEqual(before,self.snapshot())
        for code in ("1100","2000"):
            response=client.post("/api/accounts/general-journal-entry",headers=self.headers(),json=dict(ledger_type="chart",side="credit",amount="10",account_id=ChartOfAccount.query.filter_by(account_code=code).one().id))
            self.assertEqual(response.status_code,400)

    def test_allocated_invoice_correction_is_blocked_until_reversal(self):
        purchase=self.purchase();payment=self.pay("supplier","100",[dict(invoice_id=purchase["id"],amount="100")])
        before=self.snapshot()
        with self.assertRaisesRegex(ValueError,"linked invoice payments"):
            PurchaseService.cancel_purchase(purchase["id"],test_uom.purchase_change_context(purchase["id"]),self.user_id)
        self.assertEqual(before,self.snapshot())
        Payments.cancel("supplier",payment["id"],dict(request_key="cancel",reason="Reconcile"),self.user_id)
        PurchaseService.cancel_purchase(purchase["id"],test_uom.purchase_change_context(purchase["id"]),self.user_id)
        self.assertEqual(self.supplier.current_balance,0);self.assertEqual(self.supplier.opening_balance,0);self.assert_balanced()

    def test_explicit_accounts_funds_and_party_mismatch_are_validated(self):
        purchase=self.purchase();before=self.snapshot()
        with self.assertRaisesRegex(ValueError,"account_id"):
            self.pay("supplier","100",[dict(invoice_id=purchase["id"],amount="100")],account_id=None)
        self.assertEqual(before,self.snapshot())
        self.cash.current_balance=0;db.session.commit();before=self.snapshot()
        with self.assertRaisesRegex(ValueError,"Insufficient"):
            self.pay("supplier","100",[dict(invoice_id=purchase["id"],amount="100")])
        self.assertEqual(before,self.snapshot())
        from app.models import Supplier
        other=Supplier(supplier_name="Other",opening_balance=0);db.session.add(other);db.session.commit()
        with self.assertRaisesRegex(ValueError,"another party"):
            self.pay("supplier","100",[dict(invoice_id=purchase["id"],amount="100")],supplier_id=other.id)

    def test_reversal_posting_failure_rolls_back_every_effect(self):
        purchase=self.purchase();payment=self.pay("supplier","100",[dict(invoice_id=purchase["id"],amount="100")])
        before=self.snapshot()
        with patch.object(AccountingService,"create_journal_entry",side_effect=RuntimeError("forced reversal failure")):
            with self.assertRaises(RuntimeError):Payments.cancel("supplier",payment["id"],dict(request_key="bad-reversal",reason="Correction"),self.user_id)
        self.assertEqual(before,self.snapshot());self.assertEqual(db.session.get(Purchase,purchase["id"]).paid_amount,100)
        self.assertIsNone(db.session.get(SupplierPayment,payment["id"]).cancelled_at)

    def test_bank_account_posting_and_customer_invoice_guard(self):
        from app.models import FinancialAccount, ChartAccountType
        chart=ChartOfAccount(account_code="1010",account_name="Bank",account_type=ChartAccountType.ASSET)
        db.session.add(chart);db.session.flush()
        bank=FinancialAccount(account_name="Bank",account_type="bank",chart_account_id=chart.id,opening_balance=0,current_balance=0)
        db.session.add(bank);db.session.commit()
        self.purchase();sale=self.sale();cash_before=self.cash.current_balance
        payment=self.pay("customer","100",[dict(invoice_id=sale["id"],amount="100")],account_id=bank.id)
        self.assertEqual(bank.current_balance,100);self.assertEqual(self.cash.current_balance,cash_before)
        with self.assertRaisesRegex(ValueError,"linked invoice payments"):
            SaleService.cancel_sale(sale["id"],test_uom.bill_change_context(sale["id"]),self.user_id)
        Payments.cancel("customer",payment["id"],dict(request_key="cancel-bank",reason="Incorrect bank receipt"),self.user_id)
        self.assertEqual(bank.current_balance,0);self.ledger("customer");self.assert_balanced()

    def test_note_update_and_legacy_invoice_ledger_reconstruction(self):
        purchase=self.purchase();invoice=db.session.get(Purchase,purchase["id"])
        # Exercise the existing no-audit ledger path without changing posted values.
        from app.models import PurchaseAudit
        PurchaseAudit.query.filter_by(purchase_id=invoice.id).delete();db.session.commit()
        payment=self.pay("supplier","100",[dict(invoice_id=invoice.id,amount="100")])
        self.ledger("supplier")

        updated=PurchaseService.update_purchase(invoice.id,{**test_uom.purchase_change_context(invoice.id),"notes":"Clarified reference"},self.user_id)
        self.assertEqual(updated["notes"],"Clarified reference")
        self.ledger("supplier")
        Payments.cancel("supplier",payment["id"],dict(request_key="reverse-legacy-invoice",reason="Correction"),self.user_id)
        self.ledger("supplier")

    def test_verify_existing_unallocated_payment_reuses_row_and_posting(self):
        from datetime import datetime, timezone
        for kind in ("customer", "supplier"):
            self.purchase();invoice=self.sale() if kind=="customer" else self.purchase()
            model, _, _, party_key, _=Payments.config(kind)
            payment=model(**{party_key:getattr(self,kind).id},account_id=self.cash.id,amount=D("100"),
                payment_date=datetime.now(timezone.utc),payment_method="cash",created_by_id=self.user_id)
            db.session.add(payment);db.session.flush()
            posting=AccountingService.create_customer_payment_entry if kind=="customer" else AccountingService.create_supplier_payment_entry
            journal=posting(payment,self.user_id)
            self.cash.current_balance+=100 if kind=="customer" else -100
            getattr(self,kind).current_balance-=100;db.session.commit()
            before=self.snapshot()
            result=Payments.adopt_journal(kind,dict(request_key=f"verify-existing-{kind}",journal_id=journal.id,
                **{party_key:getattr(self,kind).id},account_id=self.cash.id,verified_cash_posting=True,
                verification_note="Reconciled to original statement",allocations=[dict(invoice_id=invoice["id"],amount="100")]),self.user_id)
            self.assertEqual(result["id"],payment.id);self.assertEqual(before[:6],self.snapshot()[:6])
            self.assertEqual(before[8:],self.snapshot()[8:]);self.ledger(kind)

    def test_api_create_history_idempotency_and_reversal(self):
        self.purchase();sale=self.sale();client=self.app.test_client()
        payload=dict(request_key="api-receipt",customer_id=self.customer.id,account_id=self.cash.id,
            payment_date=date.today().isoformat(),amount="300",reference_number="BANK-REF",
            allocations=[dict(invoice_id=sale["id"],amount="300")])
        first=client.post("/api/payments/customer",headers=self.headers(),json=payload)
        self.assertEqual(first.status_code,201,first.get_json());before=self.snapshot()
        retry=client.post("/api/payments/customer",headers=self.headers(),json=payload)
        self.assertEqual(retry.get_json()["data"]["id"],first.get_json()["data"]["id"]);self.assertEqual(before,self.snapshot())
        history=client.get(f"/api/payments/customer/{self.customer.id}/context",headers=self.headers()).get_json()["data"]
        self.assertEqual(history["invoices"][0]["payment_status"],"paid")
        self.assertEqual(history["payments"][0]["reference_number"],"BANK-REF")
        id_=first.get_json()["data"]["id"]
        result=client.post(f"/api/payments/customer/{id_}/cancel",headers=self.headers(),json=dict(request_key="api-reverse",reason="Wrong receipt"))
        self.assertEqual(result.status_code,200,result.get_json());self.ledger("customer")

    def test_payment_account_cannot_post_to_profit_or_control_accounts(self):
        from app.models import FinancialAccount
        for code in ("4000","1100","1200"):
            chart=ChartOfAccount.query.filter_by(account_code=code).one()
            bad=FinancialAccount(account_name=f"Invalid {code}",account_type="bank",chart_account_id=chart.id,opening_balance=0,current_balance=0)
            db.session.add(bad);db.session.commit();before=self.snapshot()
            with self.assertRaisesRegex(ValueError,"own asset chart"):
                self.pay("customer","100",account_id=bad.id,allow_advance=True)
            self.assertEqual(before,self.snapshot())

    def test_return_and_payment_reversal_keep_settled_return_effects(self):
        from app.services.return_service import ReturnService
        purchase=self.purchase(purchase_items=[dict(item_id=self.item.id,quantity="20",selected_unit="kg",unit_cost="700")])
        payment=self.pay("supplier","1000",[dict(invoice_id=purchase["id"],amount="1000")])
        invoice=db.session.get(Purchase,purchase["id"])
        ReturnService.create("purchases",invoice.id,dict(request_key="return-after-payment",reason="Returned goods",settlement="outstanding",
            lines=[dict(line_id=invoice.purchase_items[0].id,quantity="1",unit="kg")]),self.user_id)
        stock=(self.item.stock_quantity,self.item.average_cost);profit=ReportService.get_profit_loss_report()
        Payments.cancel("supplier",payment["id"],dict(request_key="reverse-after-return",reason="Wrong payment"),self.user_id)
        self.assertEqual(invoice.balance_due,D("13300"));self.assertEqual(invoice.paid_amount,0)
        self.assertEqual(stock,(self.item.stock_quantity,self.item.average_cost));self.assertEqual(profit,ReportService.get_profit_loss_report())
        self.ledger("supplier");self.assert_balanced()

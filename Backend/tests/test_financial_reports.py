from datetime import date, datetime, timedelta, timezone
from decimal import Decimal as D
import unittest

from flask_jwt_extended import create_access_token

from app.models import (
    ChartAccountType,
    ChartOfAccount,
    FinancialAccount,
    FinancialAccountType,
    Item,
    JournalEntry,
    Purchase,
    Sale,
    db,
)
from app.services.accounting_service import AccountingService
from app.services.expense_service import ExpenseService
from app.services.financial_report_service import FinancialReportService
from app.services.payment_service import PaymentService
from app.services.return_service import ReturnService
from app.services.sale_service import SaleService
import test_uom


class FinancialReportsTests(unittest.TestCase):
    config_class = test_uom.TestConfig
    setUp = test_uom.CommerceTests.setUp
    tearDown = test_uom.CommerceTests.tearDown
    purchase = test_uom.CommerceTests.purchase
    sale = test_uom.CommerceTests.sale
    assert_balanced = test_uom.CommerceTests.assert_balanced

    def headers(self, role="admin"):
        token = create_access_token(
            identity=str(self.user_id), additional_claims={"role": role}
        )
        return {"Authorization": f"Bearer {token}"}

    def create_bank(self, code="1010", name="Meezan Bank", opening="5000.00"):
        chart = ChartOfAccount(
            account_code=code,
            account_name=name,
            account_type=ChartAccountType.ASSET,
            is_active=True,
        )
        db.session.add(chart)
        db.session.flush()
        bank = FinancialAccount(
            account_name=name,
            account_type=FinancialAccountType.BANK,
            chart_account_id=chart.id,
            opening_balance=D(opening),
            current_balance=D(opening),
        )
        db.session.add(bank)
        db.session.flush()
        if D(opening) > 0:
            AccountingService.create_opening_balance_entry(
                entity_type="financial_account",
                entity=bank,
                amount=D(opening),
                entry_date=date.today(),
                created_by_id=self.user_id,
            )
        db.session.commit()
        return bank

    def post_cash_opening(self):
        AccountingService.post_opening_balance(
            {
                "entity_type": "financial_account",
                "entity_id": self.cash.id,
                "amount": str(self.cash.opening_balance),
                "confirm_legacy_unposted": True,
            },
            self.user_id,
        )

    def test_profit_loss_returns_discounts_and_non_profit_transactions(self):
        client = self.app.test_client()
        self.post_cash_opening()
        bank = self.create_bank()

        # Purchase 50kg @ 1800/kg = 90,000 (average_cost = 1.8/g), partial cash paid 20,000
        self.purchase(paid_amount="20000.00", payment_account_id=self.cash.id)

        # Credit sale of 1kg @ 2500/kg with 200 discount -> subtotal 2500, discount 200, net 2300, COGS 1800
        sale = self.sale(
            rows=[{"item_id": self.item.id, "quantity": "1", "selected_unit": "kg", "unit_price": "2500"}],
            discount_amount="200.00",
        )
        # Sales return of 200g -> allocated amount = 2300 * 0.2 = 460, COGS reversed = 360
        sale_obj = db.session.get(Sale, sale["id"])
        ReturnService.create(
            "sales",
            sale_obj.id,
            {
                "request_key": "pl-ret-1",
                "reason": "Customer return",
                "settlement": "outstanding",
                "goods_received": True,
                "lines": [{"line_id": sale_obj.sale_items[0].id, "quantity": "200", "unit": "g", "condition": "sellable"}],
            },
            self.user_id,
        )

        # Operating expense 300
        exp_acc = ChartOfAccount.query.filter_by(account_code="6000").one()
        ExpenseService.create_expense(
            {
                "expense_date": date.today().isoformat(),
                "expense_category_account_id": exp_acc.id,
                "paid_from_account_id": self.cash.id,
                "amount": "300.00",
                "description": "Shop electricity",
            },
            self.user_id,
        )

        # Non-profit transactions MUST NOT distort P&L:
        # customer payment, supplier payment, cash/bank transfer, owner investment, owner withdrawal
        PaymentService.create(
            "customer",
            {
                "request_key": "pl-cpay-1",
                "customer_id": self.customer.id,
                "account_id": bank.id,
                "payment_date": date.today().isoformat(),
                "amount": "1000.00",
                "allocations": [{"invoice_id": sale_obj.id, "amount": "1000.00"}],
            },
            self.user_id,
        )
        AccountingService.post_cash_bank_transfer(
            {"from_account_id": self.cash.id, "to_account_id": bank.id, "amount": "5000.00"},
            self.user_id,
        )
        AccountingService.post_owner_investment(
            {"account_id": bank.id, "amount": "25000.00", "description": "Capital"},
            self.user_id,
        )
        AccountingService.post_owner_withdrawal(
            {"account_id": bank.id, "amount": "4000.00", "description": "Drawings"},
            self.user_id,
        )

        pnl = client.get("/api/reports/profit-loss", headers=self.headers()).get_json()["data"]
        # Gross sales = 2500, Returns = 460, Discounts = 200, Net sales = 1840 (no double counting!)
        self.assertEqual(D(pnl["gross_sales"]), D("2500.00"))
        self.assertEqual(D(pnl["sales_returns"]), D("460.00"))
        self.assertEqual(D(pnl["sales_discounts"]), D("200.00"))
        self.assertEqual(D(pnl["sales_returns_and_discounts"]), D("660.00"))
        self.assertEqual(D(pnl["net_sales"]), D("1840.00"))
        self.assertEqual(D(pnl["total_cogs"]), D("1440.00"))
        self.assertEqual(D(pnl["gross_profit"]), D("400.00"))
        self.assertEqual(D(pnl["operating_expenses"]), D("300.00"))
        self.assertEqual(D(pnl["net_profit"]), D("100.00"))
        self.assert_balanced()

    def test_balance_sheet_trial_balance_and_inventory_valuation_reconcile(self):
        client = self.app.test_client()
        self.post_cash_opening()
        bank = self.create_bank(opening="10000.00")

        # Purchase inventory (50kg @ 1800 = 90,000), pay 10,000 cash -> 80,000 AP
        purchase = self.purchase(paid_amount="10000.00", payment_account_id=self.cash.id)
        # Sale on credit (1kg @ 2500, COGS 1800 -> GP 700)
        sale = self.sale(rows=[{"item_id": self.item.id, "quantity": "1", "selected_unit": "kg", "unit_price": "2500"}])
        # Customer advance (unallocated 500) + Supplier advance (unallocated 600)
        PaymentService.create(
            "customer",
            {
                "request_key": "bs-cust-adv",
                "customer_id": self.customer.id,
                "account_id": bank.id,
                "payment_date": date.today().isoformat(),
                "amount": "500.00",
                "allow_advance": True,
            },
            self.user_id,
        )
        PaymentService.create(
            "supplier",
            {
                "request_key": "bs-supp-adv",
                "supplier_id": self.supplier.id,
                "account_id": bank.id,
                "payment_date": date.today().isoformat(),
                "amount": "600.00",
                "allow_advance": True,
            },
            self.user_id,
        )
        # Owner investment & withdrawal & operating expense
        AccountingService.post_owner_investment(
            {"account_id": bank.id, "amount": "20000.00"}, self.user_id
        )
        AccountingService.post_owner_withdrawal(
            {"account_id": bank.id, "amount": "3000.00"}, self.user_id
        )
        exp_acc = ChartOfAccount.query.filter_by(account_code="6000").one()
        ExpenseService.create_expense(
            {
                "expense_date": date.today().isoformat(),
                "expense_category_account_id": exp_acc.id,
                "paid_from_account_id": self.cash.id,
                "amount": "200.00",
                "description": "Rent",
            },
            self.user_id,
        )

        bs = client.get("/api/reports/balance-sheet", headers=self.headers()).get_json()["data"]
        self.assertTrue(bs["is_balanced"], bs)
        self.assertEqual(D(bs["difference"]), D("0.00"))
        self.assertEqual(D(bs["assets"]["total_assets"]), D(bs["liabilities_and_equity"]))
        # Advances properly separated on Balance Sheet
        self.assertEqual(D(bs["liabilities"]["customer_advances"]), D("500.00"))
        self.assertEqual(D(bs["assets"]["supplier_advances"]), D("600.00"))
        self.assertEqual(D(bs["assets"]["customer_receivables"]), D("2500.00"))
        self.assertEqual(D(bs["liabilities"]["supplier_payables"]), D("80000.00"))
        # Current Period Profit = 700 GP - 200 Rent = 500; Drawings = 3000
        self.assertEqual(D(bs["equity"]["current_period_profit_loss"]), D("500.00"))
        self.assertEqual(D(bs["equity"]["owner_drawings"]), D("3000.00"))
        # Inventory GL reconciles with Weighted Average Cost stock subledger (49kg * 1800 = 88,200)
        self.assertEqual(D(bs["assets"]["inventory_value"]), D("88200.00"))
        self.assertEqual(D(bs["inventory_reconciliation"]["difference"]), D("0.00"))

        # Trial Balance reconciles exactly
        tb = client.get("/api/reports/trial-balance", headers=self.headers()).get_json()["data"]
        self.assertTrue(tb["totals"]["is_balanced"])
        self.assertEqual(D(tb["totals"]["closing_debit"]), D(tb["totals"]["closing_credit"]))
        self.assertEqual(D(tb["totals"]["period_debit"]), D(tb["totals"]["period_credit"]))
        self.assertEqual(D(tb["totals"]["imbalance"]), D("0.00"))

    def test_cash_flow_statement_excludes_internal_transfers_and_reconciles(self):
        client = self.app.test_client()
        self.post_cash_opening()
        bank = self.create_bank(opening="5000.00")

        # Unpaid credit purchase & unpaid credit sale -> ZERO cash flow impact!
        self.purchase(paid_amount="0.00")
        self.sale(rows=[{"item_id": self.item.id, "quantity": "1", "selected_unit": "kg", "unit_price": "2500"}], paid_amount="0.00")

        # Cash sale (500)
        self.sale(
            rows=[{"item_id": self.item.id, "quantity": "200", "selected_unit": "g", "unit_price": "2500"}],
            paid_amount="500.00",
            payment_method="cash",
        )
        # Operating expense (150)
        exp_acc = ChartOfAccount.query.filter_by(account_code="6000").one()
        ExpenseService.create_expense(
            {
                "expense_date": date.today().isoformat(),
                "expense_category_account_id": exp_acc.id,
                "paid_from_account_id": self.cash.id,
                "amount": "150.00",
                "description": "Supplies",
            },
            self.user_id,
        )
        # Internal transfer Cash -> Bank (3000) -> MUST be excluded from consolidated net cash flow!
        AccountingService.post_cash_bank_transfer(
            {"from_account_id": self.cash.id, "to_account_id": bank.id, "amount": "3000.00"},
            self.user_id,
        )
        # Owner investment (10,000) & withdrawal (2,000) -> Financing
        AccountingService.post_owner_investment(
            {"account_id": bank.id, "amount": "10000.00"}, self.user_id
        )
        AccountingService.post_owner_withdrawal(
            {"account_id": bank.id, "amount": "2000.00"}, self.user_id
        )
        # Fixed Asset purchase (Investing outflow 4,000)
        fixed = ChartOfAccount(
            account_code="1500",
            account_name="Shop Equipment",
            account_type=ChartAccountType.ASSET,
            is_active=True,
        )
        db.session.add(fixed)
        db.session.commit()
        AccountingService.post_manual_journal_entry(
            {
                "description": "Bought weighing scale",
                "lines": [
                    {"account_id": fixed.id, "debit_amount": "4000.00", "credit_amount": "0.00"},
                    {"account_id": bank.chart_account_id, "debit_amount": "0.00", "credit_amount": "4000.00", "financial_account_id": bank.id},
                ],
            },
            self.user_id,
        )

        cf = client.get("/api/reports/cash-flow", headers=self.headers()).get_json()["data"]
        self.assertTrue(cf["is_reconciled"], cf)
        self.assertEqual(D(cf["operating"]["net"]), D("350.00"))  # +500 sale - 150 expense
        self.assertEqual(D(cf["investing"]["net"]), D("-4000.00"))  # -4000 equipment
        # Financing: +1,000,000 cash opening + 5,000 bank opening + 10,000 invest - 2,000 withdraw = 1,013,000
        self.assertEqual(D(cf["financing"]["net"]), D("1013000.00"))
        self.assertEqual(cf["internal_transfers_excluded"]["count"], 1)
        self.assertEqual(D(cf["internal_transfers_excluded"]["volume"]), D("3000.00"))
        self.assertEqual(D(cf["closing_cash"]), D(cf["cash_ledger_balance"]))

    def test_party_summary_ageing_statements_and_full_dataset_gl_totals(self):
        client = self.app.test_client()
        self.post_cash_opening()
        today = date.today()

        # Create purchase & 3 sales across different invoice ages (0 days, 20 days, 95 days)
        purchase = self.purchase(paid_amount="0.00")
        sale_current = self.sale(rows=[{"item_id": self.item.id, "quantity": "1", "selected_unit": "kg", "unit_price": "1000"}])
        sale_20d = self.sale(rows=[{"item_id": self.item.id, "quantity": "1", "selected_unit": "kg", "unit_price": "2000"}])
        sale_95d = self.sale(rows=[{"item_id": self.item.id, "quantity": "1", "selected_unit": "kg", "unit_price": "3000"}])

        # Move invoice & journal dates for ageing buckets
        test_uom.move_bill_date(sale_20d["id"], datetime.combine(today - timedelta(days=20), datetime.min.time(), tzinfo=timezone.utc))
        test_uom.move_bill_date(sale_95d["id"], datetime.combine(today - timedelta(days=95), datetime.min.time(), tzinfo=timezone.utc))
        db.session.commit()

        # Partial payment on 20-day bill (500) + unallocated advance (400)
        PaymentService.create(
            "customer",
            {
                "request_key": "age-pay-1",
                "customer_id": self.customer.id,
                "account_id": self.cash.id,
                "payment_date": today.isoformat(),
                "amount": "900.00",
                "allocations": [{"invoice_id": sale_20d["id"], "amount": "500.00"}],
                "allow_advance": True,
            },
            self.user_id,
        )

        party_resp = client.get(
            "/api/reports/parties",
            query_string={"kind": "customer", "as_of": today.isoformat()},
            headers=self.headers(),
        ).get_json()
        summary = party_resp["summary"]
        row = party_resp["data"][0]

        self.assertEqual(summary["ageing_basis"], "invoice_date")
        self.assertIn("without stored due dates", summary["due_date_limitation"])
        self.assertEqual(D(row["not_yet_due"]), D("1000.00"))
        self.assertEqual(D(row["days_1_30"]), D("1500.00"))
        self.assertEqual(D(row["over_90"]), D("3000.00"))
        self.assertEqual(D(row["outstanding_invoices"]), D("5500.00"))
        self.assertEqual(D(row["unallocated_advances"]), D("400.00"))
        self.assertEqual(D(row["net_balance"]), D("5100.00"))
        self.assertTrue(summary["reconciliation"]["is_reconciled"])
        self.assertEqual(D(summary["reconciliation"]["gl_control_balance"]), D("5100.00"))

        # Customer Statement reconciles closing balance
        stmt = client.get(
            f"/api/reports/parties/customer/{self.customer.id}/statement",
            headers=self.headers(),
        ).get_json()["data"]
        self.assertEqual(D(stmt["closing_balance"]), D("5100.00"))
        self.assertEqual(len(stmt["open_invoices"]), 3)

        # General Ledger report pagination (max 10/page) preserves full-dataset totals across pages
        gl_page1 = client.get(
            "/api/reports/general-ledger",
            query_string={"page": 1, "per_page": 100},
            headers=self.headers(),
        ).get_json()
        gl_page2 = client.get(
            "/api/reports/general-ledger",
            query_string={"page": 2, "per_page": 10},
            headers=self.headers(),
        ).get_json()
        self.assertEqual(gl_page1["pagination"]["per_page"], 10)
        self.assertGreater(gl_page1["summary"]["records"], 10)
        self.assertEqual(gl_page1["summary"], gl_page2["summary"])
        self.assertEqual(D(gl_page1["summary"]["total_debit"]), D(gl_page1["summary"]["total_credit"]))


if __name__ == "__main__":
    unittest.main()

"""Phase 5 Final Accounting Audit: Mandatory 7-Step Business Scenario,
Locked Period Protection, Period Audit History, and Historical Reconciliation.
Runs strictly in an isolated in-memory / disposable database.
"""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal as D
import unittest

from flask_jwt_extended import create_access_token

from app import create_app
from app.models import (
    ChartAccountType,
    ChartOfAccount,
    Customer,
    Expense,
    FinancialAccount,
    FinancialAccountType,
    Item,
    JournalEntry,
    Purchase,
    Sale,
    Supplier,
    User,
    UserRole,
    db,
)
from app.services.accounting_service import AccountingService
from app.services.expense_service import ExpenseService
from app.services.payment_service import PaymentService
from app.services.purchase_service import PurchaseService
from app.services.sale_service import SaleService
from app.services.uom_service import configuration, money
import test_uom


class Phase5AccountingAuditTests(unittest.TestCase):
    config_class = test_uom.TestConfig

    def setUp(self):
        self.app = create_app(self.config_class)
        self.ctx = self.app.app_context()
        self.ctx.push()
        db.create_all()

        admin = User(
            full_name="Audit Admin",
            email="audit-admin@test.local",
            password_hash="unused",
            role=UserRole.ADMIN,
        )
        db.session.add(admin)

        charts = {}
        for code, name, acc_type in [
            ("1000", "Cash", ChartAccountType.ASSET),
            ("1010", "Bank Account", ChartAccountType.ASSET),
            ("1100", "Accounts Receivable", ChartAccountType.ASSET),
            ("1200", "Inventory", ChartAccountType.ASSET),
            ("2000", "Accounts Payable", ChartAccountType.LIABILITY),
            ("3000", "Capital", ChartAccountType.EQUITY),
            ("3100", "Retained Earnings", ChartAccountType.EQUITY),
            ("3200", "Owner Drawings", ChartAccountType.EQUITY),
            ("3300", "Opening Balance Equity", ChartAccountType.EQUITY),
            ("4000", "Sales Revenue", ChartAccountType.INCOME),
            ("5000", "Cost of Goods Sold", ChartAccountType.COGS),
            ("6000", "Operating Expenses", ChartAccountType.EXPENSE),
        ]:
            acc = ChartOfAccount(
                account_code=code, account_name=name, account_type=acc_type, is_active=True
            )
            db.session.add(acc)
            charts[code] = acc
        db.session.flush()

        # Start from ZERO Cash and ZERO Bank for the exact mandatory business scenario.
        self.cash = FinancialAccount(
            account_name="Shop Cash",
            account_type=FinancialAccountType.CASH,
            chart_account_id=charts["1000"].id,
            opening_balance=D("0.00"),
            current_balance=D("0.00"),
        )
        self.bank = FinancialAccount(
            account_name="Shop Bank",
            account_type=FinancialAccountType.BANK,
            chart_account_id=charts["1010"].id,
            opening_balance=D("0.00"),
            current_balance=D("0.00"),
        )
        self.customer = Customer(full_name="Scenario Customer", opening_balance=D("0.00"))
        self.supplier = Supplier(supplier_name="Scenario Supplier", opening_balance=D("0.00"))
        self.item = Item(
            item_name="Almonds",
            sku="ALM-AUDIT-1",
            **configuration({}),
            average_cost=D("0"),
            purchase_price=D("700"),
            sale_price=D("900"),
            stock_quantity=D("0"),
            low_stock_threshold=D("1000"),
        )
        db.session.add_all([self.cash, self.bank, self.customer, self.supplier, self.item])
        db.session.commit()
        self.user_id = admin.id
        self.charts = {k: v.id for k, v in charts.items()}

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()

    def headers(self, role="admin"):
        token = create_access_token(
            identity=str(self.user_id), additional_claims={"role": role}
        )
        return {"Authorization": f"Bearer {token}"}

    def test_mandatory_seven_step_business_scenario_end_to_end(self):
        client = self.app.test_client()
        today = date.today().isoformat()

        # 1. Owner invests Rs 100,000 in Cash.
        r1 = client.post(
            "/api/accounts/owner-investment",
            headers=self.headers(),
            json={
                "request_key": "scen-1",
                "account_id": self.cash.id,
                "amount": "100000.00",
                "entry_date": today,
                "description": "Initial owner investment",
            },
        )
        self.assertEqual(r1.status_code, 201, r1.get_json())

        # 2. Purchase 20 kg of almonds at Rs 700/kg on credit (Rs 14,000).
        purchase = PurchaseService.create_purchase(
            {
                "supplier_id": self.supplier.id,
                "paid_amount": "0.00",
                "purchase_items": [
                    {
                        "item_id": self.item.id,
                        "quantity": "20",
                        "selected_unit": "kg",
                        "unit_cost": "700",
                    }
                ],
            },
            self.user_id,
        )

        # 3. Pay Rs 10,000 against the purchase invoice.
        PaymentService.create(
            "supplier",
            {
                "request_key": "scen-3",
                "supplier_id": self.supplier.id,
                "account_id": self.cash.id,
                "payment_date": today,
                "amount": "10000.00",
                "allocations": [{"invoice_id": purchase["id"], "amount": "10000.00"}],
            },
            self.user_id,
        )

        # 4. Sell 5 kg at Rs 900/kg on credit (Rs 4,500).
        sale = SaleService.create_sale(
            {
                "customer_id": self.customer.id,
                "paid_amount": "0.00",
                "sale_items": [
                    {
                        "item_id": self.item.id,
                        "quantity": "5",
                        "selected_unit": "kg",
                        "unit_price": "900",
                    }
                ],
            },
            self.user_id,
        )

        # 5. Receive Rs 3,000 against the sales bill.
        PaymentService.create(
            "customer",
            {
                "request_key": "scen-5",
                "customer_id": self.customer.id,
                "account_id": self.cash.id,
                "payment_date": today,
                "amount": "3000.00",
                "allocations": [{"invoice_id": sale["id"], "amount": "3000.00"}],
            },
            self.user_id,
        )

        # 6. Record a cash expense of Rs 500.
        ExpenseService.create_expense(
            {
                "expense_date": today,
                "expense_category_account_id": self.charts["6000"],
                "paid_from_account_id": self.cash.id,
                "amount": "500.00",
                "description": "Shop packaging expense",
            },
            self.user_id,
        )

        # 7. Transfer Rs 20,000 from Cash to Bank.
        r7 = client.post(
            "/api/accounts/transfers",
            headers=self.headers(),
            json={
                "request_key": "scen-7",
                "from_account_id": self.cash.id,
                "to_account_id": self.bank.id,
                "amount": "20000.00",
                "entry_date": today,
                "description": "Deposit cash into bank",
            },
        )
        self.assertEqual(r7.status_code, 201, r7.get_json())

        # --- Verify EVERY expected final result ---
        db.session.expire_all()
        cash = db.session.get(FinancialAccount, self.cash.id)
        bank = db.session.get(FinancialAccount, self.bank.id)
        customer = db.session.get(Customer, self.customer.id)
        supplier = db.session.get(Supplier, self.supplier.id)
        item = db.session.get(Item, self.item.id)
        sale_row = db.session.get(Sale, sale["id"])
        purchase_row = db.session.get(Purchase, purchase["id"])

        self.assertEqual(cash.current_balance, D("72500.00"))
        self.assertEqual(bank.current_balance, D("20000.00"))
        self.assertEqual(cash.current_balance + bank.current_balance, D("92500.00"))
        self.assertEqual(customer.current_balance, D("1500.00"))
        self.assertEqual(supplier.current_balance, D("4000.00"))
        self.assertEqual(sale_row.balance_due, D("1500.00"))
        self.assertEqual(sale_row.payment_status.value, "partial")
        self.assertEqual(purchase_row.balance_due, D("4000.00"))
        self.assertEqual(purchase_row.payment_status.value, "partial")

        # Remaining inventory: 15 kg (= 15,000 g), WAC = Rs 700/kg (= 0.7/g), Inventory value = Rs 10,500.
        self.assertEqual(item.stock_quantity, D("15000"))
        self.assertEqual(item.average_cost * D("1000"), D("700"))
        self.assertEqual(money(item.stock_quantity * item.average_cost), D("10500.00"))

        # Accounts Summary API
        summary = client.get("/api/accounts/summary", headers=self.headers()).get_json()["data"]
        self.assertEqual(D(summary["cash_balance"]), D("72500.00"))
        self.assertEqual(D(summary["bank_balance"]), D("20000.00"))
        self.assertEqual(D(summary["financial_balance"]), D("92500.00"))
        self.assertEqual(D(summary["receivables"]), D("1500.00"))
        self.assertEqual(D(summary["payables"]), D("4000.00"))

        # Profit & Loss Statement
        pnl = client.get("/api/reports/profit-loss", headers=self.headers()).get_json()["data"]
        self.assertEqual(D(pnl["net_sales"]), D("4500.00"))
        self.assertEqual(D(pnl["total_revenue"]), D("4500.00"))
        self.assertEqual(D(pnl["total_cogs"]), D("3500.00"))
        self.assertEqual(D(pnl["gross_profit"]), D("1000.00"))
        self.assertEqual(D(pnl["operating_expenses"]), D("500.00"))
        self.assertEqual(D(pnl["net_profit"]), D("500.00"))

        # Balance Sheet
        bs = client.get("/api/reports/balance-sheet", headers=self.headers()).get_json()["data"]
        self.assertTrue(bs["is_balanced"])
        self.assertEqual(D(bs["assets"]["cash_and_bank"]), D("92500.00"))
        self.assertEqual(D(bs["assets"]["customer_receivables"]), D("1500.00"))
        self.assertEqual(D(bs["assets"]["inventory_value"]), D("10500.00"))
        self.assertEqual(D(bs["assets"]["total_assets"]), D("104500.00"))
        self.assertEqual(D(bs["liabilities"]["supplier_payables"]), D("4000.00"))
        self.assertEqual(D(bs["liabilities"]["total_liabilities"]), D("4000.00"))
        self.assertEqual(D(bs["equity"]["owner_capital"]), D("100000.00"))
        self.assertEqual(D(bs["equity"]["current_period_profit_loss"]), D("500.00"))
        self.assertEqual(D(bs["equity"]["total_equity"]), D("100500.00"))
        self.assertEqual(D(bs["liabilities_and_equity"]), D("104500.00"))
        self.assertEqual(D(bs["inventory_reconciliation"]["difference"]), D("0.00"))

        # Trial Balance
        tb = client.get("/api/reports/trial-balance", headers=self.headers()).get_json()["data"]
        self.assertTrue(tb["totals"]["is_balanced"])
        self.assertEqual(D(tb["totals"]["closing_debit"]), D(tb["totals"]["closing_credit"]))

        # Direct Cash Flow Statement
        cf = client.get("/api/reports/cash-flow", headers=self.headers()).get_json()["data"]
        self.assertTrue(cf["is_reconciled"])
        self.assertEqual(D(cf["operating"]["net"]), D("-7500.00"))  # +3000 - 10000 - 500
        self.assertEqual(D(cf["investing"]["net"]), D("0.00"))
        self.assertEqual(D(cf["financing"]["net"]), D("100000.00"))
        self.assertEqual(D(cf["closing_cash"]), D("92500.00"))
        self.assertEqual(D(cf["cash_ledger_balance"]), D("92500.00"))
        self.assertEqual(cf["internal_transfers_excluded"]["count"], 1)
        self.assertEqual(D(cf["internal_transfers_excluded"]["volume"]), D("20000.00"))

        # Party Summaries & Statements
        cust_rep = client.get("/api/reports/parties?kind=customer", headers=self.headers()).get_json()
        self.assertTrue(cust_rep["summary"]["reconciliation"]["is_reconciled"])
        self.assertEqual(D(cust_rep["summary"]["net_balance"]), D("1500.00"))

        supp_rep = client.get("/api/reports/parties?kind=supplier", headers=self.headers()).get_json()
        self.assertTrue(supp_rep["summary"]["reconciliation"]["is_reconciled"])
        self.assertEqual(D(supp_rep["summary"]["net_balance"]), D("4000.00"))

        # Full Ledger Reconciliation (Trial Balance + Cash/Bank + AR + AP + Inventory)
        rec = client.get("/api/accounts/reconciliation", headers=self.headers()).get_json()["data"]
        self.assertTrue(rec["is_reconciled"], rec["discrepancies"])
        self.assertEqual(rec["discrepancy_count"], 0)
        self.assertTrue(rec["inventory"]["is_reconciled"])
        self.assertEqual(D(rec["inventory"]["gl_balance"]), D("10500.00"))

    def test_locked_accounting_period_blocks_historical_edits_cancellations_and_logs_audit(self):
        client = self.app.test_client()
        yesterday = date.today() - timedelta(days=1)
        yesterday_dt = datetime.combine(yesterday, datetime.min.time(), tzinfo=timezone.utc)

        # Fund cash and post transactions on yesterday.
        AccountingService.post_owner_investment(
            {"account_id": self.cash.id, "amount": "50000.00", "entry_date": yesterday.isoformat()},
            self.user_id,
        )
        transfer = AccountingService.post_cash_bank_transfer(
            {
                "from_account_id": self.cash.id,
                "to_account_id": self.bank.id,
                "amount": "5000.00",
                "entry_date": yesterday.isoformat(),
            },
            self.user_id,
        )
        purchase = PurchaseService.create_purchase(
            {
                "supplier_id": self.supplier.id,
                "paid_amount": "0.00",
                "purchase_items": [{"item_id": self.item.id, "quantity": "10", "selected_unit": "kg", "unit_cost": "700"}],
            },
            self.user_id,
        )
        # Backdate purchase & its journal to yesterday.
        p_obj = db.session.get(Purchase, purchase["id"])
        p_obj.purchase_date = yesterday_dt
        for j in p_obj.journal_entries:
            j.entry_date = yesterday
        expense = ExpenseService.create_expense(
            {
                "expense_date": yesterday.isoformat(),
                "expense_category_account_id": self.charts["6000"],
                "paid_from_account_id": self.cash.id,
                "amount": "200.00",
                "description": "Yesterday utility",
            },
            self.user_id,
        )
        db.session.commit()

        # Staff cannot create or lock periods.
        self.assertEqual(
            client.post(
                "/api/accounts/periods",
                headers=self.headers("staff"),
                json={"name": "Lock", "start_date": yesterday.isoformat(), "end_date": yesterday.isoformat(), "is_closed": True},
            ).status_code,
            403,
        )

        # Admin locks yesterday's period with audit reason.
        p_resp = client.post(
            "/api/accounts/periods",
            headers=self.headers(),
            json={
                "name": "Prior Day Lock",
                "start_date": yesterday.isoformat(),
                "end_date": yesterday.isoformat(),
                "is_closed": True,
                "reason": "Month-end close",
            },
        )
        self.assertEqual(p_resp.status_code, 201, p_resp.get_json())
        period = p_resp.get_json()["data"]
        self.assertEqual(len(period["audit_history"]), 1)
        self.assertEqual(period["audit_history"][0]["action"], "created_closed")
        self.assertEqual(period["audit_history"][0]["reason"], "Month-end close")

        # Even though today is open, cancelling/reversing transactions dated in the locked period MUST fail!
        with self.assertRaisesRegex(ValueError, "closed"):
            PurchaseService.cancel_purchase(
                purchase["id"], test_uom.purchase_change_context(purchase["id"]), self.user_id
            )
        with self.assertRaisesRegex(ValueError, "closed"):
            ExpenseService.cancel_expense(
                expense["id"], {"reason": "Wrong expense entry"}, self.user_id
            )
        with self.assertRaisesRegex(ValueError, "closed"):
            AccountingService.reverse_journal_entry(
                transfer["id"], {"reason": "Late reversal"}, self.user_id
            )

        # Admin reopens period with audit reason -> audit_history records change & reversal now succeeds.
        reopen = client.post(
            f"/api/accounts/periods/{period['id']}/reopen",
            headers=self.headers(),
            json={"reason": "Authorized audit correction"},
        )
        self.assertEqual(reopen.status_code, 200)
        reopen_data = reopen.get_json()["data"]
        self.assertEqual(len(reopen_data["audit_history"]), 2)
        self.assertEqual(reopen_data["audit_history"][1]["action"], "reopened")
        self.assertEqual(reopen_data["audit_history"][1]["reason"], "Authorized audit correction")

        rev = AccountingService.reverse_journal_entry(
            transfer["id"], {"reason": "Authorized correction"}, self.user_id
        )
        self.assertEqual(rev["reversed_entry_id"], transfer["id"])

    def test_historical_as_of_party_ageing_reconciles_with_historical_gl(self):
        client = self.app.test_client()
        today = date.today()
        yesterday = today - timedelta(days=1)

        AccountingService.post_owner_investment(
            {"account_id": self.cash.id, "amount": "50000.00", "entry_date": yesterday.isoformat()},
            self.user_id,
        )
        purchase = PurchaseService.create_purchase(
            {
                "supplier_id": self.supplier.id,
                "paid_amount": "0.00",
                "purchase_items": [{"item_id": self.item.id, "quantity": "10", "selected_unit": "kg", "unit_cost": "700"}],
            },
            self.user_id,
        )
        p_obj = db.session.get(Purchase, purchase["id"])
        p_obj.purchase_date = datetime.combine(yesterday, datetime.min.time(), tzinfo=timezone.utc)
        for j in p_obj.journal_entries:
            j.entry_date = yesterday

        sale = SaleService.create_sale(
            {
                "customer_id": self.customer.id,
                "paid_amount": "0.00",
                "sale_items": [{"item_id": self.item.id, "quantity": "2", "selected_unit": "kg", "unit_price": "1000"}],
            },
            self.user_id,
        )
        test_uom.move_bill_date(
            sale["id"], datetime.combine(yesterday, datetime.min.time(), tzinfo=timezone.utc)
        )
        db.session.commit()

        # Today customer pays Rs 800 against yesterday's Rs 2,000 bill.
        PaymentService.create(
            "customer",
            {
                "request_key": "hist-pay-1",
                "customer_id": self.customer.id,
                "account_id": self.cash.id,
                "payment_date": today.isoformat(),
                "amount": "800.00",
                "allocations": [{"invoice_id": sale["id"], "amount": "800.00"}],
            },
            self.user_id,
        )

        # As of yesterday: customer owed full Rs 2,000, reconciling with AR 1100 GL as of yesterday!
        hist = client.get(
            "/api/reports/parties",
            query_string={"kind": "customer", "as_of": yesterday.isoformat()},
            headers=self.headers(),
        ).get_json()
        self.assertTrue(hist["summary"]["reconciliation"]["is_reconciled"], hist["summary"])
        self.assertEqual(D(hist["summary"]["net_balance"]), D("2000.00"))
        self.assertEqual(D(hist["summary"]["reconciliation"]["gl_control_balance"]), D("2000.00"))

        # As of today: customer owes Rs 1,200, reconciling with AR 1100 GL today!
        curr = client.get(
            "/api/reports/parties",
            query_string={"kind": "customer", "as_of": today.isoformat()},
            headers=self.headers(),
        ).get_json()
        self.assertTrue(curr["summary"]["reconciliation"]["is_reconciled"], curr["summary"])
        self.assertEqual(D(curr["summary"]["net_balance"]), D("1200.00"))
        self.assertEqual(D(curr["summary"]["reconciliation"]["gl_control_balance"]), D("1200.00"))


if __name__ == "__main__":
    unittest.main()

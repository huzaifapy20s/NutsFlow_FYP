"""Create Cash and Bank Account without resetting existing balances."""

import argparse
from decimal import Decimal, InvalidOperation

from app import create_app
from app.models import ChartOfAccount, ChartAccountType, FinancialAccount, FinancialAccountType, db


def opening_balance(value: str) -> Decimal:
    try:
        amount = Decimal(value)
        if not amount.is_finite() or amount < 0 or amount != amount.quantize(Decimal("0.01")):
            raise ValueError
        return amount
    except (InvalidOperation, ValueError):
        raise argparse.ArgumentTypeError("Opening balance must be non-negative with at most two decimal places.")


def seed_accounts(cash_balance: Decimal = Decimal("0"), bank_balance: Decimal = Decimal("0")) -> list[FinancialAccount]:
    accounts = []
    for code, name, account_type, balance in [
        ("1000", "Cash", FinancialAccountType.CASH, cash_balance),
        ("1010", "Bank Account", FinancialAccountType.BANK, bank_balance),
    ]:
        chart = ChartOfAccount.query.filter_by(account_code=code).first()
        if chart is None:
            chart = ChartOfAccount(account_code=code, account_name=name, account_type=ChartAccountType.ASSET, is_active=True)
            db.session.add(chart)
            db.session.flush()
        if not chart.is_active or chart.account_type != ChartAccountType.ASSET:
            raise ValueError(f"Chart account {code} must be an active asset account.")
        account = FinancialAccount.query.filter_by(chart_account_id=chart.id).first()
        if account is None:
            account = FinancialAccount(
                account_name=name, account_type=account_type, chart_account_id=chart.id,
                opening_balance=balance, current_balance=balance, is_active=True,
            )
            db.session.add(account)
        elif not account.is_active or account.account_type != account_type:
            raise ValueError(f"The payment account linked to {code} must be active and of type {account_type.value}.")
        accounts.append(account)
    db.session.flush()
    return accounts


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cash-opening-balance", type=opening_balance, default=Decimal("0.00"))
    parser.add_argument("--bank-opening-balance", type=opening_balance, default=Decimal("0.00"))
    args = parser.parse_args()
    app = create_app()
    with app.app_context():
        try:
            accounts = seed_accounts(args.cash_opening_balance, args.bank_opening_balance)
            db.session.commit()
        except Exception:
            db.session.rollback()
            raise
        for account in accounts:
            print(f"{account.account_name}: id={account.id}, available balance={account.current_balance}")


if __name__ == "__main__":
    main()

Run seeds from the `Backend` directory with the project's Python environment.

```powershell
..\.venv\Scripts\python.exe -m app.seeds.seed_admin_user
```

The admin seed creates `admin@example.com` with the password `admin12345` and
the `admin` role. Admins can use all current
application features, including the admin-only accounting actions.

You can supply `ADMIN_EMAIL`, `ADMIN_NAME`, and `ADMIN_PASSWORD` as environment
variables before running the seed. Passwords must have at least six characters.
Credentials are stored using the application's password hashing service.

Running the seed again keeps the existing admin's password unchanged. If the
email belongs to an inactive or staff account, the seed stops without changing
that account; choose a different `ADMIN_EMAIL`.

Create the default Cash and Bank Account before recording paid purchases:

```powershell
..\.venv\Scripts\python.exe -m app.seeds.seed_financial_accounts --cash-opening-balance 100000 --bank-opening-balance 100000
```

The amounts above are demo opening funds. Supply the appropriate amounts for
your installation. Without these arguments, new accounts start at zero.
Running this seed again keeps existing accounts and balances unchanged.

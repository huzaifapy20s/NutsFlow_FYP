# NutsFlow ERP compact UI and pagination

Implemented and verified on 20 December 2026. This document covers the compact ERP redesign. Earlier UOM, receipt/POS and product-variant work is documented separately in [UOM_IMPLEMENTATION.md](UOM_IMPLEMENTATION.md) and [VARIANTS_IMPLEMENTATION.md](VARIANTS_IMPLEMENTATION.md).

## Completed changes

The existing React/Redux/Flask architecture, NutsFlow logo, navy/white/gold palette, routes and business workflows are retained. The audit found repeated large page banners, separate decorative financial summaries, multiple creation actions, fixed-width table content, long unbounded SKUs, oversized action triggers and client-side filtering of complete lists. Shared layout, table and listing components now address those causes throughout the ERP.

- Desktop sidebar is **200px expanded / 60px collapsed**. The arrow changes the actual content width; `nutsflow_sidebar_collapsed` in localStorage preserves the preference. Collapsed links have pointer and keyboard tooltips. Tablet/mobile navigation becomes a drawer with a backdrop, Escape handling, focus trapping and focus restoration. Reduced-motion preference is respected.
- Topbar is 48px on desktop. Standard page headings are about 52px, with the title and short subtitle together; standard KPI cards are about 60px. Spacing, controls, borders and typography share central tokens. Long text can wrap when needed.
- Items, Customers, Suppliers, Purchases, Bills and Expenses each have one compact creation action in the listing toolbar. Oversized header creation buttons and duplicate empty-state buttons were removed. Purchases uses **New Purchase**; Bills uses **New Sale** to open the existing POS. Catalog and ledger creation actions remain in their respective toolbars. Existing edit, delete/undo, view and print actions remain available.
- Accounts uses Chart, Financial, Customer and Supplier tabs. Product Catalog uses its four existing master-data tabs. Each tab has its own search, filters and bounded listing.
- Profit & Loss and Income Statement retain the complete financial statements, with comparison bars in the statement and compact headline metrics. Duplicate large dark summary cards were removed. Dashboard retains its chart and full-data metrics; its trend is fetched as daily aggregates rather than entire invoice lists.
- Long SKU values use ellipsis with the complete value in an accessible tooltip/title and a copy action. The stored SKU and aliases are unchanged. Inventory average cost is displayed per kg for weight products, with at most two decimal places; stored per-base-unit WAC and valuation calculations are unchanged. Count-based units retain their own basis.
- Tables use constrained column widths, wrapping and compact actions. On mobile, rows become labeled record cards containing every column. Forms and tables fit their containers; root horizontal overflow is not concealed with `overflow-x: hidden`.
- Ordinary pages have one natural document scroll. POS retains its viewport-based checkout layout and internal scrolling for a long cart. Long mobile record cards and forms can scroll vertically so fields remain accessible.
- Forms use shared modal focus/scroll handling, responsive sizing, Escape and focus restoration. Purchase quick variant/catalog creation remains nested and preserves the invoice draft. Transaction editors and invoice detail lines are never limited to ten.
- POS keeps search-only product results, inline weight/amount entry and cart editing, visible checkout, keyboard shortcuts and compact number/unit formatting. Receipt screen and print column bounds were regression-tested.

There was no separate Settings, Payments-list or Journals-list module in the existing router. Existing payment/journal histories remain available through the paginated ledgers; unrelated new modules were not introduced.

## Pagination and API contract

Primary listing responses default to **10 records**, with a server maximum of 10 even when a larger `per_page` or `limit` is requested. Positive page/size validation returns HTTP 400 for invalid values. Pages beyond the last page are clamped; an empty dataset returns page 1, zero records and zero total pages.

Search/filter/sort runs over the applicable full dataset before slicing. Search/filter/sort changes, including clearing a search, reset the frontend to page 1. Sorting includes a stable tie-breaker. Successful writes invalidate mounted listings so totals and page clamps refresh after changes. Loading, empty and error states are shared.

| Listing | API |
|---|---|
| Items | `/api/items` |
| Customers / Suppliers | `/api/customers`, `/api/suppliers` |
| Purchases / Bills | `/api/purchases`, `/api/sales` |
| Expenses | `/api/expenses` |
| Catalog Categories / Parent Products / Varieties / Grades | `/api/catalog/categories`, `/api/catalog/products`, `/api/catalog/varieties`, `/api/catalog/grades` |
| Chart / Financial Accounts | `/api/accounts/chart-of-accounts`, `/api/accounts/financial-accounts` |
| Customer / Supplier account tabs | Customer/supplier endpoints above |
| Customer / Supplier / General Ledger | `/api/accounts/customer-ledger/<id>`, `/api/accounts/supplier-ledger/<id>`, `/api/accounts/general-ledger/<id>` |
| Stock / Sales / Product Analysis / Best Selling reports | `/api/reports/stock`, `/api/reports/sales`, `/api/reports/products`, `/api/reports/best-selling` |
| Dashboard low stock | `/api/dashboard/low-stock` |
| Item movement history / SKU correction audit | `/api/items/<id>/movements`, `/api/items/<id>/sku-history` |

Standard lists return the existing `status`, `message` and `data` fields, plus top-level `pagination` and `summary`. Example metadata for the first of 27 matching records:

```json
{
  "pagination": {
    "page": 1,
    "per_page": 10,
    "total_records": 27,
    "total_pages": 3,
    "has_next": true,
    "has_previous": false
  }
}
```

Lists accept `page`, `per_page`, `search` (`q` also supported), and endpoint-specific allowlisted `sort_by`, `sort_order` and filters. SQL listings use count/offset/limit and eager-load displayed relationships. Inventory search includes variant attributes and old SKU aliases. Parent-group totals use all matching variants, while a page still contains at most ten primary variant records.

Summary values are calculated before page slicing. Filtered stock quantities remain grouped by compatible unit; kg and boxes are never added together. Inventory/WAC value, sales, purchases, outstanding balances, expense totals and report totals do not become page subtotals. Dashboard and Accounts global summaries remain independent of an individual listing page.

Ledger entries remain under `data.ledger_entries`, with top-level pagination. Existing chronological running balances and full debit/credit/closing totals are retained; filtered totals are additional fields, independent of page and display sort. Filtering does not recalculate a historical running balance from only visible rows.

**Lookup exceptions:** transaction dropdowns and POS explicitly request `lookup=true` where supported. `/api/catalog/lookup` remains a complete reference lookup. Invoice lines, cart rows, complete financial statements and chart aggregate points are not paginated as primary lists. These exceptions preserve existing transaction selection and calculations.

Additional read-only endpoints:

- `/api/accounts/summary`: full account counts and balances.
- `/api/dashboard/trend`: bounded daily sales/purchase aggregates for the existing chart.

No commerce posting, stock deduction, journal balancing, payment, authentication or receipt calculations were replaced for pagination.

## Verification executed

| Check | Result |
|---|---|
| Frontend `npm run lint` | Passed, **0 errors / 0 warnings** |
| Frontend `npm test` | **15 passed**, including display-only WAC conversion, mixed units, exact UOM calculations, SKU search and number formatting |
| Frontend `npm run build` | Passed; 2,403 modules, final JS about 969.90 kB / 273.02 kB gzip |
| Backend `unittest discover`, PostgreSQL enabled | **106 passed**, 74.253 seconds; includes existing UOM/variant/commerce tests and 16 SQLite/PostgreSQL pagination cases |
| Full browser route matrix | **19 routes × 8 resolutions × 2 sidebar states = 304 checks**, passed with no captured browser exceptions or console errors |
| Browser interaction suite | Passed: sidebar persistence/content width/tooltips, mobile drawer focus, pagination/search-clear/filter resets, stable summaries, full SKU copying, five form dialogs, 12-line purchase, staff restrictions and responsive login |
| Existing POS regression browser check | Passed seven resolutions, inline entry/edit, amount and actual weight, exact payment, keyboard save and 15-line cart with internal scrolling |
| Receipt regression browser check | Passed screen and print: no text outside quantity/rate columns and no table overflow |
| Purchase/variant browser regression | Passed quick grade creation, generated SKU, zero-stock variant creation, automatic line selection, preserved supplier/quantity/notes and duplicate reuse |
| Configured database authenticated API smoke | **28 GET endpoints passed**, including page-size cap, out-of-range clamp, reports, ledgers, movements and admin SKU audit; no writes |
| `git diff --check` | Passed; Git may print existing LF/CRLF conversion notices |

Resolutions: **1920×1080, 1600×900, 1440×900, 1366×768, 1280×720, 1024×768, 768×1024, 390×844**. The route matrix compares root/container `scrollWidth` with `clientWidth`, inspects tables/forms/sections, and asserts no listing exceeds ten primary records. Desktop screenshots were also visually inspected. The browser fixtures include 27 records, long SKUs/product names, variants and large monetary amounts. Backend tests cover empty results, invalid paging, full totals, aliases, all catalog types, deterministic navigation, filtered/sorted ledgers and deleting/deactivating the last record of a page.

Browser API traffic is intercepted with isolated fixtures: browser POST/PUT/DELETE actions do not write actual business records. Real API behavior is covered by the backend suites in SQLite and disposable PostgreSQL schemas, plus the read-only configured-database smoke check. PostgreSQL tests clean up only their uniquely named test schemas.

## Before/after screenshots

Captured before implementation for five existing screens; final captures cover all 19 reviewed routes, desktop/mobile and collapsed desktop sidebar. Images use fixture data, not private business records.

| Page | Before | After | Mobile |
|---|---|---|---|
| Items | [Before](docs/ui-review/before/items.png) | [After](docs/ui-review/after/items-1366.png) | [Mobile](docs/ui-review/after/items-390.png) |
| Customers | [Before](docs/ui-review/before/customers.png) | [After](docs/ui-review/after/customers-1366.png) | [Mobile](docs/ui-review/after/customers-390.png) |
| Accounts | [Before](docs/ui-review/before/accounts.png) | [After](docs/ui-review/after/accounts-1366.png) | [Mobile](docs/ui-review/after/accounts-390.png) |
| Dashboard | [Before](docs/ui-review/before/dashboard.png) | [After](docs/ui-review/after/dashboard-1366.png) | [Mobile](docs/ui-review/after/dashboard-390.png) |
| Stock Report | [Before](docs/ui-review/before/reports-stock.png) | [After](docs/ui-review/after/reports-stock-1366.png) | [Mobile](docs/ui-review/after/reports-stock-390.png) |

Also see [collapsed Items](docs/ui-review/after/items-1366-collapsed.png), [POS](docs/ui-review/after/sales-pos-1366.png), [bill receipt](docs/ui-review/after/bills-1-1366.png), [purchase editor](docs/ui-review/after/purchase-twelve-lines-1366.png), [mobile purchase editor](docs/ui-review/after/purchase-twelve-lines-390.png), and the machine-readable [latest POS responsive results](docs/ui-review/after/pos-measurements.json).

## Files created for this redesign

Paths sharing a prefix are grouped below; earlier UOM/variant additions are listed in their own implementation documents.

- Backend: `app/utils/pagination.py`; `app/services/listing_service.py`; `app/services/report_listing_service.py`; `tests/test_pagination.py`; `tests/test_postgres_pagination.py`.
- Frontend common components: `src/components/common/CompactPageHeader.jsx`, `CompactStatsCard.jsx`, `SearchToolbar.jsx`, `Pagination.jsx`, `PagedDataTable.jsx`, `ListFeedback.jsx`, `ResponsiveTable.jsx`, `SkuText.jsx`, `ModalFrame.jsx`.
- Frontend workspaces: `src/components/AccountWorkspace.jsx`, `CatalogWorkspace.jsx`, `ReportWorkspace.jsx`, `FinancialWorkspace.jsx`.
- Frontend data/presentation: `src/hooks/useServerList.js`, `src/utils/presentation.js`.
- Browser verification: `Frontend/scripts/ui-review.cjs`; screenshots and JSON results under `docs/ui-review/`.
- Handover: `UI_REDESIGN_IMPLEMENTATION.md`.

## Files modified for this redesign

- Backend `app/api/`: `account_routes.py`, `catalog_routes.py`, `customer_routes.py`, `dashboard_routes.py`, `expense_routes.py`, `item_routes.py`, `purchase_routes.py`, `report_routes.py`, `sale_routes.py`, `supplier_routes.py`.
- Backend `app/utils/api_response.py` adds optional response metadata while retaining the existing envelope.
- Frontend shell: `index.html`, `package.json`, `src/index.css`, `src/layouts/AppLayout.jsx`, `src/components/layout/Sidebar.jsx`, `Topbar.jsx`.
- Frontend reusable UI: `src/components/ActionMenu.jsx`, `common/DataTable.jsx`, `common/StatCard.jsx`, `CatalogRecordEditor.jsx`, `VariantFilters.jsx`, `VariantForm.jsx`.
- Frontend API/state: `src/api/axiosClient.js`; `src/features/accounts/accountsSlice.js`, `customers/customersSlice.js`, `items/itemsSlice.js`, `purchases/purchasesSlice.js`, `reports/reportsSlice.js`, `suppliers/suppliersSlice.js`.
- Frontend operational pages: `src/pages/accounts/AccountsPage.jsx`, `GeneralLedgerPage.jsx`; `auth/LoginPage.jsx`; `bills/BillDetailView.jsx`, `BillDetailsPage.jsx`, `BillEditPage.jsx`; `customers/CustomerPage.jsx`; `dashboard/DashboardPage.jsx`; `expenses/ExpensePage.jsx`; `items/ItemPage.jsx`, `CatalogPage.jsx`; `purchases/PurchasePage.jsx`; `suppliers/SupplierPage.jsx`.
- Frontend report pages: `src/pages/reports/StockReportPage.jsx`, `SalesReportPage.jsx`, `BestSellingPage.jsx`, `ProductReportPage.jsx`, `ProfitLossPage.jsx`, `IncomeStatementPage.jsx`.
- Frontend `src/utils/catalog.test.js` adds display-only cost and mixed-unit summary assertions.

Existing POS/UOM/variant changes remain in the working tree. No unrelated existing edits were reverted or database records reset.

## Startup and rerunning checks

From the repository root, start the backend in one PowerShell terminal:

```powershell
Set-Location Backend
..\.venv\Scripts\python.exe -m flask --app app:create_app run --host 127.0.0.1 --port 5000
```

Start the frontend from another terminal at the repository root:

```powershell
Set-Location Frontend
npm run dev -- --host 127.0.0.1
```

Use the existing configured environment and dependencies. If dependencies are missing, install the repository's requirements/npm lockfile using the existing project setup. Restart the backend to load the updated list response contract and refresh the browser.

Frontend verification, from `Frontend`:

```powershell
npm run lint
npm test
npm run build
# Requires Vite on 127.0.0.1:5173 and Chrome installed.
npm run test:ui
```

The UI script uses Node's built-in WebSocket, a separate Chrome profile and port 9241. Set `CHROME_PATH` if Chrome is installed elsewhere. It adds no browser-testing package dependency. `node scripts/ui-review.cjs flows` reruns only the interaction suite. The earlier POS/variant regression scripts used during this session reside in the ignored local `node_modules/.cache/pos-review/` directory; the shared ERP matrix/interaction suite is tracked.

Backend verification, from `Backend`:

```powershell
$env:NUTSFLOW_TEST_POSTGRES = '1'
..\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

PostgreSQL verification needs permission to create/drop isolated test schemas in the configured server. Without that environment flag, PostgreSQL-only cases skip.

**No database migration is required for this UI/pagination redesign.** There is no new schema revision, data reset or backfill command for this task. The earlier UOM and variant migration instructions remain in their respective documents.

## Remaining limitations and existing issues

- Mobile record cards and long forms need natural vertical scrolling to expose all fields. At small laptop heights, the pagination footer may require a short document scroll; no records or controls are clipped.
- Some existing ledger and analytical-report services build complete histories/aggregations on the server before filtering/pagination to preserve their financial calculations. Responses are bounded, but very large histories still need a future SQL/window-aggregation optimization. Transaction reference lookups intentionally remain complete.
- Build succeeds with existing warnings about a JavaScript chunk over 500 kB and stale Browserslist data. No unrelated dependency upgrades or bundler restructuring were introduced.
- Backend tests/smoke checks emit existing SQLAlchemy legacy-query and configured short JWT-secret warnings. Secrets were not changed by a UI task.
- The pre-existing `financial_accounts.account_type` column mismatch for the ASSET enum remains as documented in `VARIANTS_IMPLEMENTATION.md`; this redesign does not change account types or the database schema.
- Headless Chrome verifies the stated layouts and interactions. Physical thermal-printer output and real mobile assistive-technology testing were not performed.

### POS spacing follow-up

Removed the idle ?Ready for the next item? panel. The current bill now begins directly below search when no item is selected; selecting an item still opens the inline editor. Removed the unused placeholder CSS and icon import. Frontend lint and production build passed; the updated POS passed 16 viewport/sidebar checks. The earlier complete ERP matrix remains the 304-check run described above.

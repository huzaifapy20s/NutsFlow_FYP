import { Fragment, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  AlertTriangle,
  ArrowUpRight,
  CheckCircle2,
  CircleDollarSign,
  FileText,
  Landmark,
  ReceiptText,
  Scale,
  TrendingUp,
  WalletCards,
} from "lucide-react";
import axiosClient from "../../api/axiosClient";
import useServerList from "../../hooks/useServerList";
import { formatCurrency, formatDate, formatDecimal } from "../../utils/formatters";
import CompactStatsCard from "../common/CompactStatsCard";
import ResponsiveTable from "../common/ResponsiveTable";
import SearchToolbar from "../common/SearchToolbar";
import PagedDataTable from "../common/PagedDataTable";
import PartyStatementModal from "./PartyStatementModal";

const TX_TYPE_OPTIONS = [
  ["", "All types"],
  ["sale", "Sale / Bill"],
  ["purchase", "Purchase"],
  ["expense", "Expense"],
  ["customer_payment", "Customer Payment"],
  ["supplier_payment", "Supplier Payment"],
  ["cash_transfer", "Transfer Money"],
  ["owner_investment", "Owner Investment"],
  ["owner_withdrawal", "Owner Withdrawal"],
  ["opening_balance", "Opening Balance"],
  ["adjustment", "Accounting Adjustment"],
  ["manual_journal", "Journal Entry"],
  ["reversal", "Reversal"],
];

export function ProfitAndLossPanel({ data, statement = false, rangeLabel }) {
  if (!data) return null;
  const grossSales = Number(data.gross_sales || 0);
  const returnsDiscounts = Number(data.sales_returns_and_discounts || 0);
  const netSales = Number(data.net_sales ?? data.total_revenue ?? 0);
  const cogs = Number(data.total_cogs || 0);
  const grossProfit = Number(data.gross_profit || 0);
  const opExp = Number(data.operating_expenses ?? data.total_expenses ?? 0);
  const otherInc = Number(data.other_income || 0);
  const otherExp = Number(data.other_expenses || 0);
  const netProfit = Number(data.net_profit || 0);

  const ratios = [
    ["Gross Margin", netSales > 0 ? (grossProfit / netSales) * 100 : 0],
    ["Net Margin", netSales > 0 ? (netProfit / netSales) * 100 : 0],
    ["Expense Ratio", netSales > 0 ? (opExp / netSales) * 100 : 0],
  ];

  const rows = [
    ["Gross Sales", grossSales, false],
    [
      `Less: Sales Returns (${formatCurrency(data.sales_returns || 0)}) & Discounts (${formatCurrency(data.sales_discounts || 0)})`,
      -returnsDiscounts,
      false,
    ],
    ["Net Sales", netSales, true],
    ["Less: Cost of Goods Sold (COGS)", -cogs, false],
    ["Gross Profit", grossProfit, true],
    ["Less: Operating Expenses", -opExp, false],
    ...(otherInc || otherExp
      ? [
          ["Other Income", otherInc, false],
          ["Less: Other Expenses", -otherExp, false],
        ]
      : []),
    [netProfit < 0 ? "Net Loss" : "Net Profit", netProfit, true],
  ];

  const opExpAccounts = data.breakdown?.operating_expense_accounts || [];

  return (
    <div className="space-y-3">
      <section className="stats-grid">
        <CompactStatsCard title="Net Sales" value={formatCurrency(netSales)} helper={`Gross: ${formatCurrency(grossSales)}`} icon={CircleDollarSign} />
        <CompactStatsCard title="Cost of Goods Sold" value={formatCurrency(cogs)} icon={WalletCards} />
        <CompactStatsCard title="Operating Expenses" value={formatCurrency(opExp)} icon={ReceiptText} />
        <CompactStatsCard
          title={netProfit < 0 ? "Net Loss" : "Net Profit"}
          value={formatCurrency(netProfit)}
          helper={`Gross Profit: ${formatCurrency(grossProfit)}`}
          icon={TrendingUp}
          accent
        />
      </section>

      <section className="panel">
        <div className="panel-heading">
          <h2>{statement ? "Income Statement" : "Profit & Loss Statement"}</h2>
          <span className="toolbar-count">{rangeLabel}</span>
        </div>
        <ResponsiveTable>
          <table>
            <thead>
              <tr>
                <th>Particulars</th>
                <th className="text-right">Amount</th>
              </tr>
            </thead>
            <tbody>
              {rows.map(([label, value, isSubtotal]) => (
                <tr key={label} className={isSubtotal ? "bg-slate-50 font-semibold" : ""}>
                  <td className={isSubtotal ? "font-semibold text-slate-950" : "text-slate-700"}>{label}</td>
                  <td className={`cell-numeric ${isSubtotal ? "font-bold" : ""} ${value < 0 && isSubtotal ? "text-rose-700" : ""}`}>
                    {formatCurrency(value)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </ResponsiveTable>

        {opExpAccounts.length > 0 && (
          <details className="mt-3 text-xs">
            <summary className="cursor-pointer font-semibold text-slate-700">
              Operating Expense Breakdown ({opExpAccounts.length} accounts)
            </summary>
            <div className="mt-2">
              <ResponsiveTable>
                <table>
                  <thead>
                    <tr>
                      <th>Code</th>
                      <th>Expense Account</th>
                      <th className="text-right">Amount</th>
                    </tr>
                  </thead>
                  <tbody>
                    {opExpAccounts.map((acc) => (
                      <tr key={acc.account_id}>
                        <td className="font-mono">{acc.account_code}</td>
                        <td>
                          <Link className="underline text-slate-800" to={`/accounts/general-ledger/${acc.account_id}?type=chart`}>
                            {acc.account_name}
                          </Link>
                        </td>
                        <td className="cell-numeric">{formatCurrency(acc.amount)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </ResponsiveTable>
            </div>
          </details>
        )}

        <div className="financial-ratios">
          {ratios.map(([label, value]) => (
            <span key={label}>
              {label}{" "}
              <strong className={value < 0 ? "text-rose-700" : ""}>
                {formatDecimal(value, { maximumFractionDigits: 1 })}%
              </strong>
            </span>
          ))}
        </div>
      </section>
    </div>
  );
}

export function BalanceSheetPanel({ data }) {
  if (!data) return null;
  const a = data.assets || {};
  const l = data.liabilities || {};
  const e = data.equity || {};

  return (
    <div className="space-y-3">
      <section className="stats-grid">
        <CompactStatsCard title="Total Assets" value={formatCurrency(a.total_assets)} icon={Landmark} accent />
        <CompactStatsCard title="Total Liabilities" value={formatCurrency(l.total_liabilities)} icon={ReceiptText} />
        <CompactStatsCard title="Total Equity" value={formatCurrency(e.total_equity)} icon={TrendingUp} />
        <CompactStatsCard
          title="Equation Status"
          value={data.is_balanced ? "Balanced" : `Diff: ${formatCurrency(data.difference)}`}
          helper={`As of ${formatDate(data.as_of)}`}
          icon={Scale}
        />
      </section>

      {!data.is_balanced && (
        <div role="alert" className="flex items-center gap-2 rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs text-rose-800">
          <AlertTriangle size={15} />
          <span>
            Balance Sheet out of balance by <strong>{formatCurrency(data.difference)}</strong>. No artificial balancing entry was created; check Ledger Reconciliation.
          </span>
        </div>
      )}

      {(data.reconciliation_notes || []).length > 0 && (
        <div className="rounded-xl border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-xs text-amber-900 space-y-1">
          {data.reconciliation_notes.map((note, idx) => (
            <p key={idx}>{note}</p>
          ))}
        </div>
      )}

      <div className="grid gap-3 lg:grid-cols-2">
        <section className="panel">
          <div className="panel-heading">
            <h2>Assets</h2>
            <span className="toolbar-count">As of {formatDate(data.as_of)}</span>
          </div>
          <ResponsiveTable>
            <table>
              <tbody>
                <tr><td>Cash and Bank</td><td className="cell-numeric">{formatCurrency(a.cash_and_bank)}</td></tr>
                <tr><td>Customer Receivables</td><td className="cell-numeric">{formatCurrency(a.customer_receivables)}</td></tr>
                <tr><td>Inventory Value (GL)</td><td className="cell-numeric">{formatCurrency(a.inventory_value)}</td></tr>
                <tr><td>Supplier Advances</td><td className="cell-numeric">{formatCurrency(a.supplier_advances)}</td></tr>
                <tr><td>Other Assets</td><td className="cell-numeric">{formatCurrency(a.other_assets)}</td></tr>
                <tr className="bg-slate-50 font-bold">
                  <td>Total Assets</td>
                  <td className="cell-numeric">{formatCurrency(a.total_assets)}</td>
                </tr>
              </tbody>
            </table>
          </ResponsiveTable>
        </section>

        <section className="panel">
          <div className="panel-heading">
            <h2>Liabilities &amp; Equity</h2>
            <span className="toolbar-count">
              {data.is_balanced ? "Assets = Liabilities + Equity" : "Discrepancy detected"}
            </span>
          </div>
          <ResponsiveTable>
            <table>
              <tbody>
                <tr className="bg-slate-50/70"><td colSpan={2} className="text-xs font-semibold uppercase text-slate-500">Liabilities</td></tr>
                <tr><td>Supplier Payables</td><td className="cell-numeric">{formatCurrency(l.supplier_payables)}</td></tr>
                <tr><td>Customer Advances</td><td className="cell-numeric">{formatCurrency(l.customer_advances)}</td></tr>
                <tr><td>Other Liabilities</td><td className="cell-numeric">{formatCurrency(l.other_liabilities)}</td></tr>
                <tr className="bg-slate-50 font-semibold">
                  <td>Total Liabilities</td>
                  <td className="cell-numeric">{formatCurrency(l.total_liabilities)}</td>
                </tr>
                <tr className="bg-slate-50/70"><td colSpan={2} className="text-xs font-semibold uppercase text-slate-500">Equity</td></tr>
                <tr><td>Owner Capital</td><td className="cell-numeric">{formatCurrency(e.owner_capital)}</td></tr>
                <tr><td>Retained Earnings</td><td className="cell-numeric">{formatCurrency(e.retained_earnings)}</td></tr>
                <tr><td>Current Period Profit / Loss</td><td className="cell-numeric">{formatCurrency(e.current_period_profit_loss)}</td></tr>
                <tr><td>Less: Owner Drawings</td><td className="cell-numeric">{formatCurrency(-Number(e.owner_drawings || 0))}</td></tr>
                <tr className="bg-slate-50 font-semibold">
                  <td>Total Equity</td>
                  <td className="cell-numeric">{formatCurrency(e.total_equity)}</td>
                </tr>
                <tr className="bg-slate-100 font-bold">
                  <td>Total Liabilities + Equity</td>
                  <td className="cell-numeric">{formatCurrency(data.liabilities_and_equity)}</td>
                </tr>
              </tbody>
            </table>
          </ResponsiveTable>
        </section>
      </div>
    </div>
  );
}

export function TrialBalancePanel({ data, rangeLabel }) {
  if (!data) return null;
  const t = data.totals || {};
  const rows = data.rows || [];

  return (
    <div className="space-y-3">
      <section className="stats-grid">
        <CompactStatsCard title="Period Debit" value={formatCurrency(t.period_debit)} icon={TrendingUp} />
        <CompactStatsCard title="Period Credit" value={formatCurrency(t.period_credit)} icon={WalletCards} />
        <CompactStatsCard title="Closing Debit" value={formatCurrency(t.closing_debit)} icon={CircleDollarSign} />
        <CompactStatsCard
          title="Trial Balance"
          value={t.is_balanced ? "Balanced" : `Diff: ${formatCurrency(t.imbalance)}`}
          helper={`Closing Credit: ${formatCurrency(t.closing_credit)}`}
          icon={Scale}
          accent
        />
      </section>

      {!t.is_balanced && (
        <div role="alert" className="flex items-center gap-2 rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs text-rose-800">
          <AlertTriangle size={15} />
          <span>Trial Balance imbalance detected: {formatCurrency(t.imbalance)}.</span>
        </div>
      )}

      <section className="panel">
        <div className="panel-heading">
          <h2>Trial Balance</h2>
          <span className="toolbar-count">{rangeLabel} • {rows.length} active accounts</span>
        </div>
        <ResponsiveTable className="record-list-scroll">
          <table>
            <thead>
              <tr>
                <th>Code</th>
                <th>Account Name</th>
                <th className="text-right">Opening Balance</th>
                <th className="text-right">Period Debit</th>
                <th className="text-right">Period Credit</th>
                <th className="text-right">Closing Debit</th>
                <th className="text-right">Closing Credit</th>
              </tr>
            </thead>
            <tbody>
              {rows.length === 0 ? (
                <tr><td colSpan={7} className="text-center py-6 text-slate-500">No ledger postings in this period.</td></tr>
              ) : (
                rows.map((row) => (
                  <tr key={row.account_id}>
                    <td className="font-mono text-xs">{row.account_code}</td>
                    <td>
                      <Link
                        className="font-semibold text-slate-900 hover:underline"
                        to={`/accounts/general-ledger/${row.account_id}?type=chart`}
                      >
                        {row.account_name}
                      </Link>
                    </td>
                    <td className="cell-numeric">{formatCurrency(row.opening_balance)}</td>
                    <td className="cell-numeric">{formatCurrency(row.period_debit)}</td>
                    <td className="cell-numeric">{formatCurrency(row.period_credit)}</td>
                    <td className="cell-numeric font-medium">
                      {Number(row.closing_debit) > 0 ? formatCurrency(row.closing_debit) : "—"}
                    </td>
                    <td className="cell-numeric font-medium">
                      {Number(row.closing_credit) > 0 ? formatCurrency(row.closing_credit) : "—"}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
            <tfoot>
              <tr className="bg-slate-50 font-bold">
                <td colSpan={2}>Total</td>
                <td className="cell-numeric">—</td>
                <td className="cell-numeric">{formatCurrency(t.period_debit)}</td>
                <td className="cell-numeric">{formatCurrency(t.period_credit)}</td>
                <td className="cell-numeric">{formatCurrency(t.closing_debit)}</td>
                <td className="cell-numeric">{formatCurrency(t.closing_credit)}</td>
              </tr>
            </tfoot>
          </table>
        </ResponsiveTable>
      </section>
    </div>
  );
}

export function CashFlowPanel({ data, rangeLabel }) {
  if (!data) return null;
  const sections = [
    ["Operating Activities", data.operating],
    ["Investing Activities", data.investing],
    ["Financing Activities", data.financing],
  ];

  return (
    <div className="space-y-3">
      <section className="stats-grid">
        <CompactStatsCard title="Opening Cash" value={formatCurrency(data.opening_cash)} icon={Landmark} />
        <CompactStatsCard title="Net Cash Movement" value={formatCurrency(data.net_cash_movement)} icon={TrendingUp} />
        <CompactStatsCard title="Closing Cash" value={formatCurrency(data.closing_cash)} icon={CircleDollarSign} accent />
        <CompactStatsCard
          title="Cash Reconciliation"
          value={data.is_reconciled ? "Reconciled" : `Diff: ${formatCurrency(data.reconciliation_difference)}`}
          helper={`Cash/Bank GL: ${formatCurrency(data.cash_ledger_balance)}`}
          icon={Scale}
        />
      </section>

      <section className="panel">
        <div className="panel-heading">
          <h2>Cash Flow Statement (Direct Method)</h2>
          <span className="toolbar-count">{rangeLabel}</span>
        </div>
        <ResponsiveTable>
          <table>
            <thead>
              <tr>
                <th>Cash Activity</th>
                <th className="text-right">Net Cash Flow</th>
              </tr>
            </thead>
            <tbody>
              {sections.map(([title, sec]) => (
                <Fragment key={title}>
                  <tr key={`${title}-hdr`} className="bg-slate-50/70">
                    <td colSpan={2} className="text-xs font-semibold uppercase text-slate-600">
                      {title}
                    </td>
                  </tr>
                  {(sec?.items || []).length === 0 ? (
                    <tr key={`${title}-empty`}>
                      <td className="text-slate-500 text-xs">No cash movements in this category.</td>
                      <td className="cell-numeric text-slate-500">{formatCurrency(0)}</td>
                    </tr>
                  ) : (
                    sec.items.map((item) => (
                      <tr key={`${title}-${item.label}`}>
                        <td>{item.label}</td>
                        <td className={`cell-numeric ${Number(item.amount) < 0 ? "text-rose-700" : "text-emerald-700"}`}>
                          {formatCurrency(item.amount)}
                        </td>
                      </tr>
                    ))
                  )}
                  <tr key={`${title}-tot`} className="bg-slate-50 font-semibold">
                    <td>Net Cash from {title}</td>
                    <td className="cell-numeric">{formatCurrency(sec?.net || 0)}</td>
                  </tr>
                </Fragment>
              ))}
              <tr className="bg-slate-100 font-bold">
                <td>Net Increase / (Decrease) in Cash</td>
                <td className="cell-numeric">{formatCurrency(data.net_cash_movement)}</td>
              </tr>
              <tr>
                <td>Opening Cash &amp; Bank Balance (GL)</td>
                <td className="cell-numeric">{formatCurrency(data.opening_cash)}</td>
              </tr>
              <tr className="bg-slate-100 font-bold">
                <td>Closing Cash &amp; Bank Balance (GL)</td>
                <td className="cell-numeric">{formatCurrency(data.closing_cash)}</td>
              </tr>
            </tbody>
          </table>
        </ResponsiveTable>
        {data.internal_transfers_excluded?.count > 0 && (
          <p className="mt-2 text-xs text-slate-500">
            Internal Cash/Bank transfers excluded from consolidated cash flows:{" "}
            <strong>{data.internal_transfers_excluded.count}</strong> transfer(s) totaling{" "}
            <strong>{formatCurrency(data.internal_transfers_excluded.volume)}</strong>.
          </p>
        )}
      </section>
    </div>
  );
}

export function GeneralLedgerReportPanel({ dates }) {
  const [chartAccounts, setChartAccounts] = useState([]);
  const [accountId, setAccountId] = useState("");
  const [txType, setTxType] = useState("");
  const [search, setSearch] = useState("");

  useEffect(() => {
    let live = true;
    axiosClient
      .get("/api/accounts/chart-of-accounts", { params: { lookup: true } })
      .then((res) => {
        if (live) setChartAccounts(res.data?.data || []);
      })
      .catch(() => {});
    return () => {
      live = false;
    };
  }, []);

  const list = useServerList("/api/reports/general-ledger", {
    account_id: accountId,
    transaction_type: txType,
    date_from: dates.date_from,
    date_to: dates.date_to,
    search,
  });
  const s = list.summary || {};

  const columns = [
    { key: "date", title: "Date", width: "10%", render: (r) => <span className="whitespace-nowrap">{formatDate(r.date)}</span> },
    {
      key: "reference",
      title: "Reference",
      width: "12%",
      render: (r) =>
        r.source_url ? (
          <Link className="font-semibold text-slate-900 underline" to={r.source_url}>
            {r.reference}
          </Link>
        ) : (
          <span className="font-medium text-slate-800">{r.reference}</span>
        ),
    },
    { key: "description", title: "Description", width: "26%", render: (r) => <span className="cell-name" title={r.description}>{r.description}</span> },
    {
      key: "account",
      title: "Account",
      width: "20%",
      render: (r) => (
        <Link className="cell-name text-slate-800 hover:underline" to={`/accounts/general-ledger/${r.account_id}?type=chart`}>
          {r.account_code} — {r.account_name}
        </Link>
      ),
    },
    { key: "debit", title: "Debit", align: "right", render: (r) => (Number(r.debit) > 0 ? formatCurrency(r.debit) : "—") },
    { key: "credit", title: "Credit", align: "right", render: (r) => (Number(r.credit) > 0 ? formatCurrency(r.credit) : "—") },
    { key: "running", title: "Running Balance", align: "right", render: (r) => <span className="font-semibold">{formatCurrency(r.running_balance)}</span> },
  ];

  return (
    <div className="space-y-3">
      <section className="stats-grid">
        <CompactStatsCard title="Filtered Debit" value={formatCurrency(s.total_debit)} icon={TrendingUp} />
        <CompactStatsCard title="Filtered Credit" value={formatCurrency(s.total_credit)} icon={WalletCards} />
        <CompactStatsCard title="Entries" value={s.records || 0} icon={ReceiptText} />
        <CompactStatsCard title="Closing Net" value={formatCurrency(s.closing_balance)} icon={CircleDollarSign} accent />
      </section>

      <section className="panel">
        <SearchToolbar value={search} onChange={setSearch} placeholder="Search reference, description or account..." count={list.pagination?.total_records}>
          <select className="toolbar-sort" aria-label="Filter account" value={accountId} onChange={(e) => setAccountId(e.target.value)}>
            <option value="">All chart accounts</option>
            {chartAccounts.map((acc) => (
              <option key={acc.id} value={acc.id}>
                {acc.account_code} — {acc.account_name}
              </option>
            ))}
          </select>
          <select className="toolbar-sort" aria-label="Filter transaction type" value={txType} onChange={(e) => setTxType(e.target.value)}>
            {TX_TYPE_OPTIONS.map(([val, label]) => (
              <option key={val} value={val}>
                {label}
              </option>
            ))}
          </select>
        </SearchToolbar>
        <PagedDataTable list={list} columns={columns} className="record-list-scroll" />
      </section>
    </div>
  );
}

export function PartyReportsPanel({ asOf, dates }) {
  const [kind, setKind] = useState("customer");
  const [view, setView] = useState("summary"); // "summary" | "ageing"
  const [search, setSearch] = useState("");
  const [statementPartyId, setStatementPartyId] = useState(null);

  const list = useServerList("/api/reports/parties", {
    kind,
    as_of: asOf,
    search,
  });
  const s = list.summary || {};
  const rec = s.reconciliation || {};

  const summaryColumns = [
    {
      key: "name",
      title: kind === "customer" ? "Customer" : "Supplier",
      width: "28%",
      render: (r) => (
        <Link className="cell-name font-semibold text-slate-900 hover:underline" to={`/accounts/general-ledger/${r.id}?type=${kind}`}>
          {r.party_name}
        </Link>
      ),
    },
    { key: "opening", title: "Opening", align: "right", render: (r) => formatCurrency(r.opening_balance) },
    { key: "outstanding", title: "Open Invoices", align: "right", render: (r) => formatCurrency(r.outstanding_invoices) },
    { key: "advances", title: "Unallocated Advances", align: "right", render: (r) => <span className="text-emerald-700">{formatCurrency(r.unallocated_advances)}</span> },
    { key: "net", title: "Net Balance", align: "right", render: (r) => <span className="font-bold">{formatCurrency(r.net_balance)}</span> },
    {
      key: "actions",
      title: "Statement",
      align: "right",
      width: "120px",
      render: (r) => (
        <div className="inline-flex items-center gap-1.5">
          <button type="button" className="secondary-btn" onClick={() => setStatementPartyId(r.id)}>
            <FileText size={13} /> Statement
          </button>
        </div>
      ),
    },
  ];

  const ageingColumns = [
    {
      key: "name",
      title: kind === "customer" ? "Customer" : "Supplier",
      width: "24%",
      render: (r) => (
        <div>
          <button type="button" className="cell-name text-left font-semibold text-slate-900 hover:underline" onClick={() => setStatementPartyId(r.id)}>
            {r.party_name}
          </button>
          {Number(r.overdue_invoice_count || 0) > 0 && (
            <p className="mt-0.5 text-[10px] font-semibold text-rose-700">
              {r.overdue_invoice_count} overdue · up to {r.max_overdue_days}d
            </p>
          )}
        </div>
      ),
    },
    { key: "not_yet_due", title: "Not Yet Due", align: "right", render: (r) => formatCurrency(r.not_yet_due) },
    { key: "d1", title: "1–30 Days", align: "right", render: (r) => formatCurrency(r.days_1_30) },
    { key: "d2", title: "31–60 Days", align: "right", render: (r) => formatCurrency(r.days_31_60) },
    { key: "d3", title: "61–90 Days", align: "right", render: (r) => formatCurrency(r.days_61_90) },
    { key: "d4", title: "Over 90 Days", align: "right", render: (r) => <span className={Number(r.over_90) > 0 ? "font-semibold text-rose-700" : ""}>{formatCurrency(r.over_90)}</span> },
    { key: "adv", title: "Advances", align: "right", render: (r) => <span className="text-emerald-700">{formatCurrency(r.unallocated_advances)}</span> },
    { key: "net", title: "Net Balance", align: "right", render: (r) => <span className="font-bold">{formatCurrency(r.net_balance)}</span> },
  ];

  return (
    <div className="space-y-3">
      <section className="stats-grid">
        <CompactStatsCard title="Open Invoices" value={formatCurrency(s.outstanding_invoices)} icon={ReceiptText} />
        <CompactStatsCard title="Unallocated Advances" value={formatCurrency(s.unallocated_advances)} icon={WalletCards} />
        <CompactStatsCard title={kind === "customer" ? "Net Receivables" : "Net Payables"} value={formatCurrency(s.net_balance)} icon={CircleDollarSign} accent />
        <CompactStatsCard
          title={`GL Control (${rec.control_account_code || (kind === "customer" ? "1100" : "2000")})`}
          value={rec.is_reconciled ? "Reconciled" : `Diff: ${formatCurrency(rec.difference)}`}
          helper={`GL Balance: ${formatCurrency(rec.gl_control_balance)}`}
          icon={rec.is_reconciled ? CheckCircle2 : AlertTriangle}
        />
      </section>

      <section className="panel">
        <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap gap-1.5">
            <button type="button" className={kind === "customer" ? "primary-btn" : "secondary-btn"} onClick={() => setKind("customer")}>
              Customers (Receivables)
            </button>
            <button type="button" className={kind === "supplier" ? "primary-btn" : "secondary-btn"} onClick={() => setKind("supplier")}>
              Suppliers (Payables)
            </button>
          </div>
          <div className="flex flex-wrap gap-1.5">
            <button type="button" className={view === "summary" ? "primary-btn" : "secondary-btn"} onClick={() => setView("summary")}>
              Summary
            </button>
            <button type="button" className={view === "ageing" ? "primary-btn" : "secondary-btn"} onClick={() => setView("ageing")}>
              Invoice Ageing
            </button>
          </div>
        </div>

        {view === "ageing" && (
          <p className="mb-2 rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs text-slate-600">
            <strong>
              {s.ageing_basis === "due_date"
                ? "Ageing Basis (Due Date):"
                : s.ageing_basis === "mixed"
                  ? "Ageing Basis (Due Date + Legacy Invoice Date):"
                  : "Ageing Basis (Invoice Date):"}
            </strong>{" "}
            {s.due_date_limitation ||
              "All open invoices with due dates are aged strictly from their actual invoice due dates."}
          </p>
        )}

        <SearchToolbar value={search} onChange={setSearch} placeholder={`Search ${kind}s...`} count={list.pagination?.total_records}>
          <Link className="secondary-btn" to="/accounts">
            <ArrowUpRight size={13} /> Open Accounts
          </Link>
        </SearchToolbar>

        <PagedDataTable
          list={list}
          columns={view === "ageing" ? ageingColumns : summaryColumns}
          className="record-list-scroll"
        />
      </section>

      {statementPartyId && (
        <PartyStatementModal
          kind={kind}
          partyId={statementPartyId}
          initialDates={dates}
          onClose={() => setStatementPartyId(null)}
        />
      )}
    </div>
  );
}

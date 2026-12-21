import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Download, Printer } from "lucide-react";
import axiosClient from "../api/axiosClient";
import CompactPageHeader from "./common/CompactPageHeader";
import { datePresetRange, exportCsv, toIsoDate } from "../utils/reportExport";
import {
  BalanceSheetPanel,
  CashFlowPanel,
  GeneralLedgerReportPanel,
  PartyReportsPanel,
  ProfitAndLossPanel,
  TrialBalancePanel,
} from "./reports/FinancialReportPanels";

const REPORT_TABS = [
  ["pnl", "Profit & Loss"],
  ["balance_sheet", "Balance Sheet"],
  ["trial_balance", "Trial Balance"],
  ["cash_flow", "Cash Flow"],
  ["general_ledger", "General Ledger"],
  ["parties", "Receivables & Payables"],
];

export default function FinancialWorkspace({ statement = false }) {
  const [activeTab, setActiveTab] = useState("pnl");
  const [preset, setPreset] = useState("all");
  const [dates, setDates] = useState({ date_from: "", date_to: "" });
  const [asOf, setAsOf] = useState(() => toIsoDate(new Date()));
  const [view, setView] = useState(null);

  const invalidRange = Boolean(dates.date_from && dates.date_to && dates.date_from > dates.date_to);
  const isAsOfTab = activeTab === "balance_sheet" || activeTab === "parties";
  const isServerListTab = activeTab === "general_ledger" || activeTab === "parties";

  const requestKey = JSON.stringify([activeTab, statement, dates, asOf]);
  const current = !invalidRange && !isServerListTab && view?.key === requestKey ? view : null;
  const reportData = current?.data || null;
  const error = current?.error || "";
  const loading = !invalidRange && !isServerListTab && !current;

  const handlePresetChange = (value) => {
    setPreset(value);
    if (value === "custom") return;
    setDates(datePresetRange(value));
  };

  const handleDateChange = (field, value) => {
    setPreset("custom");
    setDates((prev) => ({ ...prev, [field]: value }));
  };

  useEffect(() => {
    if (isServerListTab || invalidRange) return;

    let live = true;
    const controller = new AbortController();

    let endpoint = statement ? "/api/reports/income-statement" : "/api/reports/profit-loss";
    let params = Object.fromEntries(Object.entries(dates).filter(([, v]) => v));

    if (activeTab === "balance_sheet") {
      endpoint = "/api/reports/balance-sheet";
      params = asOf ? { as_of: asOf } : {};
    } else if (activeTab === "trial_balance") {
      endpoint = "/api/reports/trial-balance";
    } else if (activeTab === "cash_flow") {
      endpoint = "/api/reports/cash-flow";
    }

    axiosClient
      .get(endpoint, { params, signal: controller.signal })
      .then((res) => {
        if (live) setView({ key: requestKey, data: res.data?.data || null, error: "" });
      })
      .catch((err) => {
        if (controller.signal.aborted) return;
        if (live) {
          setView({ key: requestKey, data: null, error: err.response?.data?.message || "Unable to load financial report." });
        }
      });

    return () => {
      live = false;
      controller.abort();
    };
  }, [activeTab, statement, dates, asOf, invalidRange, isServerListTab, requestKey]);

  const rangeLabel =
    dates.date_from || dates.date_to
      ? `${dates.date_from || "Beginning"} to ${dates.date_to || "Present"}`
      : "All posted ledger periods";

  const handleExportCsv = () => {
    if (!reportData) return;
    if (activeTab === "pnl") {
      exportCsv(
        "profit-and-loss.csv",
        ["Particulars", "Amount"],
        [
          ["Gross Sales", reportData.gross_sales],
          ["Sales Returns", reportData.sales_returns],
          ["Sales Discounts", reportData.sales_discounts],
          ["Net Sales", reportData.net_sales],
          ["Cost of Goods Sold", reportData.total_cogs],
          ["Gross Profit", reportData.gross_profit],
          ["Operating Expenses", reportData.operating_expenses],
          ["Other Income", reportData.other_income],
          ["Other Expenses", reportData.other_expenses],
          ["Net Profit / Loss", reportData.net_profit],
        ],
      );
    } else if (activeTab === "balance_sheet") {
      exportCsv(
        `balance-sheet-${reportData.as_of}.csv`,
        ["Section", "Line", "Amount"],
        [
          ["Assets", "Cash and Bank", reportData.assets?.cash_and_bank],
          ["Assets", "Customer Receivables", reportData.assets?.customer_receivables],
          ["Assets", "Inventory Value", reportData.assets?.inventory_value],
          ["Assets", "Supplier Advances", reportData.assets?.supplier_advances],
          ["Assets", "Other Assets", reportData.assets?.other_assets],
          ["Assets", "Total Assets", reportData.assets?.total_assets],
          ["Liabilities", "Supplier Payables", reportData.liabilities?.supplier_payables],
          ["Liabilities", "Customer Advances", reportData.liabilities?.customer_advances],
          ["Liabilities", "Other Liabilities", reportData.liabilities?.other_liabilities],
          ["Liabilities", "Total Liabilities", reportData.liabilities?.total_liabilities],
          ["Equity", "Owner Capital", reportData.equity?.owner_capital],
          ["Equity", "Retained Earnings", reportData.equity?.retained_earnings],
          ["Equity", "Current Period Profit/Loss", reportData.equity?.current_period_profit_loss],
          ["Equity", "Owner Drawings", reportData.equity?.owner_drawings],
          ["Equity", "Total Equity", reportData.equity?.total_equity],
        ],
      );
    } else if (activeTab === "trial_balance") {
      exportCsv(
        "trial-balance.csv",
        ["Code", "Account Name", "Opening Balance", "Period Debit", "Period Credit", "Closing Debit", "Closing Credit"],
        (reportData.rows || []).map((r) => [
          r.account_code,
          r.account_name,
          r.opening_balance,
          r.period_debit,
          r.period_credit,
          r.closing_debit,
          r.closing_credit,
        ]),
      );
    } else if (activeTab === "cash_flow") {
      const cfRows = [];
      for (const [secName, sec] of [
        ["Operating", reportData.operating],
        ["Investing", reportData.investing],
        ["Financing", reportData.financing],
      ]) {
        (sec?.items || []).forEach((it) => cfRows.push([secName, it.label, it.amount]));
        cfRows.push([secName, `Net ${secName}`, sec?.net]);
      }
      cfRows.push(["Summary", "Opening Cash", reportData.opening_cash]);
      cfRows.push(["Summary", "Net Cash Movement", reportData.net_cash_movement]);
      cfRows.push(["Summary", "Closing Cash", reportData.closing_cash]);
      exportCsv("cash-flow-statement.csv", ["Section", "Item", "Amount"], cfRows);
    }
  };

  return (
    <div>
      <CompactPageHeader
        title={statement && activeTab === "pnl" ? "Income Statement" : "Financial Reports"}
        subtitle="General Ledger authoritative financial statements, ageing and reconciliation"
      >
        {!isServerListTab && (
          <button type="button" className="secondary-btn" disabled={!reportData} onClick={handleExportCsv}>
            <Download size={14} /> Export CSV
          </button>
        )}
        <button type="button" className="secondary-btn" onClick={() => window.print()}>
          <Printer size={14} /> Print
        </button>
        <Link className="secondary-btn" to="/reports/products">
          Product Analysis
        </Link>
      </CompactPageHeader>

      <section className="panel mb-3">
        <div
          role="tablist"
          aria-label="Financial reports"
          className="tabs"
          onKeyDown={(event) => {
            if (!["ArrowLeft", "ArrowRight"].includes(event.key)) return;
            event.preventDefault();
            const idx =
              (REPORT_TABS.findIndex((r) => r[0] === activeTab) +
                (event.key === "ArrowRight" ? 1 : REPORT_TABS.length - 1)) %
              REPORT_TABS.length;
            setActiveTab(REPORT_TABS[idx][0]);
            event.currentTarget.querySelectorAll('[role="tab"]')[idx]?.focus();
          }}
        >
          {REPORT_TABS.map(([key, label]) => (
            <button
              key={key}
              type="button"
              role="tab"
              aria-selected={activeTab === key}
              tabIndex={activeTab === key ? 0 : -1}
              onClick={() => setActiveTab(key)}
            >
              {label}
            </button>
          ))}
        </div>

        <div className="filter-bar mt-2" style={{ alignItems: "flex-end" }}>
          {isAsOfTab ? (
            <label>
              As-of Date
              <input
                type="date"
                style={{ height: 34 }}
                aria-label="Report as-of date"
                value={asOf}
                onChange={(e) => setAsOf(e.target.value)}
              />
            </label>
          ) : (
            <>
              <select
                style={{ height: 34 }}
                aria-label="Report period preset"
                value={preset}
                onChange={(e) => handlePresetChange(e.target.value)}
              >
                <option value="all">All Time</option>
                <option value="today">Today</option>
                <option value="this_month">This Month</option>
                <option value="last_month">Last Month</option>
                <option value="this_year">This Year</option>
                <option value="custom">Custom Date Range</option>
              </select>
              <label>
                From
                <input
                  type="date"
                  style={{ height: 34 }}
                  aria-label="Report from date"
                  value={dates.date_from}
                  onChange={(e) => handleDateChange("date_from", e.target.value)}
                />
              </label>
              <label>
                To
                <input
                  type="date"
                  style={{ height: 34 }}
                  aria-label="Report to date"
                  value={dates.date_to}
                  onChange={(e) => handleDateChange("date_to", e.target.value)}
                />
              </label>
              {(dates.date_from || dates.date_to) && (
                <button
                  type="button"
                  className="clear-filters"
                  style={{ height: 34 }}
                  onClick={() => handlePresetChange("all")}
                >
                  Clear dates
                </button>
              )}
            </>
          )}
        </div>
        {invalidRange && (
          <p role="alert" className="list-feedback list-error">
            From date cannot be after To date.
          </p>
        )}
      </section>

      {error && <p role="alert" className="list-feedback list-error">{error}</p>}
      {loading && !isServerListTab && (
        <p className="list-feedback" role="status">
          Loading financial statement…
        </p>
      )}

      {activeTab === "pnl" && !loading && (
        <ProfitAndLossPanel data={reportData} statement={statement} rangeLabel={rangeLabel} />
      )}
      {activeTab === "balance_sheet" && !loading && <BalanceSheetPanel data={reportData} />}
      {activeTab === "trial_balance" && !loading && (
        <TrialBalancePanel data={reportData} rangeLabel={rangeLabel} />
      )}
      {activeTab === "cash_flow" && !loading && (
        <CashFlowPanel data={reportData} rangeLabel={rangeLabel} />
      )}
      {activeTab === "general_ledger" && <GeneralLedgerReportPanel dates={dates} />}
      {activeTab === "parties" && <PartyReportsPanel asOf={asOf} dates={dates} />}
    </div>
  );
}

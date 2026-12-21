import { useEffect, useState } from "react";
import { useSelector } from "react-redux";
import { useNavigate } from "react-router-dom";
import {
  ArrowDownLeft,
  ArrowLeftRight,
  ArrowUpRight,
  Banknote,
  Eye,
  FileText,
  Landmark,
  NotebookPen,
  Pencil,
  PiggyBank,
  Plus,
  RotateCcw,
  Truck,
  UsersRound,
  Wallet,
} from "lucide-react";
import axiosClient from "../api/axiosClient";
import useServerList from "../hooks/useServerList";
import { formatCurrency, formatDate } from "../utils/formatters";
import CompactPageHeader from "./common/CompactPageHeader";
import CompactStatsCard from "./common/CompactStatsCard";
import SearchToolbar from "./common/SearchToolbar";
import PagedDataTable from "./common/PagedDataTable";
import ActionMenu from "./ActionMenu";
import PaymentModal from "./PaymentModal";
import AccountOperationModal from "./accounts/AccountOperationModal";
import ManualJournalModal from "./accounts/ManualJournalModal";
import FinancialAccountModal from "./accounts/FinancialAccountModal";
import PartyInvoicesModal from "./accounts/PartyInvoicesModal";
import TransactionDetailModal from "./accounts/TransactionDetailModal";
import PartyPaymentLauncherModal from "./accounts/PartyPaymentLauncherModal";
import AccountingPeriodsTab from "./accounts/AccountingPeriodsTab";

const BASE_TABS = [
  ["financial", "Cash & Bank", "/api/accounts/financial-accounts"],
  ["customers", "Customer Accounts", "/api/customers"],
  ["suppliers", "Supplier Accounts", "/api/suppliers"],
  ["transactions", "Transactions", "/api/accounts/transactions"],
  ["chart", "Chart of Accounts", "/api/accounts/chart-of-accounts"],
];

const ADMIN_TABS = [
  ...BASE_TABS,
  ["periods", "Accounting Periods", "/api/accounts/periods"],
];

const TRANSACTION_TYPE_OPTIONS = [
  ["", "All types"],
  ["customer_payment", "Customer Payment"],
  ["supplier_payment", "Supplier Payment"],
  ["cash_transfer", "Transfer Money"],
  ["owner_investment", "Owner Investment"],
  ["owner_withdrawal", "Owner Withdrawal"],
  ["sale", "Sale / Bill"],
  ["purchase", "Purchase"],
  ["expense", "Expense"],
  ["opening_balance", "Opening Balance"],
  ["adjustment", "Accounting Adjustment"],
  ["manual_journal", "Journal Entry"],
  ["reversal", "Reversal"],
];

export default function AccountWorkspace() {
  const navigate = useNavigate();
  const isAdmin = useSelector((state) => state.auth.user?.role) === "admin";

  const [kind, setKind] = useState("financial");
  const [search, setSearch] = useState("");
  const [sort, setSort] = useState("id");
  const [accountType, setAccountType] = useState("");
  const [txType, setTxType] = useState("");
  const [txAccountId, setTxAccountId] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [openMenuId, setOpenMenuId] = useState(null);
  const [cashBankFilterOptions, setCashBankFilterOptions] = useState([]);

  // Modal states
  const [paymentLauncher, setPaymentLauncher] = useState(null); // "customer" | "supplier"
  const [paymentModal, setPaymentModal] = useState(null); // { kind, partyId, invoiceId? }
  const [operationModal, setOperationModal] = useState(null); // "transfer" | "investment" | "withdrawal"
  const [journalModalOpen, setJournalModalOpen] = useState(false);
  const [accountModal, setAccountModal] = useState(null); // { mode: "create"|"view"|"edit", account? }
  const [invoicesModal, setInvoicesModal] = useState(null); // { kind, party }
  const [txDetailModal, setTxDetailModal] = useState(null); // { entryId, startReverse? }

  const visibleTabs = isAdmin ? ADMIN_TABS : BASE_TABS;
  const tab = visibleTabs.find((row) => row[0] === kind) || visibleTabs[0];
  const summaryList = useServerList("/api/accounts/summary");
  const summary = summaryList.data || {};

  const queryParams = {
    search,
    sort_by: kind === "transactions" ? (sort === "date" ? "date" : "id") : sort,
    sort_order: sort === "name" ? "asc" : "desc",
    ...(kind === "chart" || kind === "financial" ? { account_type: accountType } : {}),
    ...(kind === "transactions"
      ? {
          transaction_type: txType,
          account_id: txAccountId,
          date_from: dateFrom,
          date_to: dateTo,
        }
      : {}),
  };

  const list = useServerList(tab[2], queryParams, { enabled: kind !== "periods" });

  useEffect(() => {
    let live = true;
    axiosClient
      .get("/api/accounts/financial-accounts", { params: { lookup: true } })
      .then((res) => {
        if (live) setCashBankFilterOptions(res.data?.data || []);
      })
      .catch(() => {});
    return () => {
      live = false;
    };
  }, [summaryList.data]);

  const refreshAll = () => {
    window.dispatchEvent(new Event("nutsflow:records-changed"));
    summaryList.reload();
    list.reload();
  };

  const selectTab = (value) => {
    setKind(value);
    setSearch("");
    setSort("id");
    setAccountType("");
    setTxType("");
    setTxAccountId("");
    setDateFrom("");
    setDateTo("");
    setOpenMenuId(null);
  };

  const openLedger = (row, forcedKind = kind) => {
    const entityType =
      forcedKind === "customers" ? "customer" : forcedKind === "suppliers" ? "supplier" : "chart";
    const account = {
      ...row,
      account_name: row.account_name || row.full_name || row.supplier_name,
      entity_type: entityType,
    };
    const id = forcedKind === "financial" ? row.chart_account_id : row.id;
    navigate(`/accounts/general-ledger/${id}?type=${entityType}`, {
      state: { entityType, account },
    });
  };

  const buildColumns = () => {
    if (kind === "financial") {
      return [
        {
          key: "name",
          title: "Account Name",
          width: "30%",
          render: (row) => (
            <div>
              <button
                type="button"
                className="cell-name text-left font-semibold text-slate-900"
                title={row.account_name}
                onClick={() => setAccountModal({ mode: "view", account: row })}
              >
                {row.account_name}
              </button>
              {(row.bank_name || row.account_number) && (
                <p className="cell-name text-[10px] text-slate-500">
                  {[row.bank_name, row.account_number].filter(Boolean).join(" • ")}
                </p>
              )}
            </div>
          ),
        },
        {
          key: "type",
          title: "Type",
          render: (row) => <span className="status-badge capitalize">{row.account_type}</span>,
        },
        {
          key: "opening",
          title: "Opening",
          align: "right",
          render: (row) => formatCurrency(row.opening_balance),
        },
        {
          key: "current",
          title: "Ledger Balance",
          align: "right",
          render: (row) => (
            <span className="font-semibold text-slate-950">{formatCurrency(row.current_balance)}</span>
          ),
        },
        {
          key: "status",
          title: "Status",
          render: (row) => (
            <span className="status-badge">{row.is_active ? "Active" : "Inactive"}</span>
          ),
        },
        {
          key: "actions",
          title: "Actions",
          align: "right",
          width: "68px",
          render: (row) => (
            <ActionMenu
              open={openMenuId === `fa-${row.id}`}
              onClose={() => setOpenMenuId(null)}
            >
              <button
                type="button"
                aria-label={`Actions for ${row.account_name}`}
                onClick={() =>
                  setOpenMenuId(openMenuId === `fa-${row.id}` ? null : `fa-${row.id}`)
                }
              />
              <div className="p-1.5 space-y-0.5 text-xs">
                <button
                  type="button"
                  className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 font-medium text-slate-700 hover:bg-slate-100"
                  onClick={() => setAccountModal({ mode: "view", account: row })}
                >
                  <Eye size={13} /> View Details
                </button>
                <button
                  type="button"
                  className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 font-medium text-slate-700 hover:bg-slate-100"
                  onClick={() => openLedger(row, "financial")}
                >
                  <ArrowUpRight size={13} /> Transaction History
                </button>
                {isAdmin && (
                  <button
                    type="button"
                    className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 font-medium text-slate-700 hover:bg-slate-100"
                    onClick={() => setAccountModal({ mode: "edit", account: row })}
                  >
                    <Pencil size={13} /> Edit Account
                  </button>
                )}
              </div>
            </ActionMenu>
          ),
        },
      ];
    }

    if (kind === "customers" || kind === "suppliers") {
      const isCust = kind === "customers";
      const payKind = isCust ? "customer" : "supplier";
      return [
        {
          key: "name",
          title: isCust ? "Customer" : "Supplier",
          width: "36%",
          render: (row) => (
            <div>
              <button
                type="button"
                className="cell-name text-left font-semibold text-slate-900"
                title={isCust ? row.full_name : row.supplier_name}
                onClick={() => openLedger(row, kind)}
              >
                {isCust ? row.full_name : row.supplier_name}
              </button>
              {row.phone && <p className="cell-name text-[10px] text-slate-500">{row.phone}</p>}
            </div>
          ),
        },
        {
          key: "outstanding",
          title: isCust ? "Outstanding Balance" : "Payable Balance",
          align: "right",
          render: (row) => (
            <span className="font-semibold text-slate-950">
              {formatCurrency(row.current_balance ?? row.opening_balance)}
            </span>
          ),
        },
        {
          key: "advance",
          title: "Advance Balance",
          align: "right",
          render: (row) => (
            <span className={Number(row.advance_balance || 0) > 0 ? "font-semibold text-emerald-700" : "text-slate-500"}>
              {formatCurrency(row.advance_balance || 0)}
            </span>
          ),
        },
        {
          key: "actions",
          title: "Actions",
          align: "right",
          width: "68px",
          render: (row) => (
            <ActionMenu
              open={openMenuId === `${payKind}-${row.id}`}
              onClose={() => setOpenMenuId(null)}
            >
              <button
                type="button"
                aria-label={`Actions for ${isCust ? row.full_name : row.supplier_name}`}
                onClick={() =>
                  setOpenMenuId(
                    openMenuId === `${payKind}-${row.id}` ? null : `${payKind}-${row.id}`,
                  )
                }
              />
              <div className="p-1.5 space-y-0.5 text-xs">
                <button
                  type="button"
                  className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 font-medium text-slate-700 hover:bg-slate-100"
                  onClick={() => openLedger(row, kind)}
                >
                  <ArrowUpRight size={13} /> View Ledger
                </button>
                {isAdmin && (
                  <button
                    type="button"
                    className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 font-medium text-slate-900 hover:bg-slate-100"
                    onClick={() => setPaymentModal({ kind: payKind, partyId: row.id })}
                  >
                    {isCust ? <ArrowDownLeft size={13} /> : <ArrowUpRight size={13} />}
                    {isCust ? "Receive Payment" : "Make Payment"}
                  </button>
                )}
                <button
                  type="button"
                  className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 font-medium text-slate-700 hover:bg-slate-100"
                  onClick={() => setInvoicesModal({ kind: payKind, party: row })}
                >
                  <FileText size={13} />{" "}
                  {isCust ? "View Outstanding Bills" : "View Outstanding Purchases"}
                </button>
              </div>
            </ActionMenu>
          ),
        },
      ];
    }

    if (kind === "transactions") {
      return [
        {
          key: "date",
          title: "Date",
          width: "11%",
          render: (row) => <span className="whitespace-nowrap">{formatDate(row.date)}</span>,
        },
        {
          key: "reference",
          title: "Reference",
          width: "13%",
          render: (row) => (
            <button
              type="button"
              className="cell-name text-left font-semibold text-slate-900"
              title={row.reference}
              onClick={() => setTxDetailModal({ entryId: row.id })}
            >
              {row.reference}
            </button>
          ),
        },
        {
          key: "type",
          title: "Transaction Type",
          width: "16%",
          render: (row) => <span className="status-badge">{row.transaction_type_label}</span>,
        },
        {
          key: "party",
          title: "Account / Party",
          width: "28%",
          render: (row) => (
            <span className="cell-name" title={row.account_or_party}>
              {row.account_or_party}
            </span>
          ),
        },
        {
          key: "amount",
          title: "Amount",
          align: "right",
          render: (row) => (
            <span className="font-semibold text-slate-950">{formatCurrency(row.amount)}</span>
          ),
        },
        {
          key: "status",
          title: "Status",
          render: (row) => <span className="status-badge capitalize">{row.status}</span>,
        },
        {
          key: "actions",
          title: "Actions",
          align: "right",
          width: "68px",
          render: (row) => (
            <ActionMenu
              open={openMenuId === `tx-${row.id}`}
              onClose={() => setOpenMenuId(null)}
            >
              <button
                type="button"
                aria-label={`Actions for ${row.reference}`}
                onClick={() =>
                  setOpenMenuId(openMenuId === `tx-${row.id}` ? null : `tx-${row.id}`)
                }
              />
              <div className="p-1.5 space-y-0.5 text-xs">
                <button
                  type="button"
                  className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 font-medium text-slate-700 hover:bg-slate-100"
                  onClick={() => setTxDetailModal({ entryId: row.id, startReverse: false })}
                >
                  <Eye size={13} /> Details & Audit
                </button>
                {isAdmin && row.can_reverse && (
                  <button
                    type="button"
                    className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 font-medium text-rose-700 hover:bg-rose-50"
                    onClick={() => setTxDetailModal({ entryId: row.id, startReverse: true })}
                  >
                    <RotateCcw size={13} /> Reverse Transaction
                  </button>
                )}
              </div>
            </ActionMenu>
          ),
        },
      ];
    }

    // Chart of Accounts
    return [
      { key: "account_code", title: "Code", width: "13%" },
      {
        key: "name",
        title: "Account Name",
        width: "42%",
        render: (row) => (
          <button
            type="button"
            className="cell-name text-left font-semibold text-slate-900"
            title={row.account_name}
            onClick={() => openLedger(row, "chart")}
          >
            {row.account_name}
          </button>
        ),
      },
      {
        key: "type",
        title: "Type",
        render: (row) => <span className="status-badge capitalize">{row.account_type}</span>,
      },
      {
        key: "status",
        title: "Status",
        render: (row) => (
          <span className="status-badge">{row.is_active ? "Active" : "Inactive"}</span>
        ),
      },
      {
        key: "ledger",
        title: "Ledger",
        width: "90px",
        align: "right",
        render: (row) => (
          <button type="button" className="secondary-btn" onClick={() => openLedger(row, "chart")}>
            <ArrowUpRight size={13} /> Open
          </button>
        ),
      },
    ];
  };

  return (
    <div>
      <CompactPageHeader
        title="Accounts"
        subtitle="Cash, bank balances, customer receivables, supplier payables and ledger history"
      />

      {/* 4 Compact Overview Summary Cards */}
      <section className="stats-grid" aria-label="Accounts overview">
        <CompactStatsCard
          title="Cash in Hand"
          value={formatCurrency(summary.cash_balance)}
          helper={`${summary.cash_count || 0} active cash account(s)`}
          icon={Banknote}
          accent
        />
        <CompactStatsCard
          title="Bank Balance"
          value={formatCurrency(summary.bank_balance)}
          helper={`${summary.bank_count || 0} active bank account(s)`}
          icon={Landmark}
        />
        <CompactStatsCard
          title="Customer Receivables"
          value={formatCurrency(summary.receivables)}
          helper={`${summary.customer_count || 0} customers • Advances: ${formatCurrency(summary.customer_advances)}`}
          icon={UsersRound}
        />
        <CompactStatsCard
          title="Supplier Payables"
          value={formatCurrency(summary.payables)}
          helper={`${summary.supplier_count || 0} suppliers • Advances: ${formatCurrency(summary.supplier_advances)}`}
          icon={Truck}
        />
      </section>

      {/* 6 Compact Quick Actions (Admin-authorized writes) */}
      {isAdmin && (
        <section
          aria-label="Quick accounting actions"
          className="mb-3 flex flex-wrap items-center gap-2 rounded-2xl border border-slate-200 bg-white px-3 py-2.5"
        >
          <button
            type="button"
            className="primary-btn"
            onClick={() => setPaymentLauncher("customer")}
          >
            <ArrowDownLeft size={14} /> Receive Payment
          </button>
          <button
            type="button"
            className="primary-btn"
            onClick={() => setPaymentLauncher("supplier")}
          >
            <ArrowUpRight size={14} /> Make Payment
          </button>
          <button
            type="button"
            className="secondary-btn"
            onClick={() => setOperationModal("transfer")}
          >
            <ArrowLeftRight size={14} /> Transfer Money
          </button>
          <button
            type="button"
            className="secondary-btn"
            onClick={() => setOperationModal("investment")}
          >
            <PiggyBank size={14} /> Owner Investment
          </button>
          <button
            type="button"
            className="secondary-btn"
            onClick={() => setOperationModal("withdrawal")}
          >
            <Wallet size={14} /> Owner Withdrawal
          </button>
          <button
            type="button"
            className="secondary-btn"
            onClick={() => setJournalModalOpen(true)}
          >
            <NotebookPen size={14} /> Journal Entry
          </button>
        </section>
      )}

      {/* Main Tabbed Accounts Panel */}
      <section className="panel">
        <div
          role="tablist"
          aria-label="Account sections"
          className="tabs"
          onKeyDown={(event) => {
            if (!["ArrowLeft", "ArrowRight"].includes(event.key)) return;
            event.preventDefault();
            const idx =
              (visibleTabs.findIndex((r) => r[0] === kind) +
                (event.key === "ArrowRight" ? 1 : visibleTabs.length - 1)) %
              visibleTabs.length;
            selectTab(visibleTabs[idx][0]);
            event.currentTarget.querySelectorAll('[role="tab"]')[idx]?.focus();
          }}
        >
          {visibleTabs.map(([key, label]) => (
            <button
              key={key}
              type="button"
              role="tab"
              id={`account-tab-${key}`}
              aria-controls="accounts-panel"
              tabIndex={key === kind ? 0 : -1}
              aria-selected={key === kind}
              onClick={() => selectTab(key)}
            >
              {label}
            </button>
          ))}
        </div>

        <div id="accounts-panel" role="tabpanel" aria-labelledby={`account-tab-${kind}`}>
          {kind === "periods" && isAdmin ? (
            <AccountingPeriodsTab />
          ) : (
            <>
              <SearchToolbar
            value={search}
            onChange={setSearch}
            placeholder={`Search ${tab[1].toLowerCase()}...`}
            count={list.pagination?.total_records}
            sort={sort}
            onSort={setSort}
            sortOptions={
              kind === "transactions"
                ? [
                    ["id", "Latest first"],
                    ["date", "Entry date"],
                  ]
                : [
                    ["id", "Latest first"],
                    ["name", "Name A–Z"],
                  ]
            }
          >
            {(kind === "chart" || kind === "financial") && (
              <select
                className="toolbar-sort"
                aria-label="Account type"
                value={accountType}
                onChange={(e) => setAccountType(e.target.value)}
              >
                <option value="">All types</option>
                {(kind === "chart"
                  ? ["asset", "liability", "equity", "income", "cogs", "expense"]
                  : ["cash", "bank"]
                ).map((value) => (
                  <option key={value} value={value}>
                    {value}
                  </option>
                ))}
              </select>
            )}

            {kind === "financial" && isAdmin && (
              <button
                type="button"
                className="primary-btn"
                onClick={() => setAccountModal({ mode: "create", account: null })}
              >
                <Plus size={14} /> Add Account
              </button>
            )}

            {kind === "transactions" && (
              <>
                <select
                  className="toolbar-sort"
                  aria-label="Transaction type"
                  value={txType}
                  onChange={(e) => setTxType(e.target.value)}
                >
                  {TRANSACTION_TYPE_OPTIONS.map(([val, label]) => (
                    <option key={val} value={val}>
                      {label}
                    </option>
                  ))}
                </select>
                <select
                  className="toolbar-sort"
                  aria-label="Filter by account"
                  value={txAccountId}
                  onChange={(e) => setTxAccountId(e.target.value)}
                >
                  <option value="">All accounts</option>
                  {cashBankFilterOptions.map((fa) => (
                    <option key={fa.id} value={fa.id}>
                      {fa.account_name}
                    </option>
                  ))}
                </select>
                <input
                  type="date"
                  aria-label="From date"
                  className="toolbar-sort"
                  value={dateFrom}
                  onChange={(e) => setDateFrom(e.target.value)}
                />
                <input
                  type="date"
                  aria-label="To date"
                  className="toolbar-sort"
                  value={dateTo}
                  onChange={(e) => setDateTo(e.target.value)}
                />
              </>
            )}
          </SearchToolbar>

          <PagedDataTable list={list} columns={buildColumns()} className="record-list-scroll" />
            </>
          )}
        </div>
      </section>

      {/* Modals */}
      {paymentLauncher && (
        <PartyPaymentLauncherModal
          kind={paymentLauncher}
          onClose={() => setPaymentLauncher(null)}
          onSelectParty={(partyId) => {
            const k = paymentLauncher;
            setPaymentLauncher(null);
            setPaymentModal({ kind: k, partyId });
          }}
        />
      )}

      {paymentModal && (
        <PaymentModal
          kind={paymentModal.kind}
          partyId={paymentModal.partyId}
          invoiceId={paymentModal.invoiceId}
          onClose={() => setPaymentModal(null)}
          onSaved={refreshAll}
        />
      )}

      {operationModal && (
        <AccountOperationModal
          mode={operationModal}
          onClose={() => setOperationModal(null)}
          onSaved={refreshAll}
        />
      )}

      {journalModalOpen && (
        <ManualJournalModal
          onClose={() => setJournalModalOpen(false)}
          onSaved={refreshAll}
        />
      )}

      {accountModal && (
        <FinancialAccountModal
          mode={accountModal.mode}
          account={accountModal.account}
          onClose={() => setAccountModal(null)}
          onSaved={refreshAll}
        />
      )}

      {invoicesModal && (
        <PartyInvoicesModal
          kind={invoicesModal.kind}
          party={invoicesModal.party}
          isAdmin={isAdmin}
          onClose={() => setInvoicesModal(null)}
          onPayInvoice={(invoiceId) => {
            const { kind: k, party } = invoicesModal;
            setInvoicesModal(null);
            setPaymentModal({ kind: k, partyId: party.id, invoiceId });
          }}
        />
      )}

      {txDetailModal && (
        <TransactionDetailModal
          entryId={txDetailModal.entryId}
          startReverse={Boolean(txDetailModal.startReverse)}
          isAdmin={isAdmin}
          onClose={() => setTxDetailModal(null)}
          onReversed={refreshAll}
        />
      )}
    </div>
  );
}

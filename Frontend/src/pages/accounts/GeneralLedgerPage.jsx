import ModalFrame from "../../components/common/ModalFrame";
import useServerList from "../../hooks/useServerList";
import SearchToolbar from "../../components/common/SearchToolbar";
import Pagination from "../../components/common/Pagination";
import ListFeedback from "../../components/common/ListFeedback";
import ResponsiveTable from "../../components/common/ResponsiveTable";
import CompactPageHeader from "../../components/common/CompactPageHeader";
import CompactStatsCard from "../../components/common/CompactStatsCard";
import { useEffect, useMemo, useState } from "react";
import { useDispatch, useSelector } from "react-redux";
import { useLocation, useNavigate, useParams } from "react-router-dom";
import {
  clearJournalEntryStatus,
  createGeneralJournalEntry,
} from "../../features/accounts/accountsSlice";
import { formatCurrency, formatDate } from "../../utils/formatters";
import {
  ArrowLeft,
  BadgeDollarSign,
  BookOpen,
  DollarSign,
  Loader2,
  NotebookPen,
  ReceiptText,
  Save,
  Search,
  TrendingDown,
  TrendingUp,
  UserRound,
  X,
  XCircle,
} from "lucide-react";

const accentColor = "#ffcf83";

const toNumber = (value) => {
  const numeric = Number(value ?? 0);
  return Number.isFinite(numeric) ? numeric : 0;
};

const getTypeLabel = (ledgerType) => {
  if (ledgerType === "customer") return "Customer Ledger";
  if (ledgerType === "supplier") return "Supplier Ledger";
  return "General Ledger";
};

const getBalanceLabel = (ledgerType) => {
  if (ledgerType === "customer") return "Outstanding Receivable";
  if (ledgerType === "supplier") return "Outstanding Payable";
  return "Closing Balance";
};

const getReferenceBadgeClass = (referenceType = "") => {
  const type = String(referenceType).toLowerCase();

  if (type.includes("sale")) {
    return "border-emerald-200 bg-emerald-50 text-emerald-700";
  }
  if (type.includes("purchase")) {
    return "border-orange-200 bg-orange-50 text-orange-700";
  }
  if (type.includes("payment")) {
    return "border-blue-200 bg-blue-50 text-blue-700";
  }
  if (type.includes("opening")) {
    return "border-violet-200 bg-violet-50 text-violet-700";
  }
  if (type.includes("journal") || type.includes("manual")) {
    return "border-amber-200 bg-amber-50 text-amber-700";
  }

  return "border-slate-200 bg-slate-50 text-slate-600";
};

const LedgerMetric = CompactStatsCard;

function AccountInfoCard({ account }) {
  if (!account) return null;

  return (
    <div className="rounded-2xl border border-slate-200 bg-slate-950 px-5 py-4 text-white shadow-sm">
      <p className="text-xs font-semibold uppercase tracking-[0.14em] text-slate-400">
        Ledger Account
      </p>
      <div className="mt-3 flex items-center gap-3">
        <div className="flex h-10 w-10 items-center justify-center rounded-xl border border-slate-700 bg-white/10 text-[#ffcf83]">
          {account.entity_type === "customer" ? (
            <UserRound size={18} />
          ) : account.entity_type === "supplier" ? (
            <ReceiptText size={18} />
          ) : (
            <BookOpen size={18} />
          )}
        </div>
        <div className="min-w-0">
          <p className="truncate text-sm font-semibold text-white">
            {account.account_name}
          </p>
          <p className="mt-1 text-xs text-slate-400">
            Code:{" "}
            <span className="font-semibold text-slate-200">
              {account.account_code || "—"}
            </span>
            {account.account_type ? (
              <>
                {" "}
                • Type:{" "}
                <span className="font-semibold capitalize text-slate-200">
                  {account.account_type}
                </span>
              </>
            ) : null}
          </p>
        </div>
      </div>
    </div>
  );
}


function GeneralJournalEntryModal({
  account,
  ledgerType,
  form,
  onChange,
  onClose,
  onSubmit,
  saving,
  error,
  balanceLabel,
  closingBalance,
}) {
  if (!account) return null;

  const activeType = account.entity_type || ledgerType;
  const nameLabel =
    activeType === "customer"
      ? "Customer Name"
      : activeType === "supplier"
        ? "Supplier Name"
        : "Account Name";

  const scenarioHint = (() => {
    if (activeType === "customer") {
      return "Credit reduces the customer's balance due. Debit increases the customer's receivable balance.";
    }
    if (activeType === "supplier") {
      return "Debit reduces the supplier payable balance. Credit increases the supplier payable balance.";
    }
    return "Debit or credit is posted to this selected account with a balanced offset journal line.";
  })();

  const handleFieldChange = (field, value) => {
    onChange((previous) => ({ ...previous, [field]: value }));
  };

  return (
    <ModalFrame label="General journal entry" onClose={onClose}>
      <div className="w-full max-w-2xl overflow-hidden rounded-3xl border border-slate-200 bg-white shadow-2xl">
        <div className="flex items-start justify-between gap-4 border-b border-slate-200 px-6 py-5">
          <div>
            <div className="mb-2 flex items-center gap-2 text-xs font-semibold uppercase tracking-[0.16em] text-slate-500">
              <span
                className="h-2 w-2 rounded-full"
                style={{ backgroundColor: accentColor }}
              />
              Manual Ledger Posting
            </div>
            <h3 className="text-2xl font-bold text-slate-950">
              General Journal Entry
            </h3>
            <p className="mt-2 text-sm leading-6 text-slate-500">
              {scenarioHint}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="inline-flex h-10 w-10 items-center justify-center rounded-xl border border-slate-200 bg-white text-slate-500 transition hover:bg-slate-50 hover:text-slate-900"
            aria-label="Close general journal entry modal"
          >
            <X size={18} />
          </button>
        </div>

        <form onSubmit={onSubmit} className="space-y-5 px-6 py-6">
          <div>
            <p className="mb-2 text-xs font-semibold uppercase tracking-[0.14em] text-slate-500">
              Entry Type
            </p>
            <div className="grid grid-cols-2 gap-3">
              {["credit", "debit"].map((side) => {
                const selected = form.side === side;
                return (
                  <button
                    key={side}
                    type="button"
                    onClick={() => handleFieldChange("side", side)}
                    className={`rounded-2xl border px-4 py-3 text-sm font-bold capitalize transition focus:outline-none focus:ring-2 focus:ring-[#ffcf83]/70 ${
                      selected
                        ? "border-slate-950 bg-slate-950 text-white shadow-sm"
                        : "border-slate-200 bg-slate-50 text-slate-700 hover:border-slate-300 hover:bg-white"
                    }`}
                  >
                    {side}
                  </button>
                );
              })}
            </div>
          </div>

          <div className="grid gap-4 sm:grid-cols-2">
            <label className="block">
              <span className="text-sm font-semibold text-slate-700">
                {nameLabel}
              </span>
              <input
                type="text"
                value={account.account_name || ""}
                readOnly
                className="mt-2 h-11 w-full rounded-xl border-slate-200 bg-slate-100 text-sm font-semibold text-slate-700"
              />
            </label>

            <label className="block">
              <span className="text-sm font-semibold text-slate-700">
                Amount
              </span>
              <input
                type="number"
                min="0"
                step="0.01"
                value={form.amount}
                onChange={(event) => handleFieldChange("amount", event.target.value)}
                placeholder="Enter amount"
                className="mt-2 h-11 w-full rounded-xl border-slate-200 bg-white text-sm font-semibold text-slate-900 focus:border-slate-900 focus:ring-[#ffcf83]/70"
                required
              />
            </label>
          </div>

          <label className="block">
            <span className="text-sm font-semibold text-slate-700">
              Description
            </span>
            <textarea
              value={form.description}
              onChange={(event) => handleFieldChange("description", event.target.value)}
              placeholder="Describe this journal entry"
              rows={4}
              className="mt-2 w-full resize-none rounded-xl border-slate-200 bg-white text-sm font-medium text-slate-900 focus:border-slate-900 focus:ring-[#ffcf83]/70"
            />
          </label>

          <div className="rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3 text-sm text-slate-600">
            <span className="font-semibold text-slate-800">{balanceLabel}:</span>{" "}
            {formatCurrency(closingBalance)}
          </div>

          {error ? (
            <div className="flex items-start gap-2 rounded-2xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">
              <XCircle size={16} className="mt-0.5 shrink-0" />
              <span>{error}</span>
            </div>
          ) : null}

          <div className="flex flex-col-reverse gap-3 border-t border-slate-200 pt-5 sm:flex-row sm:justify-end">
            <button
              type="button"
              onClick={onClose}
              disabled={saving}
              className="inline-flex items-center justify-center gap-2 rounded-xl border border-slate-200 bg-white px-5 py-2.5 text-sm font-semibold text-slate-700 shadow-sm transition hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-60"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={saving}
              className="inline-flex items-center justify-center gap-2 rounded-xl bg-slate-950 px-5 py-2.5 text-sm font-semibold text-white shadow-sm transition hover:bg-slate-800 disabled:cursor-not-allowed disabled:opacity-60"
            >
              {saving ? <Loader2 size={16} className="animate-spin" /> : <Save size={16} />}
              {saving ? "Saving..." : "Save"}
            </button>
          </div>
        </form>
      </div>
    </ModalFrame>
  );
}

export default function GeneralLedgerPage() {
  const { accountId } = useParams();
  const dispatch = useDispatch();
  const navigate = useNavigate();
  const location = useLocation();
  const [transactionSearchTerm, setTransactionSearchTerm] = useState("");
  const [journalModalOpen, setJournalModalOpen] = useState(false);
  const [journalForm, setJournalForm] = useState({
    side: "debit",
    amount: "",
    description: "",
  });

  const {
    journalEntrySaving,
    journalEntryError,
  } = useSelector((state) => state.accounts);

  const searchParams = useMemo(
    () => new URLSearchParams(location.search),
    [location.search],
  );

  const ledgerType = useMemo(() => {
    const stateType =
      location.state?.entityType || location.state?.account?.entity_type;
    const queryType =
      searchParams.get("type") || searchParams.get("entityType");
    const normalized = (stateType || queryType || "chart").toLowerCase();

    if (["customer", "supplier", "chart"].includes(normalized)) {
      return normalized;
    }

    return "chart";
  }, [location.state, searchParams]);

  const defaultJournalSide = useMemo(() => {
    if (ledgerType === "customer") return "credit";
    if (ledgerType === "supplier") return "debit";
    return "debit";
  }, [ledgerType]);

  useEffect(() => {
    dispatch(clearJournalEntryStatus());
  }, [dispatch, accountId, defaultJournalSide]);

  const listing = useServerList(`/api/accounts/${ledgerType === "customer" ? "customer-ledger" : ledgerType === "supplier" ? "supplier-ledger" : "general-ledger"}/${accountId}`, { search: transactionSearchTerm });
  const generalLedger = listing.data;


  const reloadLedger = listing.reload;
  const account = generalLedger?.account || null;
  const entries = generalLedger?.ledger_entries || [];
  const filteredEntries = entries;
  const totalDebit = generalLedger?.total_debit || "0";
  const totalCredit = generalLedger?.total_credit || "0";
  const closingBalance = generalLedger?.closing_balance || "0";
  const filteredDebit = generalLedger?.filtered_debit || "0";
  const filteredCredit = generalLedger?.filtered_credit || "0";
  const filteredClosingBalance = generalLedger?.filtered_closing_balance || "0";
  const normalizedTransactionSearch = transactionSearchTerm.trim().toLowerCase();

  const pageTitle = getTypeLabel(account?.entity_type || ledgerType);
  const balanceLabel = getBalanceLabel(account?.entity_type || ledgerType);

  const openJournalModal = () => {
    dispatch(clearJournalEntryStatus());
    setJournalForm({ side: defaultJournalSide, amount: "", description: "" });
    setJournalModalOpen(true);
  };

  const closeJournalModal = () => {
    if (journalEntrySaving) return;
    dispatch(clearJournalEntryStatus());
    setJournalModalOpen(false);
  };

  const handleJournalSubmit = async (event) => {
    event.preventDefault();

    const result = await dispatch(
      createGeneralJournalEntry({
        ledger_type: account?.entity_type || ledgerType,
        entity_id: account?.id || Number(accountId),
        account_id: account?.id || Number(accountId),
        side: journalForm.side,
        amount: journalForm.amount,
        description: journalForm.description,
      }),
    );

    if (createGeneralJournalEntry.fulfilled.match(result)) {
      setJournalModalOpen(false);
      setJournalForm({ side: defaultJournalSide, amount: "", description: "" });
      reloadLedger();
    }
  };

  return (
    <div className="space-y-6">
      <CompactPageHeader title={pageTitle} subtitle={account ? `${account.account_code || ""} / ${account.account_name}` : "Account transactions"}><button type="button" className="secondary-btn" onClick={() => navigate(-1)}><ArrowLeft size={14} />Back</button></CompactPageHeader>

      <>
          <div className="stats-grid">
            <LedgerMetric
              title="Total Debit"
              value={formatCurrency(totalDebit)}
              helper="Debit side total"
              icon={TrendingUp}
              accent
            />

            <LedgerMetric
              title="Total Credit"
              value={formatCurrency(totalCredit)}
              helper="Credit side total"
              icon={TrendingDown}
            />

            <LedgerMetric
              title="Transactions"
              value={generalLedger?.records || 0}
              helper="Ledger entries count"
              icon={BadgeDollarSign}
            />

            <LedgerMetric
              title={balanceLabel}
              value={formatCurrency(closingBalance)}
              helper="Latest running balance"
              icon={DollarSign}
            />
          </div>

          <section className="overflow-hidden rounded-3xl border border-slate-200 bg-white shadow-sm">
            <SearchToolbar value={transactionSearchTerm} onChange={setTransactionSearchTerm} placeholder="Search date, reference or amount..." count={listing.pagination?.total_records}><button type="button" className="primary-btn" disabled={!account} onClick={openJournalModal}><NotebookPen size={14} />Journal Entry</button></SearchToolbar>
            <ListFeedback list={listing} />
            <div className="">
              <ResponsiveTable className="record-list-scroll"><table className="w-full text-left text-sm">
                <thead className="border-b border-slate-200 bg-slate-50 text-xs uppercase tracking-[0.12em] text-slate-500">
                  <tr>
                    <th className="px-5 py-3 font-semibold">#</th>
                    <th className="px-5 py-3 font-semibold">Date</th>
                    <th className="px-5 py-3 font-semibold">Description</th>
                    <th className="px-5 py-3 font-semibold">Reference</th>
                    <th className="px-5 py-3 text-right font-semibold">
                      Debit
                    </th>
                    <th className="px-5 py-3 text-right font-semibold">
                      Credit
                    </th>
                    <th className="px-5 py-3 text-right font-semibold">
                      Running Balance
                    </th>
                  </tr>
                </thead>

                <tbody className="divide-y divide-slate-100">
                  {filteredEntries.length === 0 ? (
                    <tr>
                      <td colSpan={7} className="px-5 py-14 text-center">
                        <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl border border-[#ffcf83] bg-[#ffcf83]/30 text-slate-950">
                          <BookOpen size={22} />
                        </div>
                        <p className="mt-3 text-sm font-semibold text-slate-700">
                          {entries.length
                            ? "No matching ledger transactions found."
                            : "No ledger transactions found."}
                        </p>
                        {entries.length ? (
                          <button
                            type="button"
                            className="mt-4 inline-flex items-center gap-2 rounded-xl border border-slate-200 bg-white px-4 py-2.5 text-sm font-semibold text-slate-700 shadow-sm transition hover:bg-slate-50"
                            onClick={() => setTransactionSearchTerm("")}
                          >
                            <X size={16} />
                            Clear Search
                          </button>
                        ) : null}
                      </td>
                    </tr>
                  ) : (
                    filteredEntries.map((entry, index) => {
                      const debit = toNumber(entry.debit);
                      const credit = toNumber(entry.credit);
                      const balance = toNumber(entry.balance);
                      const isOpening =
                        String(entry.date).toLowerCase() === "opening";

                      return (
                        <tr
                          key={
                            entry.id ||
                            `${entry.reference_type}-${entry.reference_id}-${index}`
                          }
                          className="bg-white transition hover:bg-slate-50/80"
                        >
                          <td className="px-5 py-4 text-slate-400">
                            {(listing.pagination?.total_records ?? listing.rows.length) - listing.offset - index}
                          </td>
                          <td className="whitespace-nowrap px-5 py-4 font-medium text-slate-700">
                            {isOpening ? "Opening" : formatDate(entry.date)}
                          </td>
                          <td className="max-w-xs px-5 py-4 text-slate-800">
                            <span className="line-clamp-2">
                              {entry.description || "—"}
                            </span>
                          </td>
                          <td className="px-5 py-4">
                            <span
                              className={`inline-flex rounded-full border px-2.5 py-1 text-xs font-semibold capitalize ${getReferenceBadgeClass(entry.reference_type)}`}
                            >
                              {entry.reference_type || "entry"}
                            </span>
                          </td>
                          <td className="px-5 py-4 text-right font-semibold text-emerald-700">
                            {debit > 0 ? formatCurrency(debit) : "—"}
                          </td>
                          <td className="px-5 py-4 text-right font-semibold text-rose-600">
                            {credit > 0 ? formatCurrency(credit) : "—"}
                          </td>
                          <td
                            className={`px-5 py-4 text-right font-bold ${
                              balance >= 0 ? "text-slate-950" : "text-rose-600"
                            }`}
                          >
                            {formatCurrency(balance)}
                          </td>
                        </tr>
                      );
                    })
                  )}
                </tbody>

                {filteredEntries.length > 0 && (
                  <tfoot className="border-t-2 border-slate-200 bg-slate-50 font-semibold">
                    <tr>
                      <td colSpan={4} className="px-5 py-4 text-slate-700">
                        {normalizedTransactionSearch ? "Filtered Totals" : "Totals"}
                      </td>
                      <td className="px-5 py-4 text-right text-emerald-700">
                        {formatCurrency(
                          normalizedTransactionSearch ? filteredDebit : totalDebit,
                        )}
                      </td>
                      <td className="px-5 py-4 text-right text-rose-600">
                        {formatCurrency(
                          normalizedTransactionSearch ? filteredCredit : totalCredit,
                        )}
                      </td>
                      <td
                        className={`px-5 py-4 text-right ${
                          (normalizedTransactionSearch
                            ? filteredClosingBalance
                            : closingBalance) >= 0
                            ? "text-slate-950"
                            : "text-rose-600"
                        }`}
                      >
                        {formatCurrency(
                          normalizedTransactionSearch
                            ? filteredClosingBalance
                            : closingBalance,
                        )}
                      </td>
                    </tr>
                  </tfoot>
                )}
              </table></ResponsiveTable>
            </div>
          <Pagination pagination={listing.pagination} onPageChange={listing.setPage} loading={listing.loading} label="Ledger" />
          </section>
      </>

      {journalModalOpen ? (
        <GeneralJournalEntryModal
          account={account}
          ledgerType={ledgerType}
          form={journalForm}
          onChange={setJournalForm}
          onClose={closeJournalModal}
          onSubmit={handleJournalSubmit}
          saving={journalEntrySaving}
          error={journalEntryError}
          balanceLabel={balanceLabel}
          closingBalance={closingBalance}
        />
      ) : null}
    </div>
  );
}

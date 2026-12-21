import PaymentModal from "../../components/PaymentModal";
import ManualJournalModal from "../../components/accounts/ManualJournalModal";
import useServerList from "../../hooks/useServerList";
import SearchToolbar from "../../components/common/SearchToolbar";
import Pagination from "../../components/common/Pagination";
import ListFeedback from "../../components/common/ListFeedback";
import ResponsiveTable from "../../components/common/ResponsiveTable";
import CompactPageHeader from "../../components/common/CompactPageHeader";
import CompactStatsCard from "../../components/common/CompactStatsCard";
import { useMemo, useState } from "react";
import { useSelector } from "react-redux";
import { useLocation, useNavigate, useParams } from "react-router-dom";
import { formatCurrency, formatDate } from "../../utils/formatters";
import {
  ArrowLeft,
  BadgeDollarSign,
  BookOpen,
  DollarSign,
  NotebookPen,
  TrendingDown,
  TrendingUp,
  X,
} from "lucide-react";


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

export default function GeneralLedgerPage() {
  const { accountId } = useParams();
  const navigate = useNavigate();
  const location = useLocation();
  const [transactionSearchTerm, setTransactionSearchTerm] = useState("");
  const [journalModalOpen, setJournalModalOpen] = useState(false);
  const [paymentOpen, setPaymentOpen] = useState(false);
  const paymentAdmin = useSelector((state) => state.auth.user?.role) === "admin";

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
    setJournalModalOpen(true);
  };

  return (
    <div className="space-y-6">
      {paymentOpen && <PaymentModal kind={ledgerType} partyId={Number(accountId)} onClose={()=>setPaymentOpen(false)} onSaved={reloadLedger}/>}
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
              title="Posted Opening"
              value={formatCurrency(generalLedger?.posted_opening_balance || 0)}
              helper={`${generalLedger?.records || 0} ledger entries`}
              icon={BadgeDollarSign}
            />

            <LedgerMetric
              title={balanceLabel}
              value={formatCurrency(closingBalance)}
              helper="Latest running balance"
              icon={DollarSign}
            />
          </div>

          {generalLedger?.reconciliation && (generalLedger.reconciliation.has_unposted_opening || Number(generalLedger.reconciliation.balance_difference)) ? <div role="status" className="list-feedback list-error"><span>Balances below use posted journals. Recorded opening: {formatCurrency(generalLedger.recorded_opening_balance)}{generalLedger.reconciliation.has_unposted_opening ? " (not posted)" : ""}. Stored balance: {formatCurrency(generalLedger.reconciliation.stored_current_balance)}. Difference from ledger: {formatCurrency(generalLedger.reconciliation.balance_difference)}. Historical reconciliation is pending approval.</span></div> : null}
          <section className="overflow-hidden rounded-3xl border border-slate-200 bg-white shadow-sm">
            <SearchToolbar value={transactionSearchTerm} onChange={setTransactionSearchTerm} placeholder="Search date, reference or amount..." count={listing.pagination?.total_records}>{paymentAdmin && ledgerType !== "chart" && <button type="button" className="primary-btn" disabled={!account} onClick={()=>setPaymentOpen(true)}>{ledgerType === "supplier" ? "Make Payment" : "Receive Payment"} / History</button>}{paymentAdmin && ledgerType === "chart" && !["1100", "2000"].includes(account?.account_code) && <button type="button" className="secondary-btn" disabled={!account} onClick={openJournalModal}><NotebookPen size={14} />Journal Entry</button>}</SearchToolbar>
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
        <ManualJournalModal
          defaultChartAccountId={account?.id || accountId}
          onClose={() => setJournalModalOpen(false)}
          onSaved={reloadLedger}
        />
      ) : null}
    </div>
  );
}

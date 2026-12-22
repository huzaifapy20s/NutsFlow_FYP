import PaymentModal from "../../components/PaymentModal";
import ReturnModal from "../../components/ReturnModal";
import { useSelector } from "react-redux";
import BillSafetyModal from "../../components/BillSafetyModal";
import useServerList from "../../hooks/useServerList";
import SearchToolbar from "../../components/common/SearchToolbar";
import Pagination from "../../components/common/Pagination";
import ListFeedback from "../../components/common/ListFeedback";
import ResponsiveTable from "../../components/common/ResponsiveTable";
import CompactPageHeader from "../../components/common/CompactPageHeader";
import CompactStatsCard from "../../components/common/CompactStatsCard";
import ActionMenu from "../../components/ActionMenu";
import { useState } from "react";

import { useNavigate } from "react-router-dom";
import {
  Banknote,
  CalendarDays,
  ChevronDown,
  Edit,
  Eye,
  FileText,
  ReceiptText,
  Search,
  Trash2,
  Users,
  WalletCards,
  X,
} from "lucide-react";


import { formatCurrency, paymentStatusLabel } from "../../utils/formatters";



function toNumber(value) {
  const num = Number(value ?? 0);
  return Number.isFinite(num) ? num : 0;
}

function formatDate(value) {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return date.toLocaleDateString();
}

function normalizeStatus(status) {
  return paymentStatusLabel(status);
}

function StatusBadge({ status }) {
  const normalized = String(status || "unpaid").toLowerCase();
  const styles =
    normalized === "paid"
      ? "border-emerald-200 bg-emerald-50 text-emerald-700"
      : normalized === "partial"
        ? "border-amber-200 bg-amber-50 text-amber-800"
        : "border-rose-200 bg-rose-50 text-rose-700";

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-semibold capitalize ${styles}`}
    >
      <span className="h-1.5 w-1.5 rounded-full bg-current" />
      {normalizeStatus(status)}
    </span>
  );
}

const BillMetric = CompactStatsCard;

export default function BillDetailsPage() {

  const navigate = useNavigate();
  const [returnId,setReturnId]=useState(null);
  const [paymentTarget, setPaymentTarget] = useState(null);
  const [safety,setSafety] = useState(null);
  const admin = useSelector(state=>state.auth.user?.role) === "admin";
  const [searchTerm, setSearchTerm] = useState("");
  const [activeActionBill, setActiveActionBill] = useState(null);

  const [sort, setSort] = useState("id:desc");
  const [filters, setFilters] = useState({});
  const listing = useServerList("/api/sales", { ...filters, search: searchTerm, sort_by: sort.split(":")[0], sort_order: sort.split(":")[1] });
  const bills = listing.rows;
  const filteredBills = listing.rows;



  const billStats = { totalAmount: listing.summary.total_amount || "0", paidAmount: listing.summary.paid_amount || "0", balanceDue: listing.summary.balance_due || "0", paidBills: listing.summary.paid_records || 0, dueBills: listing.summary.with_due || 0 };

  const handleViewBill = (billId) => {
    setActiveActionBill(null);
    navigate(`/bills/${billId}`);
  };

  const handleUpdateBill = (billId) => {
    setActiveActionBill(null);
    navigate(`/bills/${billId}/edit`);
  };

  const handleCancelBill = id => {setSafety({id,cancel:true});setActiveActionBill(null);};

  return (
    <div className="space-y-6">
      {paymentTarget&&<PaymentModal kind="customer" partyId={paymentTarget.customer_id} invoiceId={paymentTarget.id} onClose={()=>setPaymentTarget(null)} onSaved={()=>listing.reload()}/>}
      {returnId&&<ReturnModal kind="sales" invoiceId={returnId} onClose={()=>setReturnId(null)} onSaved={()=>listing.reload()}/>}
      {safety&&<BillSafetyModal selection={safety} onClose={()=>setSafety(null)} onSaved={listing.reload}/>}
      <CompactPageHeader title="Bills" subtitle="Sales invoices and collections" />

      <div className="stats-grid">
        <BillMetric
          title="Total bills"
          value={listing.summary.records || 0}
          helper={`${billStats.paidBills} fully paid`}
          icon={ReceiptText}
          accent
        />
        <BillMetric
          title="Sales value"
          value={formatCurrency(billStats.totalAmount)}
          helper="Total bill amount"
          icon={FileText}
        />
        <BillMetric
          title="Collected"
          value={formatCurrency(billStats.paidAmount)}
          helper="Paid amount received"
          icon={Banknote}
        />
        <BillMetric
          title="Due bills"
          value={billStats.dueBills}
          helper={formatCurrency(billStats.balanceDue)}
          icon={Users}
        />
      <BillMetric title="Outstanding" value={formatCurrency(billStats.balanceDue)} icon={WalletCards} />
      </div>

        <section className="overflow-hidden rounded-3xl border border-slate-200 bg-white shadow-sm">
          <SearchToolbar value={searchTerm} onChange={value => { setSearchTerm(value); setActiveActionBill(null); }} placeholder="Search invoice, customer or amount..." count={listing.pagination?.total_records} sort={sort} onSort={setSort} sortOptions={[["id:desc","Latest first"],["id:asc","Oldest first"],["date:desc","Latest date"],["total_amount:desc","Highest value"]]}><button type="button" className="primary-btn" onClick={() => navigate("/sales/pos")}>New Sale</button></SearchToolbar>
          <div className="filter-bar"><label>From<input type="date" aria-label="Bills from" value={filters.date_from || ""} onChange={event => setFilters(current => ({ ...current, date_from: event.target.value }))} /></label><label>To<input type="date" aria-label="Bills to" value={filters.date_to || ""} onChange={event => setFilters(current => ({ ...current, date_to: event.target.value }))} /></label><select aria-label="Bill transaction status" value={filters.transaction_status || ""} onChange={e=>setFilters(current=>({...current,transaction_status:e.target.value}))}><option value="">All bill statuses</option><option value="completed">Completed</option><option value="voided">Cancelled</option></select><select aria-label="Bill payment status" value={filters.payment_status || ""} onChange={event => setFilters(current => ({ ...current, payment_status: event.target.value }))}><option value="">All payment statuses</option><option value="due">With balance due</option><option value="paid">Fully paid</option></select>{Object.values(filters).some(Boolean) && <button type="button" className="clear-filters" onClick={() => setFilters({})}>Clear filters</button>}</div>
        <ListFeedback list={listing} />
        {listing.error || (listing.loading && !filteredBills.length) ? null : filteredBills.length > 0 ? (
            <div className="">
              <ResponsiveTable className="record-list-scroll"><table className="w-full text-left text-sm">
                <thead className="border-b border-slate-200 bg-slate-50/80 text-xs uppercase tracking-[0.12em] text-slate-500">
                  <tr>
                    <th className="px-5 py-4 font-semibold">No.</th>
                    <th className="px-5 py-4 font-semibold">Invoice</th>
                    <th className="px-5 py-4 font-semibold">Customer</th>
                    <th className="px-5 py-4 font-semibold">Date</th>
                    <th className="px-5 py-4 text-right font-semibold">
                      Total
                    </th>
                    <th className="px-5 py-4 text-right font-semibold">Paid</th>
                    <th className="px-5 py-4 text-right font-semibold">
                      Balance
                    </th>
                    <th className="px-5 py-4 font-semibold">Status</th>
                    <th className="px-5 py-4 text-right font-semibold">
                      Actions
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {filteredBills.map((bill, index) => {
                    const balanceDue = toNumber(bill.balance_due);

                    return (
                      <tr
                        key={bill.id}
                        className="bg-white transition hover:bg-slate-50/80"
                      >
                        <td className="px-5 py-4 align-middle text-slate-500">
                          <span className="inline-flex h-7 min-w-7 items-center justify-center rounded-full border border-slate-200 bg-slate-50 px-2 text-xs font-semibold text-slate-600">
                            {(listing.pagination?.total_records ?? listing.rows.length) - listing.offset - index}
                          </span>
                        </td>
                        <td className="px-5 py-4 align-middle">
                          <div className="min-w-0">
                            <p className="font-bold text-slate-950">
                              {bill.invoice_number || `BILL-${bill.id}`}
                            </p>
                            <p className="mt-1 text-xs font-medium text-slate-500">
                              Bill ID: {bill.id}
                            </p>
                          </div>
                        </td>
                        <td className="px-5 py-4 align-middle">
                          <div className="flex items-center gap-2 text-slate-800">
                            <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl border border-slate-200 bg-slate-50 text-slate-600">
                              <Users size={15} />
                            </div>
                            <span className="max-w-[180px] truncate font-semibold">
                              {bill.customer_name || "Walk-in customer"}
                            </span>
                          </div>
                        </td>
                        <td className="px-5 py-4 align-middle text-slate-600">
                          <div className="flex items-center gap-2">
                            <CalendarDays
                              size={15}
                              className="text-slate-400"
                            />
                            {formatDate(bill.sale_date)}
                          </div>
                        </td>
                        <td className="px-5 py-4 text-right align-middle font-semibold text-slate-950">
                          {formatCurrency(bill.total_amount)}
                        </td>
                        <td className="px-5 py-4 text-right align-middle font-semibold text-slate-700">
                          {formatCurrency(bill.paid_amount)}
                        </td>
                        <td className="px-5 py-4 text-right align-middle">
                          <span
                            className={`font-bold ${balanceDue > 0 ? "text-rose-600" : "text-emerald-600"}`}
                          >
                            {formatCurrency(balanceDue)}
                          </span>
                        </td>
                        <td className="px-5 py-4 align-middle">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span className={`status-badge whitespace-nowrap ${bill.sale_status === "voided" ? "status-due" : "status-good"}`}>{bill.sale_status === "voided" ? "Cancelled" : bill.return_status && bill.return_status!=="completed" ? bill.return_status.replaceAll("_"," ") : "Completed"}</span>{bill.sale_status !== "voided" && <StatusBadge status={bill.payment_status} />}{bill.sale_status !== "voided" && (bill.paid_later || bill.paid_in_installments || bill.payment_count > 1 || bill.payment_status === "partial") && <span className="status-badge whitespace-nowrap" title={`${bill.payment_count || 1} active payment(s)`}>{bill.payment_status === "paid" ? bill.paid_in_installments ? "Paid in installments" : "Paid later" : "Installment payment"}</span>}
                          </div>
                        </td>
                        <td className="px-5 py-4 text-right align-middle">
                          <ActionMenu open={activeActionBill === bill.id} onClose={() => setActiveActionBill(null)}>
                            <button
                              type="button"
                              className="inline-flex items-center gap-2 rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm font-semibold text-slate-700 shadow-sm transition hover:border-slate-300 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-60"
                              onClick={() =>
                                setActiveActionBill(
                                  activeActionBill === bill.id ? null : bill.id,
                                )
                              }
                            >
                              Actions
                              <ChevronDown size={15} />
                            </button>

                            {activeActionBill === bill.id ? (
                              <div className="bg-white">
                                <div className="flex items-center justify-between border-b border-slate-200 bg-slate-50 px-3 py-2">
                                  <span className="text-sm font-semibold text-slate-700">
                                    Quick actions
                                  </span>
                                  <button
                                    type="button"
                                    className="rounded-lg p-1 text-slate-500 hover:bg-white hover:text-slate-900"
                                    onClick={() => setActiveActionBill(null)}
                                    aria-label="Close actions"
                                  >
                                    <X size={15} />
                                  </button>
                                </div>
                                <div className="flex flex-col gap-1 p-2">
                                  {admin && bill.customer_id && <button type="button" className="secondary-btn" onClick={()=>{setPaymentTarget(bill);setActiveActionBill(null);}}>Receive Payment / History</button>}
                                  <button
                                    type="button"
                                    className="flex items-center gap-2 rounded-lg px-3 py-2 text-left text-sm font-medium text-slate-700 transition hover:bg-slate-100"
                                    onClick={() => handleViewBill(bill.id)}
                                  >
                                    <Eye size={16} />
                                    View Bill
                                  </button>{admin&&bill.sale_status==="completed"&&<button className="secondary-btn" onClick={()=>{setReturnId(bill.id);setActiveActionBill(null);}}>Return Items</button>}{admin&&<button type="button" className="secondary-btn" onClick={()=>{setSafety({id:bill.id});setActiveActionBill(null);}}>View History</button>}<button type="button" className="secondary-btn" onClick={()=>navigate(`/bills/${bill.id}?print=1`)}>Print Bill</button>
                                  <button
                                    type="button"
                                    className="flex items-center gap-2 rounded-lg px-3 py-2 text-left text-sm font-medium text-slate-700 transition hover:bg-slate-100"
                                    style={{display:admin && bill.sale_status==="completed" ? undefined : "none"}} disabled={!admin || bill.sale_status!=="completed"} onClick={() => handleUpdateBill(bill.id)}
                                  >
                                    <Edit size={16} />
                                    Update
                                  </button>
                                  <button
                                    type="button"
                                    className="flex items-center gap-2 rounded-lg px-3 py-2 text-left text-sm font-medium text-red-600 transition hover:bg-red-50"
                                    style={{display:admin && bill.sale_status==="completed" ? undefined : "none"}} disabled={!admin || bill.sale_status!=="completed"} onClick={() => handleCancelBill(bill.id)}
                                  >
                                    <Trash2 size={16} />
                                    Cancel Bill
                                  </button>
                                </div>
                              </div>
                            ) : null}
                          </ActionMenu>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table></ResponsiveTable>
            </div>
          ) : (
            <div className="px-6 py-14 text-center">
              <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl border border-[#ffcf83] bg-[#ffcf83]/30 text-slate-950">
                <ReceiptText size={22} />
              </div>
              <h3 className="mt-4 text-base font-bold text-slate-950">
                {bills.length ? "No matching bills found" : "No bills found"}
              </h3>
              <p className="mt-2 text-sm text-slate-500">
                {bills.length
                  ? "Try another customer name, invoice number, date, or amount."
                  : "There are no bills to display at the moment."}
              </p>
            </div>
          )}

      <Pagination pagination={listing.pagination} onPageChange={listing.setPage} loading={listing.loading} />
      </section>
    </div>
  );
}

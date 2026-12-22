import PaymentModal from "../../components/PaymentModal";
import ReturnModal from "../../components/ReturnModal";
import { PurchaseHistory, PurchaseCancelModal } from "../../components/PurchaseSafety";
import { printPurchaseInvoice } from "../../utils/purchaseInvoice";
import usePurchasePreview from "../../hooks/usePurchasePreview";
import "./purchases.css";
import ModalFrame from "../../components/common/ModalFrame";
import useServerList from "../../hooks/useServerList";
import SearchToolbar from "../../components/common/SearchToolbar";
import Pagination from "../../components/common/Pagination";
import ListFeedback from "../../components/common/ListFeedback";
import ResponsiveTable from "../../components/common/ResponsiveTable";
import CompactPageHeader from "../../components/common/CompactPageHeader";
import CompactStatsCard from "../../components/common/CompactStatsCard";
import VariantForm from "../../components/VariantForm";
import VariantPicker from "../../components/VariantPicker";
import { unitFactor, calculateLine, sumMoney, invoiceTotals, stockDisplay } from "../../utils/uom";
import ActionMenu from "../../components/ActionMenu";
import { useEffect, useState } from "react";
import { useDispatch, useSelector } from "react-redux";
import axiosClient from "../../api/axiosClient";
import {
  AlertCircle,
  BadgeDollarSign,
  Boxes,
  Building2,
  ChevronDown,
  Eye,
  Pencil,
  Plus,
  Save,
  Search,
  Trash2,
  Truck,
  X,
} from "lucide-react";
import {
  addPurchaseLine,
  removePurchaseLine,
  resetPurchaseDraft,
  setPurchaseDraft,
  setPurchaseField,
  submitPurchase,
  updatePurchase,
  updatePurchaseLine,
} from "../../features/purchases/purchasesSlice";
import { fetchSuppliers } from "../../features/suppliers/suppliersSlice";
import { fetchItems } from "../../features/items/itemsSlice";
import { fetchChartOfAccounts, fetchFinancialAccounts, fetchSupplierAccounts } from "../../features/accounts/accountsSlice";
import { paymentStatusLabel, formatCurrency, formatDate, formatRate, formatInputDecimal, formatDecimal } from "../../utils/formatters";

const salePriceInput = value => value == null || value === "" ? "" : Number(formatDecimal(value)).toFixed(2);

const accentColor = "#ffcf83";
const invoiceYearSuffix = String(new Date().getFullYear()).slice(-2);

const PurchaseMetric = CompactStatsCard;

function DetailBlock({ label, value, wide = false }) {
  return (
    <div className={`rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3 ${wide ? "sm:col-span-2" : ""}`}>
      <p className="text-xs font-semibold uppercase tracking-[0.14em] text-slate-500">{label}</p>
      <p className="mt-1 break-words text-sm font-semibold leading-6 text-slate-950">{value}</p>
    </div>
  );
}

function PurchaseStatus({ due, status }) {
  const balanceDue = Number(due || 0);
  const isDue = balanceDue > 0;

  return (
    <span
      className={`inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-full border px-2 py-0.5 text-[11px] font-semibold ${
        isDue ? "border-amber-200 bg-amber-50 text-amber-700" : "border-emerald-200 bg-emerald-50 text-emerald-700"
      }`}
    >
      <span className={`h-1.5 w-1.5 rounded-full ${isDue ? "bg-amber-500" : "bg-emerald-500"}`} />
      {paymentStatusLabel(status || (isDue ? "unpaid" : "paid"))}
    </span>
  );
}

export default function PurchasePage() {
  const dispatch = useDispatch();
  const paymentAdmin = useSelector(state => state.auth.user?.role) === "admin";
  const [returnId,setReturnId]=useState(null);
  const [paymentTarget, setPaymentTarget] = useState(null);
  const { draft, submitting, error } = useSelector((state) => state.purchases);
  const { list: suppliers } = useSelector((state) => state.suppliers);
  const { list: items } = useSelector((state) => state.items);
  const { financialAccounts, chartAccounts } = useSelector((state) => state.accounts);
  const allAccounts = Array.isArray(financialAccounts) ? financialAccounts : [];
  const accountOptions = allAccounts.filter((account) => account.is_active && ["cash", "bank"].includes(account.account_type));
  const selectedPaymentAccount = accountOptions.find((account) => String(account.id) === String(draft.payment_account_id));
  const paymentChoices = [{ type: "cash", label: "Cash", code: "1000" }, { type: "bank", label: "Bank Account", code: "1010" }].map((choice) => {
    const chart = (Array.isArray(chartAccounts) ? chartAccounts : []).find((account) => account.account_code === choice.code);
    const account = selectedPaymentAccount?.account_type === choice.type ? selectedPaymentAccount
      : accountOptions.find((account) => account.account_type === choice.type && account.chart_account_id === chart?.id)
        || accountOptions.find((account) => account.account_type === choice.type);
    return { ...choice, account };
  });
  const supplierOptions = Array.isArray(suppliers) ? suppliers : [];
  const itemOptions = Array.isArray(items) ? items : [];
  const purchaseLines = Array.isArray(draft.purchase_items) ? draft.purchase_items : [];
  const admin = useSelector(state => state.auth.user?.role) === "admin";
  const [creatingForLine, setCreatingForLine] = useState(null);
  const selectVariant = (index, item) => {
    for (const [field, value] of Object.entries({ item_id: String(item.id), selected_unit: item.default_purchase_unit,
      sale_price: salePriceInput(item.sale_price), expected_sale_price: item.sale_price, pricing_unit: item.purchase_pricing_unit, unit_cost: formatInputDecimal(item.purchase_price || "0"), actual_measured_quantity: "" })) {
      dispatch(updatePurchaseLine({ index, field, value }));
    }
  };
  const variantCreated = async item => {
    await dispatch(fetchItems());
    if (item.is_sellable !== false) selectVariant(creatingForLine, item);
    setCreatingForLine(null);
  };
  const [selectedPurchase, setSelectedPurchase] = useState(null);
  const [purchaseTab, setPurchaseTab] = useState("Details");
  const [cancelPurchaseId, setCancelPurchaseId] = useState(null);
  const [activeActionPurchase, setActiveActionPurchase] = useState(null);
  const [loadingPurchaseId, setLoadingPurchaseId] = useState(null);
  const [viewError, setViewError] = useState(null);
  const [editingId, setEditingId] = useState(null);
  const [isPurchaseModalOpen, setIsPurchaseModalOpen] = useState(false);
  const [searchTerm, setSearchTerm] = useState("");
  const [paymentError, setPaymentError] = useState("");
  const [pendingPaymentType, setPendingPaymentType] = useState("");

  useEffect(() => {
    if (!isPurchaseModalOpen) return;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => { document.body.style.overflow = previousOverflow; };
  }, [isPurchaseModalOpen]);

  const [sort, setSort] = useState("id:desc");
  const [listingFilters, setListingFilters] = useState({});
  const listing = useServerList("/api/purchases", { ...listingFilters, search: searchTerm, sort_by: sort.split(":")[0], sort_order: sort.split(":")[1] });
  const purchases = listing.rows;
  const filteredPurchases = listing.rows;

  const purchaseStats = { totalPurchases: listing.summary.records || 0, totalAmount: Number(listing.summary.total_amount || 0), totalDue: Number(listing.summary.balance_due || 0), paidAmount: Number(listing.summary.paid_amount || 0), purchasesWithDue: listing.summary.with_due || 0 };

  const purchaseCalculation = row => {
    const item = itemOptions.find(item => String(item.id) === String(row.item_id));
    return item ? calculateLine(item, row, true) : { line_total: "0.00", error: "Select an item." };
  };
  const draftSubtotal = Number(sumMoney(purchaseLines.map(row => purchaseCalculation(row).line_total)));
  const draftPaidAmount = parseFloat(draft.paid_amount) || 0;
  let draftTotal = 0;
  let totalsError = "";
  try { draftTotal = Number(invoiceTotals(String(draftSubtotal), { discount: draft.discount_amount, tax: draft.tax_amount }).total); }
  catch (error) { totalsError = error.message; }
  const draftBalanceDue = Math.max(draftTotal - draftPaidAmount, 0);

  const previewReady = purchaseLines.every(row => !row.item_id || !purchaseCalculation(row).error);
  const costPreview = usePurchasePreview({
    discount_amount: draft.discount_amount || "0", tax_amount: draft.tax_amount || "0",
    purchase_items: purchaseLines.map((row, row_index) => ({ ...row, row_index })).filter(row => row.item_id),
  }, admin && isPurchaseModalOpen && !editingId && previewReady);

  useEffect(() => {
    if (!isPurchaseModalOpen) return;
    dispatch(fetchSuppliers()); dispatch(fetchItems()); dispatch(fetchFinancialAccounts()); dispatch(fetchChartOfAccounts());
  }, [dispatch, isPurchaseModalOpen]);

  const handleOpenCreateModal = () => {
    setPendingPaymentType("");
    setPaymentError("");
    dispatch(fetchFinancialAccounts());
    dispatch(resetPurchaseDraft());
    setEditingId(null);
    setSelectedPurchase(null);
    setViewError(null);
    setActiveActionPurchase(null);
    setIsPurchaseModalOpen(true);
  };

  const handleClosePurchaseModal = () => {
    dispatch(resetPurchaseDraft());
    setEditingId(null);
    setActiveActionPurchase(null);
    setIsPurchaseModalOpen(false);
  };

  const handleSubmit = async (event) => {
    event.preventDefault();
    if (submitting) return;
    setPaymentError("");
    if (totalsError) { setPaymentError(totalsError); return; }
    const invalid = purchaseLines.map(purchaseCalculation).find(line => line.error);
    if (invalid) { setPaymentError(invalid.error); return; }
    const payload = { ...draft, due_date: draft.due_date || null, purchase_items: purchaseLines.map(row => ({
      item_id: row.item_id, quantity: row.quantity, selected_unit: row.selected_unit,
      pricing_unit: row.pricing_unit, unit_cost: row.unit_cost,
      ...(row.sale_price != null ? { sale_price: row.sale_price, expected_sale_price: row.expected_sale_price } : {}),
    })) };
    if (draftPaidAmount > 0 && !selectedPaymentAccount) {
      if (!pendingPaymentType) {
        setPaymentError("Select Cash or Bank Account for the paid amount.");
        return;
      }
      try {
        const refreshedAccounts = await dispatch(fetchFinancialAccounts()).unwrap();
        const choice = paymentChoices.find((choice) => choice.type === pendingPaymentType);
        const chart = (Array.isArray(chartAccounts) ? chartAccounts : []).find((chart) => chart.account_code === choice.code);
        const eligibleAccounts = refreshedAccounts.filter((account) => account.is_active && account.account_type === pendingPaymentType);
        const account = eligibleAccounts.find((account) => account.chart_account_id === chart?.id) || eligibleAccounts[0];
        if (!account) {
          setPaymentError("Unable to load the selected cash/bank account. Please refresh and try again.");
          return;
        }
        payload.payment_account_id = String(account.id);
        dispatch(setPurchaseField({ field: "payment_account_id", value: payload.payment_account_id }));
      } catch {
        setPaymentError("Unable to load payment accounts. Please try again.");
        return;
      }
    }
    const resultAction = editingId
      ? await dispatch(updatePurchase({ purchaseId: editingId, payload }))
      : await dispatch(submitPurchase(payload));

    if (editingId ? updatePurchase.fulfilled.match(resultAction) : submitPurchase.fulfilled.match(resultAction)) {
      await listing.reload();
      await dispatch(fetchSuppliers());
      dispatch(fetchItems());
      dispatch(fetchFinancialAccounts());
      setEditingId(null);
      setIsPurchaseModalOpen(false);
    }
  };

  const handleView = async (purchaseId, tab = "Details") => {
    setPurchaseTab(tab);
    setSelectedPurchase(null);
    setViewError(null);
    setLoadingPurchaseId(purchaseId);
    setActiveActionPurchase(null);

    try {
      const response = await axiosClient.get(`/api/purchases/${purchaseId}`);
      setSelectedPurchase(response.data.data);
    } catch (error) {
      setViewError(error.response?.data?.message || "Unable to load purchase details.");
    } finally {
      setLoadingPurchaseId(null);
    }
  };

  useEffect(() => {
    const invoice = new URLSearchParams(window.location.search).get("invoice");
    if (!invoice) return;
    let live = true;
    axiosClient.get(`/api/purchases/${invoice}`).then(response => { if (live) setSelectedPurchase(response.data.data); });
    return () => { live = false; };
  }, []);

  const handleEdit = async (purchaseId) => {
    setSelectedPurchase(null);
    setViewError(null);
    setLoadingPurchaseId(purchaseId);
    setActiveActionPurchase(null);

    try {
      const response = await axiosClient.get(`/api/purchases/${purchaseId}`);
      const purchase = response.data.data;
      if (purchase.purchase_status !== "completed") throw new Error("Cancelled purchases cannot be edited.");
      dispatch(setPurchaseDraft({
        expected_revision: purchase.revision, reason: "", original_paid: purchase.paid_amount,
        ...purchase,
        supplier_id: purchase.supplier?.id || "",
        payment_account_id: purchase.payment_account_id || "",
      }));
      setEditingId(purchaseId);
      setPendingPaymentType("");
      setPaymentError("");
      setIsPurchaseModalOpen(true);
    } catch (error) {
      setViewError(error.response?.data?.message || "Unable to load purchase for editing.");
    } finally {
      setLoadingPurchaseId(null);
    }
  };

  const handleCancelEdit = () => {
    dispatch(resetPurchaseDraft());
    setEditingId(null);
    setIsPurchaseModalOpen(false);
  };

  const refreshPurchaseData = () => {
    listing.reload();dispatch(fetchSuppliers());dispatch(fetchSupplierAccounts());
    dispatch(fetchItems());dispatch(fetchFinancialAccounts());
    if (selectedPurchase) void handleView(selectedPurchase.id, purchaseTab);
  };
  const handlePrint = async purchaseId => {
    setActiveActionPurchase(null);
    try {
      const response = await axiosClient.get(`/api/purchases/${purchaseId}`);
      printPurchaseInvoice(response.data.data);
    } catch(error) {setViewError(error.response?.data?.message || "Unable to print purchase invoice.");}
  };

  return (
    <div className="space-y-6">
      {paymentTarget&&<PaymentModal kind="supplier" partyId={paymentTarget.supplier_id} invoiceId={paymentTarget.id} onClose={()=>setPaymentTarget(null)} onSaved={()=>listing.reload()}/>}
      {returnId&&<ReturnModal kind="purchases" invoiceId={returnId} onClose={()=>setReturnId(null)} onSaved={()=>listing.reload()}/>}
      {cancelPurchaseId && <PurchaseCancelModal purchaseId={cancelPurchaseId} onClose={()=>setCancelPurchaseId(null)} onSaved={refreshPurchaseData}/>}
      <CompactPageHeader title="Purchases" subtitle="Supplier invoices and payments" />

      <section className="stats-grid">
        <PurchaseMetric title="Total Purchases" value={purchaseStats.totalPurchases} helper="Recorded purchase bills" icon={Truck} accent />
        <PurchaseMetric title="Purchase Value" value={formatCurrency(purchaseStats.totalAmount)} helper="Total supplier purchases" icon={BadgeDollarSign} />
        <PurchaseMetric title="Paid Amount" value={formatCurrency(purchaseStats.paidAmount)} helper="Estimated paid from records" icon={Building2} accent />
        <PurchaseMetric title="Bills With Due" value={purchaseStats.purchasesWithDue} helper="Purchases with balance due" icon={AlertCircle} />
        <PurchaseMetric title="Supplier Balance Due" value={formatCurrency(purchaseStats.totalDue)} icon={BadgeDollarSign} />
      </section>

      {viewError ? (
        <section className="rounded-2xl border border-red-200 bg-red-50 px-4 py-3 text-sm font-medium text-red-700 shadow-sm">
          {viewError}
        </section>
      ) : null}

      {!isPurchaseModalOpen && error ? (
        <section className="rounded-2xl border border-red-200 bg-red-50 px-4 py-3 text-sm font-medium text-red-700 shadow-sm">
          {error}
        </section>
      ) : null}

      <section className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">
        <SearchToolbar value={searchTerm} onChange={value => { setSearchTerm(value); setActiveActionPurchase(null); }} placeholder="Search invoice, supplier or amount..." count={listing.pagination?.total_records} sort={sort} onSort={setSort} sortOptions={[["id:desc","Latest first"],["id:asc","Oldest first"],["date:desc","Latest date"],["total_amount:desc","Highest value"]]}>
          <button type="button" className="primary-btn" onClick={handleOpenCreateModal}><Plus size={14} />New Purchase</button>
        </SearchToolbar>
        <div className="filter-bar"><label>From<input type="date" aria-label="Purchases from" value={listingFilters.date_from || ""} onChange={event => setListingFilters(current => ({ ...current, date_from: event.target.value }))} /></label><label>To<input type="date" aria-label="Purchases to" value={listingFilters.date_to || ""} onChange={event => setListingFilters(current => ({ ...current, date_to: event.target.value }))} /></label><select aria-label="Purchase payment status" value={listingFilters.payment_status || ""} onChange={event => setListingFilters(current => ({ ...current, payment_status: event.target.value }))}><option value="">All payment statuses</option><option value="due">With balance due</option><option value="paid">Fully paid</option></select><select aria-label="Purchase transaction status" value={listingFilters.transaction_status || ""} onChange={event=>setListingFilters(current=>({...current,transaction_status:event.target.value}))}><option value="">All purchase statuses</option><option value="completed">Completed</option><option value="cancelled">Cancelled</option></select>{Object.values(listingFilters).some(Boolean) && <button type="button" className="clear-filters" onClick={() => setListingFilters({})}>Clear filters</button>}</div>
        <ListFeedback list={listing} />
        {listing.error || (listing.loading && !filteredPurchases.length) ? null : filteredPurchases.length ? (
          <div className="">
            <ResponsiveTable className="purchase-list-scroll"><table className="purchase-list-table min-w-full text-left text-sm">
              <thead className="border-b border-slate-200 bg-slate-50/80 text-xs uppercase tracking-[0.12em] text-slate-500">
                <tr>
                  <th className="w-[82px] px-5 py-3 font-semibold">No.</th>
                  <th className="w-[130px] px-5 py-3 font-semibold">Purchase ID</th>
                  <th className="px-5 py-3 font-semibold">Invoice</th>
                  <th className="px-5 py-3 font-semibold">Supplier</th>
                  <th className="px-5 py-3 font-semibold">Date</th>
                  <th className="px-5 py-3 text-right font-semibold">Total</th>
                  <th className="px-5 py-3 text-right font-semibold">Due Balance</th>
                  <th className="w-[130px] px-5 py-3 text-right font-semibold">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 bg-white">
                {filteredPurchases.map((purchase, index) => {
                  const hasDue = Number(purchase.balance_due || 0) > 0;
                  const isLoading = loadingPurchaseId === purchase.id;

                  return (
                    <tr key={purchase.id || index} className="group transition hover:bg-[#ffcf83]/[0.08]">
                      <td className="px-5 py-4 align-middle">
                        <span className="inline-flex h-8 min-w-8 items-center justify-center rounded-lg border border-slate-200 bg-slate-50 px-2 text-xs font-bold tabular-nums text-slate-600 group-hover:border-[#ffcf83]/70 group-hover:bg-white">
                          #{(listing.pagination?.total_records ?? listing.rows.length) - listing.offset - index}
                        </span>
                      </td>
                      <td className="px-5 py-4 align-middle">
                        <span className="purchase-record-id inline-flex rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-xs font-bold tabular-nums text-slate-700 shadow-sm">
                          {purchase.id}
                        </span>
                      </td>
                      <td className="px-5 py-4 align-middle">
                        <button
                          type="button"
                          className="font-semibold text-slate-950 transition hover:text-slate-700"
                          onClick={() => handleView(purchase.id)}
                        >
                          {purchase.invoice_number || `INV-${purchase.id}`}
                        </button>
                        <div className="mt-1 flex flex-wrap items-center gap-1.5">
                          <span className="whitespace-nowrap text-[10px] text-slate-500">{purchase.purchase_status === "cancelled" ? "Cancelled" : purchase.return_status && purchase.return_status!=="completed" ? purchase.return_status.replaceAll("_"," ") : "Completed"}</span>{purchase.purchase_status !== "cancelled" && <PurchaseStatus due={purchase.balance_due} status={purchase.payment_status} />}{purchase.purchase_status !== "cancelled" && (purchase.paid_in_installments || purchase.paid_later) && <span className="status-badge whitespace-nowrap">{purchase.paid_in_installments ? "Paid in installments" : "Paid later"}</span>}
                        </div>
                      </td>
                      <td className="px-5 py-4 align-middle">
                        <div className="">
                          <p className="font-semibold text-slate-900">{purchase.supplier_name || "-"}</p>
                          <p className="mt-1 text-xs font-medium text-slate-500">Supplier purchase record</p>
                        </div>
                      </td>
                      <td className="px-5 py-4 align-middle">
                        <span className="purchase-record-date inline-flex rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1.5 text-sm font-semibold text-slate-700">
                          {formatDate(purchase.purchase_date)}
                        </span>
                      </td>
                      <td className="px-5 py-4 text-right align-middle">
                        <span className="font-semibold tabular-nums text-slate-950">{formatCurrency(purchase.total_amount)}</span>
                      </td>
                      <td className="px-5 py-4 text-right align-middle">
                        <div
                          className={`purchase-record-balance ml-auto inline-flex flex-col rounded-xl border px-3 py-2 text-right ${
                            hasDue
                              ? "border-[#ffcf83]/70 bg-[#ffcf83]/20 text-slate-950"
                              : "border-slate-200 bg-slate-50 text-slate-700"
                          }`}
                        >
                          <span className="font-semibold tabular-nums">{formatCurrency(purchase.balance_due)}</span>
                          <span className="mt-0.5 text-[11px] font-semibold uppercase tracking-[0.12em] text-slate-500">
                            {hasDue ? (purchase.is_overdue ? `Overdue ${purchase.overdue_days}d` : "Due") : "Clear"}
                          </span>
                          {purchase.due_date && (
                            <span className={`mt-0.5 text-[10px] font-medium ${purchase.is_overdue ? "text-rose-700" : "text-slate-500"}`}>
                              Due {formatDate(purchase.due_date)}
                            </span>
                          )}
                        </div>
                      </td>
                      <td className="px-5 py-4 text-right align-middle">
                        <ActionMenu open={activeActionPurchase === purchase.id} onClose={() => setActiveActionPurchase(null)}>
                          <button
                            type="button"
                            className="inline-flex items-center gap-2 rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm font-semibold text-slate-700 shadow-sm transition hover:border-slate-300 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-60"
                            onClick={() => setActiveActionPurchase(activeActionPurchase === purchase.id ? null : purchase.id)}
                            disabled={isLoading}
                          >
                            {isLoading ? "Loading" : "Actions"}
                            <ChevronDown size={15} />
                          </button>

                          {activeActionPurchase === purchase.id ? (
                            <div className="bg-white">
                              <div className="flex items-center justify-between border-b border-slate-200 bg-slate-50 px-3 py-2">
                                <span className="text-sm font-semibold text-slate-700">Quick actions</span>
                                <button
                                  type="button"
                                  className="rounded-lg p-1 text-slate-500 hover:bg-white hover:text-slate-900"
                                  onClick={() => setActiveActionPurchase(null)}
                                  aria-label="Close actions"
                                >
                                  <X size={15} />
                                </button>
                              </div>
                              <div className="flex flex-col gap-1 p-2">
                                  {paymentAdmin && purchase.supplier_id && <button type="button" className="secondary-btn" onClick={()=>{setPaymentTarget(purchase);setActiveActionPurchase(null);}}>Make Payment / History</button>}
                                <button
                                  type="button"
                                  className="flex items-center gap-2 rounded-lg px-3 py-2 text-left text-sm font-medium text-slate-700 transition hover:bg-slate-100"
                                  onClick={() => {
                                    handleView(purchase.id);
                                    setActiveActionPurchase(null);
                                  }}
                                >
                                  <Eye size={16} />
                                  View
                                </button>{admin&&purchase.purchase_status==="completed"&&<button className="secondary-btn" onClick={()=>{setReturnId(purchase.id);setActiveActionPurchase(null);}}>Return Items</button>}
                                <button type="button" className="secondary-btn" onClick={()=>handlePrint(purchase.id)}>Print Invoice</button>
                                <button type="button" className="secondary-btn" onClick={()=>handleView(purchase.id,"History")}>View History</button>
                                <button
                                  type="button"
                                  className="flex items-center gap-2 rounded-lg px-3 py-2 text-left text-sm font-medium text-slate-700 transition hover:bg-slate-100"
                                  style={{display:admin && purchase.purchase_status === "completed" ? undefined : "none"}}
                                  onClick={() => {
                                    handleEdit(purchase.id);
                                    setActiveActionPurchase(null);
                                  }}
                                >
                                  <Pencil size={16} />
                                  Update
                                </button>
                                <button
                                  type="button"
                                  className="flex items-center gap-2 rounded-lg px-3 py-2 text-left text-sm font-medium text-red-600 transition hover:bg-red-50"
                                  style={{display:admin && purchase.purchase_status === "completed" ? undefined : "none"}}
                                  onClick={() => {
                                    setCancelPurchaseId(purchase.id);
                                    setActiveActionPurchase(null);
                                  }}
                                >
                                  <Trash2 size={16} />
                                  Cancel Purchase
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
          <div className="flex flex-col items-center justify-center px-6 py-16 text-center">
            <div className="mb-4 flex h-14 w-14 items-center justify-center rounded-2xl border border-[#ffcf83] bg-[#ffcf83]/25 text-slate-950">
              <Boxes size={26} />
            </div>
            <h3 className="text-base font-semibold text-slate-950">
              {purchases.length ? "No matching purchases found" : "No purchases found"}
            </h3>
            <p className="mt-2 max-w-md text-sm leading-6 text-slate-500">
              {purchases.length
                ? "Try another invoice number, supplier, date, amount, or payment status."
                : "Create your first supplier purchase from the add purchase modal to start updating stock and payable records."}
            </p>
            {purchases.length ? (
              <button
                type="button"
                className="mt-5 inline-flex items-center gap-2 rounded-xl border border-slate-200 bg-white px-4 py-2.5 text-sm font-semibold text-slate-700 shadow-sm transition hover:bg-slate-50"
                onClick={() => {
                  setSearchTerm("");
                  setActiveActionPurchase(null);
                }}
              >
                <X size={16} />
                Clear Search
              </button>
            ) : null}
          </div>
        )}
      <Pagination pagination={listing.pagination} onPageChange={listing.setPage} loading={listing.loading} />
      </section>

      {isPurchaseModalOpen ? (
        <ModalFrame label="Purchase invoice" onClose={handleClosePurchaseModal} managed>
          <div role="dialog" aria-modal="true" aria-labelledby="purchase-editor-title" className="flex h-[96dvh] w-full max-w-[1440px] flex-col overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-2xl">
            <div className="h-1.5 w-full" style={{ backgroundColor: accentColor }} />
            <div className="flex items-start justify-between gap-4 border-b border-slate-200 px-5 py-3">
              <div>
                <p className="text-xs font-semibold uppercase tracking-[0.16em] text-slate-500">
                  {editingId ? "Update Purchase" : "New Purchase"}
                </p>
                <h3 id="purchase-editor-title" className="mt-0.5 text-lg font-bold text-slate-950">
                  {editingId ? `Edit purchase #${editingId}` : "Create Purchase"}
                </h3>
                <p className="mt-1 text-sm text-slate-500">Add items on the left. Review the bill and payment on the right.</p>
              </div>
              <button
                type="button"
                className="rounded-xl border border-slate-200 bg-white p-2 text-slate-500 transition hover:bg-slate-50 hover:text-slate-900"
                onClick={handleClosePurchaseModal}
                aria-label="Close purchase form"
              >
                <X size={20} />
              </button>
            </div>

            <form className="grid min-h-0 flex-1 overflow-y-auto lg:grid-cols-[minmax(0,1fr)_340px] lg:overflow-hidden" onSubmit={handleSubmit}>
              <div className="flex min-h-0 min-w-0 flex-col gap-4 bg-slate-50 p-4 lg:overflow-hidden lg:p-5">
                <div className="grid gap-3 sm:grid-cols-[minmax(0,1fr)_minmax(180px,0.65fr)]">
                  <div>
                    <label className="label" htmlFor="purchase-supplier">Supplier</label>
                    <select id="purchase-supplier" required value={draft.supplier_id} onChange={(e) => dispatch(setPurchaseField({ field: "supplier_id", value: e.target.value }))}>
                      <option value="">Select supplier</option>
                      {supplierOptions.map((supplier) => <option key={supplier.id} value={supplier.id}>{supplier.supplier_name}</option>)}
                    </select>
                  </div>
                  <div>
                    <label className="label" htmlFor="purchase-invoice">Invoice</label>
                    <input id="purchase-invoice" value={draft.invoice_number || ""} readOnly placeholder={`Auto: PINV-${invoiceYearSuffix}-000001`} className="bg-slate-100 text-slate-500" />
                  </div>
                </div>

                <section className="flex min-h-[180px] flex-1 flex-col overflow-hidden rounded-xl border border-slate-200 bg-white">
                  <div className="flex shrink-0 items-center justify-between gap-3 border-b border-slate-200 px-4 py-3">
                    <div className="flex items-center gap-2">
                      <Boxes size={18} className="text-slate-500" />
                      <h4 className="text-sm font-bold">Purchase items</h4>
                      <span className="rounded-full bg-slate-100 px-2 py-0.5 text-xs font-semibold text-slate-500">{purchaseLines.length}</span>
                    </div>
                    <button type="button" className="inline-flex items-center gap-1.5 rounded-lg bg-slate-950 px-3 py-2 text-xs font-semibold text-white hover:bg-slate-800" onClick={() => dispatch(addPurchaseLine())}>
                      <Plus size={14} className="text-[#ffcf83]" /> Add item
                    </button>
                  </div>
                  <div className="min-h-0 flex-1 overflow-y-auto p-3">
                    <div className="space-y-2">
                      {purchaseLines.map((row, index) => {
                        const item = itemOptions.find(item => String(item.id) === String(row.item_id));
                        const lineTotal = purchaseCalculation(row).line_total;
                        const projected = costPreview.rows.find(line => line.row_index === index);
                        return (
                          <div key={index} className="purchase-entry-row">
                            <div className="purchase-entry-search">
                              <label className="label">Search item {index + 1}</label>
                              <VariantPicker overlay purchase items={itemOptions} value={row.item_id} label={`Search purchase variant ${index + 1}`}
                                onChange={item => selectVariant(index, item)} onCreate={admin ? () => setCreatingForLine(index) : undefined} />
                            </div>
                            <div>
                              <label className="label" htmlFor={`purchase-qty-${index}`}>Quantity</label>
                              <div className="purchase-unit-input">
                              <select aria-label={`Purchase unit ${index + 1}`} value={row.selected_unit || item?.default_purchase_unit || ""} onChange={e => dispatch(updatePurchaseLine({ index, field: "selected_unit", value: e.target.value }))}>
                                {(item?.allowed_purchase_units || []).map(unit => <option key={unit}>{unit}</option>)}
                              </select>
                              <input id={`purchase-qty-${index}`} required type="number" min="0.000000001" step="any" value={row.quantity} onChange={(e) => dispatch(updatePurchaseLine({ index, field: "quantity", value: e.target.value }))} />
                              </div>
                            </div>
                            <div>
                              <label className="label" htmlFor={`purchase-cost-${index}`}>Purchase Price</label>
                              <div className="purchase-unit-input">
                              <select aria-label={`Purchase pricing unit ${index + 1}`} value={row.pricing_unit || item?.purchase_pricing_unit || ""} onChange={e => dispatch(updatePurchaseLine({ index, field: "pricing_unit", value: e.target.value }))}>
                                {(item?.unit === "g" ? ["kg", "g", "mg"] : [item?.unit]).filter(Boolean).map(unit => <option key={unit}>{unit}</option>)}
                              </select>
                              <input id={`purchase-cost-${index}`} required type="number" min="0.00000001" step="any" value={row.unit_cost} onChange={(e) => dispatch(updatePurchaseLine({ index, field: "unit_cost", value: e.target.value }))} />
                              </div>
                            {item?.latest_purchase_price != null && <p className="purchase-previous-rate">Previous purchase: {formatRate(item.latest_purchase_price, item.purchase_pricing_unit)} &middot; {Number(row.unit_cost) / Number(unitFactor(row.pricing_unit || item.purchase_pricing_unit, item.unit)) > Number(item.latest_purchase_price) / Number(unitFactor(item.purchase_pricing_unit, item.unit)) ? "Higher" : Number(row.unit_cost) / Number(unitFactor(row.pricing_unit || item.purchase_pricing_unit, item.unit)) < Number(item.latest_purchase_price) / Number(unitFactor(item.purchase_pricing_unit, item.unit)) ? "Lower" : "Unchanged"}</p>}
                            </div>
                            <div><label className="label" htmlFor={`purchase-sale-${index}`}>Sale Price / {item?.sale_pricing_unit}</label><input id={`purchase-sale-${index}`} aria-label={`Sale price ${index + 1}`} type="number" min="0" step="0.01" value={row.sale_price ?? salePriceInput(item?.sale_price)} onBlur={() => {
                              if (row.sale_price != null && row.sale_price !== "") dispatch(updatePurchaseLine({ index, field: "sale_price", value: salePriceInput(row.sale_price) }));
                            }} onChange={e => {
                              if (!/^\d*(\.\d{0,2})?$/.test(e.target.value)) return;
                              dispatch(updatePurchaseLine({ index, field: "sale_price", value: e.target.value }));
                              if (row.expected_sale_price == null) dispatch(updatePurchaseLine({ index, field: "expected_sale_price", value: item.sale_price }));
                            }} />

                            {item && <p className="purchase-previous-rate">Previous sale: {formatRate(row.expected_sale_price ?? item.sale_price, item.sale_pricing_unit)}</p>}
                            {item && Number(row.sale_price ?? item.sale_price) / Number(unitFactor(item.sale_pricing_unit, item.unit)) <= Number(row.unit_cost) / Number(unitFactor(row.pricing_unit || item.purchase_pricing_unit, item.unit)) && <p className="text-xs text-amber-700">Selling price is at or below the new purchase rate.</p>}</div>
                            <div>
                              <span className="label">Total Amount</span>
                              <div className="flex h-[34px] items-center text-sm font-bold tabular-nums">{formatCurrency(lineTotal)}</div>
                            </div>
                            <button type="button" aria-label={`Remove item ${index + 1}`} title="Remove item" disabled={purchaseLines.length === 1} className="purchase-entry-remove mb-0.5 flex h-8 w-8 items-center justify-center justify-self-end rounded-lg text-red-500 hover:bg-red-50 disabled:cursor-not-allowed disabled:opacity-30" onClick={() => dispatch(removePurchaseLine(index))}><Trash2 size={16} /></button>
                            {projected && <div className="col-span-full text-xs text-slate-500" aria-live="polite">
                              <p>Average Cost After Purchase: {projected.average_cost == null ? "Unavailable" : formatRate(projected.average_cost, projected.unit)}</p>
                              <p className={projected.profit_status === "profit" ? "text-emerald-700" : projected.profit_status === "loss" ? "text-rose-700" : projected.profit_status === "unavailable" ? "text-slate-500" : "text-amber-700"}>
                                {projected.profit_status === "unavailable" ? "Estimated Gross Profit: Unavailable" : projected.profit_status === "loss" ? `Selling price is below your average stock cost. Estimated loss: ${formatRate(String(projected.gross_profit).replace("-", ""), projected.unit)}.` : projected.profit_status === "break_even" ? "No gross profit at this selling price." : `Estimated Gross Profit: ${formatRate(projected.gross_profit, projected.unit)}`}
                              </p>
                            </div>}
                            {!projected && costPreview.error && item && <p className="col-span-full text-xs text-slate-500">Average Cost After Purchase: Unavailable ({costPreview.error})</p>}

                          </div>
                        );
                      })}
                    </div>
                  </div>
                  <div className="flex shrink-0 justify-between border-t border-slate-200 bg-slate-50 px-4 py-2.5 text-sm">
                    <span className="text-slate-500">{purchaseLines.length} item lines</span>
                    <span className="font-bold tabular-nums">Subtotal {formatCurrency(draftSubtotal)}</span>
                  </div>
                </section>
                <details className="shrink-0 rounded-xl border border-slate-200 bg-white px-4 py-2.5">
                  <summary className="cursor-pointer text-xs font-semibold text-slate-500">Notes (optional){draft.notes ? " - added" : ""}</summary>
                  <textarea aria-label="Purchase notes" value={draft.notes || ""} onChange={(e) => dispatch(setPurchaseField({ field: "notes", value: e.target.value }))} rows={2} className="mt-2" placeholder="Add a note for this purchase" />
                </details>
              </div>

              <aside aria-label="Bill and payment" className="flex min-h-0 flex-col border-t border-slate-200 bg-white lg:border-l lg:border-t-0">
                <div className="min-h-0 flex-1 space-y-3 overflow-y-auto p-4">
                  <div>
                    <p className="text-xs font-bold uppercase tracking-wider text-slate-500">Bill summary</p>
                    <div className="mt-3 grid grid-cols-2 gap-2">
                      <div>
                        <label className="label" htmlFor="purchase-discount">Discount</label>
                        <input id="purchase-discount" type="number" min="0" max={draftSubtotal} step="0.01" value={draft.discount_amount || "0"} onChange={(e) => dispatch(setPurchaseField({ field: "discount_amount", value: e.target.value }))} />
                      </div>
                      <div>
                        <label className="label" htmlFor="purchase-tax">Tax</label>
                        <input id="purchase-tax" type="number" min="0" step="0.01" value={draft.tax_amount || "0"} onChange={(e) => dispatch(setPurchaseField({ field: "tax_amount", value: e.target.value }))} />
                      </div>
                    </div>
                    <div className="mt-3 rounded-xl bg-slate-950 px-4 py-3 text-white">
                      <div className="flex items-center justify-between">
                        <span className="text-sm font-medium">Bill total</span>
                        <span aria-live="polite" className="text-xl font-bold tabular-nums text-[#ffcf83]">{formatCurrency(draftTotal)}</span>
                      </div>
                      <div className="mt-2 flex items-center justify-between border-t border-white/15 pt-2 text-xs">
                        <span className="text-slate-300">Balance due</span>
                        <span aria-live="polite" className="font-bold tabular-nums">{formatCurrency(draftBalanceDue)}</span>
                      </div>
                    </div>
                  </div>
                  <div>
                    <div className="mb-1 flex items-center justify-between">
                      <label className="label !mb-0" htmlFor="purchase-paid-amount">Pay now</label>
                      <button type="button" className="text-xs font-semibold underline" onClick={() => { dispatch(setPurchaseField({ field: "paid_amount", value: draftTotal.toFixed(2) })); setPaymentError(""); }}>Pay full</button>
                    </div>
                    <input id="purchase-paid-amount" type="number" min="0" max={draftTotal} step="0.01" value={draft.paid_amount} onChange={(e) => { dispatch(setPurchaseField({ field: "paid_amount", value: e.target.value })); setPaymentError(""); }} />
                  </div>
                  <div>
                  <label className="label" htmlFor="purchase-payment-account">Payment Account {draftPaidAmount > 0 ? "(required)" : "(optional)"}</label>
                  <select id="purchase-payment-account" required={draftPaidAmount > 0} value={selectedPaymentAccount?.account_type || pendingPaymentType} onChange={(event) => {
                    const choice = paymentChoices.find((choice) => choice.type === event.target.value);
                    setPendingPaymentType(choice.type);
                    dispatch(setPurchaseField({ field: "payment_account_id", value: choice.account ? String(choice.account.id) : "" }));
                    dispatch(setPurchaseField({ field: "payment_method", value: choice.type === "bank" ? "bank_transfer" : "cash" }));
                    setPaymentError("");
                  }}>
                    <option value="" disabled hidden>Select payment account</option>
                    {paymentChoices.map((choice) => <option key={choice.type} value={choice.type}>{choice.label}</option>)}
                  </select>
                  <p className="mt-1 text-xs text-slate-500">Pay 0 to save as an unpaid purchase.</p>
                  {paymentError ? <p role="alert" className="mt-2 text-sm text-red-600">{paymentError}</p> : null}

                </div>
                  {(draftBalanceDue > 0 || Boolean(draft.due_date)) && (
                    <div>
                      <label className="label" htmlFor="purchase-due-date">Due Date (optional)</label>
                      <input
                        id="purchase-due-date"
                        type="date"
                        min={draft.purchase_date ? String(draft.purchase_date).slice(0, 10) : new Date().toLocaleDateString("en-CA")}
                        value={draft.due_date || ""}
                        onChange={(e) => dispatch(setPurchaseField({ field: "due_date", value: e.target.value }))}
                      />
                    </div>
                  )}
                  {editingId && <div>
                    <label className="label" htmlFor="purchase-correction-reason">Correction reason</label>
                    <input id="purchase-correction-reason" required value={draft.reason || ""} onChange={event=>dispatch(setPurchaseField({field:"reason",value:event.target.value}))}/>
                    {draftPaidAmount < Number(draft.original_paid) && <label className="mt-3 flex items-start gap-2 text-xs">
                      <input type="checkbox" required checked={Boolean(draft.payment_correction_confirmed)} onChange={event=>dispatch(setPurchaseField({field:"payment_correction_confirmed",value:event.target.checked}))}/>
                      The recorded payment was incorrect or the supplier refund has already been received and settled.
                    </label>}
                  </div>}
                  {error ? <p role="alert" className="rounded-xl border border-red-200 bg-red-50 p-3 text-xs font-medium text-red-700">{error}</p> : null}
                </div>
                <div className="shrink-0 space-y-2 border-t border-slate-200 bg-white p-4">
                  <button className="flex w-full items-center justify-center gap-2 rounded-xl bg-slate-950 px-4 py-3 text-sm font-semibold text-white hover:bg-slate-800 disabled:cursor-not-allowed disabled:opacity-60" type="submit" disabled={submitting}>
                    <Save size={16} className="text-[#ffcf83]" />
                    {submitting ? "Saving..." : editingId ? "Update Purchase" : "Save Purchase"}
                  </button>
                  <button type="button" className="w-full text-xs font-semibold text-slate-500 hover:text-slate-950" onClick={editingId ? handleCancelEdit : handleClosePurchaseModal}>Cancel</button>
                </div>
              </aside>
            </form>
          </div>
        </ModalFrame>
      ) : null}

      {selectedPurchase ? (
        <ModalFrame label="Purchase details" onClose={() => setSelectedPurchase(null)}>
          <div className="max-h-[92vh] w-full max-w-4xl overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-2xl">
            <div className="h-1.5 w-full" style={{ backgroundColor: accentColor }} />
            <div className="flex flex-col gap-3 border-b border-slate-200 px-6 py-5 sm:flex-row sm:items-start sm:justify-between">
              <div>
                <p className="text-xs font-semibold uppercase tracking-[0.16em] text-slate-500">Purchase Details</p>
                <h3 className="mt-1 text-xl font-bold text-slate-950">
                  Invoice {selectedPurchase.invoice_number || `#${selectedPurchase.id}`}
                </h3>
                <p className="mt-1 text-sm text-slate-500">
                  {selectedPurchase.supplier?.supplier_name || selectedPurchase.supplier_name || "Supplier"}
                  {" · "}{selectedPurchase.purchase_status === "cancelled" ? "Cancelled" : "Completed"}
                </p>
              </div>
              <button type="button" className="secondary-btn" onClick={()=>printPurchaseInvoice(selectedPurchase)}>Print Invoice</button>
              <button
                type="button"
                className="rounded-xl border border-slate-200 bg-white p-2 text-slate-500 transition hover:bg-slate-50 hover:text-slate-900"
                onClick={() => setSelectedPurchase(null)}
                aria-label="Close purchase details"
              >
                <X size={20} />
              </button>
            </div>

            <div className="max-h-[calc(92vh-96px)] overflow-y-auto p-6">
              <nav className="mb-3 flex gap-2">{["Details","History"].map(tab=><button key={tab} type="button" className={purchaseTab===tab?"primary-btn":"secondary-btn"} onClick={()=>setPurchaseTab(tab)}>{tab}</button>)}</nav>
              {purchaseTab === "History" ? <PurchaseHistory purchaseId={selectedPurchase.id}/> : <>
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                <DetailBlock label="Purchase ID" value={selectedPurchase.id || "-"} />
                <DetailBlock label="Purchase Date" value={formatDate(selectedPurchase.purchase_date)} />
                <DetailBlock
                  label="Due Date"
                  value={
                    selectedPurchase.due_date
                      ? `${formatDate(selectedPurchase.due_date)}${selectedPurchase.is_overdue ? ` (Overdue ${selectedPurchase.overdue_days}d)` : ""}`
                      : "Not set"
                  }
                />
                <DetailBlock label="Payment Status" value={paymentStatusLabel(selectedPurchase.payment_status)} />
                <DetailBlock label="Paid Amount" value={formatCurrency(selectedPurchase.paid_amount)} />
                <DetailBlock label="Balance Due" value={formatCurrency(selectedPurchase.balance_due)} />
                <DetailBlock label="Subtotal" value={formatCurrency(selectedPurchase.subtotal)} />
                <DetailBlock label="Discount" value={formatCurrency(selectedPurchase.discount_amount)} />
                <DetailBlock label="Tax" value={formatCurrency(selectedPurchase.tax_amount)} />
                <DetailBlock label="Total" value={formatCurrency(selectedPurchase.total_amount)} />
                <DetailBlock label="Payment Method" value={selectedPurchase.payment_method || "-"} />
                <DetailBlock label="Payment Account" value={selectedPurchase.payment_account_name || selectedPurchase.payment_account?.account_name || "-"} />
                <DetailBlock label="Notes" value={selectedPurchase.notes || "No notes added"} wide />
              </div>

              <div className="mt-6 overflow-hidden rounded-2xl border border-slate-200">
                <div className="border-b border-slate-200 bg-slate-50 px-4 py-3">
                  <h4 className="font-semibold text-slate-950">Purchase Items</h4>
                  <p className="mt-1 text-sm text-slate-500">Complete item lines included in this purchase bill.</p>
                </div>
                <div className="">
                  <ResponsiveTable><table className="min-w-full text-left text-sm">
                    <thead className="border-b border-slate-200 bg-white text-xs uppercase tracking-[0.12em] text-slate-500">
                      <tr>
                        <th className="px-4 py-3 font-semibold">Item</th>
                        <th className="px-4 py-3 text-right font-semibold">Quantity</th>
                        <th className="px-4 py-3 text-right font-semibold">Unit Cost</th>
                        <th className="px-4 py-3 text-right font-semibold">Line Total</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100 bg-white">
                      {(selectedPurchase.purchase_items || []).map((line, index) => (
                        <tr key={line.id || index} className="hover:bg-[#ffcf83]/[0.08]">
                          <td className="px-4 py-3 font-semibold text-slate-900">{line.item_name || line.item?.item_name || "-"}</td>
                          <td className="px-4 py-3 text-right tabular-nums text-slate-700">{stockDisplay(line.quantity, line.selected_unit)}</td>
                          <td className="px-4 py-3 text-right tabular-nums text-slate-700">{formatRate(line.unit_cost, line.pricing_unit)}</td>
                          <td className="px-4 py-3 text-right font-semibold tabular-nums text-slate-950">{formatCurrency(line.line_total)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table></ResponsiveTable>
                </div>
              </div>
              {selectedPurchase.cancellation_reason && <p className="mt-3 text-xs text-rose-700">Cancelled: {selectedPurchase.cancellation_reason}</p>}
              </>}
            </div>
          </div>
        </ModalFrame>
      ) : null}
      {creatingForLine !== null && <ModalFrame label="Create purchase variant" onClose={() => setCreatingForLine(null)}>
        <div role="dialog" aria-modal="true" aria-labelledby="purchase-new-variant" className="max-h-[92vh] w-full max-w-3xl overflow-y-auto rounded-2xl border border-slate-200 border-t-4 border-t-[#ffcf83] bg-white p-6 shadow-2xl">
          <h3 id="purchase-new-variant" className="mb-4 text-xl font-bold">Add new product variant</h3>
          <VariantForm allowOpeningStock={false} onSaved={variantCreated} onUseExisting={variantCreated} onCancel={() => setCreatingForLine(null)} />
        </div>
      </ModalFrame>}
    </div>
  );
}

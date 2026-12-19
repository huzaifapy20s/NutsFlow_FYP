import CompactPageHeader from "../../components/common/CompactPageHeader";
import CompactStatsCard from "../../components/common/CompactStatsCard";
import ResponsiveTable from "../../components/common/ResponsiveTable";
import UomLineEditor from "../../components/UomLineEditor";
import { calculateLine, sumMoney, stockDisplay, invoiceTotals } from "../../utils/uom";
import { useCallback, useEffect, useMemo, useState } from "react";
import { useParams, useNavigate, Link } from "react-router-dom";
import { useDispatch, useSelector } from "react-redux";
import { ArrowLeft, Info, Plus, Save, Trash2 } from "lucide-react";
import axiosClient from "../../api/axiosClient";
import { fetchCustomers } from "../../features/customers/customersSlice";
import { fetchFinancialAccounts } from "../../features/accounts/accountsSlice";
import { fetchItems } from "../../features/items/itemsSlice";
import { formatCurrency, formatInputDecimal } from "../../utils/formatters";



const emptyForm = {
  customer_id: "",
  receipt_account_id: "",
  discount_amount: "",
  tax_amount: "",
  paid_amount: "",
  payment_method: "cash",
  notes: "",
};

export default function BillEditPage() {
  const { billId } = useParams();
  const navigate = useNavigate();
  const dispatch = useDispatch();
  const { list: customers } = useSelector((s) => s.customers);
  const { financialAccounts } = useSelector((s) => s.accounts);
  const { list: items } = useSelector((s) => s.items);
  const customerList = Array.isArray(customers) ? customers : [];
  const accountList = Array.isArray(financialAccounts) ? financialAccounts : [];
  const itemList = Array.isArray(items) ? items : [];

  const [bill, setBill] = useState(null);
  const [lineRows, setLineRows] = useState([]);
  const [form, setForm] = useState(emptyForm);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState(null);

  const loadBill = useCallback(async () => {
    setError(null);
    setLoading(true);
    try {
      const { data } = await axiosClient.get(`/api/sales/${billId}`);
      const b = data.data;
      setBill(b);
      setLineRows(
        (b.sale_items || []).map((r, i) => ({
          ...r,
          actual_measured_quantity: formatInputDecimal(r.actual_measured_quantity),
          key: `line-${r.id}-${i}`,
          item_id: String(r.item_id),
          quantity: formatInputDecimal(r.entered_quantity || r.quantity),
          unit_price: formatInputDecimal(r.unit_price),
        })),
      );
      setForm({
        customer_id: b.customer_id != null ? String(b.customer_id) : "",
        receipt_account_id:
          b.receipt_account_id != null ? String(b.receipt_account_id) : "",
        discount_amount:
          b.discount_amount != null ? String(b.discount_amount) : "0",
        tax_amount: b.tax_amount != null ? String(b.tax_amount) : "0",
        paid_amount: b.paid_amount != null ? String(b.paid_amount) : "0",
        payment_method: b.payment_method || "cash",
        notes: b.notes != null && b.notes !== undefined ? String(b.notes) : "",
      });
    } catch (e) {
      setError(
        e.response?.data?.message || e.message || "Failed to load bill.",
      );
    } finally {
      setLoading(false);
    }
  }, [billId]);

  useEffect(() => {
    dispatch(fetchCustomers());
    dispatch(fetchFinancialAccounts());
    const itemsPromise = dispatch(fetchItems());
    return () => {
      itemsPromise.abort();
    };
  }, [dispatch]);

  useEffect(() => {
    void Promise.resolve().then(loadBill);
  }, [loadBill]);

  const calculateRow = (row) => {
    const item = itemList.find(item => String(item.id) === String(row.item_id));
    return item ? calculateLine(item, row) : { line_total: "0.00", error: "Select an item." };
  };
  const subtotal = Number(sumMoney(lineRows.map(row => calculateRow(row).line_total)));

  const { discount, tax, total, paidNum, balanceDue } = useMemo(() => {
    const d = Math.max(0, Number(form.discount_amount) || 0);
    const t = Math.max(0, Number(form.tax_amount) || 0);
    let calculated;
    try { calculated = invoiceTotals(String(subtotal), { discount: String(d), tax: String(t), paid: form.paid_amount }); }
    catch { calculated = { total: "0", paid: "0", balance: "0" }; }
    const tot = Number(calculated.total), pCapped = Number(calculated.paid), bal = Number(calculated.balance);
    return {
      discount: d,
      tax: t,
      total: tot >= 0 ? tot : 0,
      paidNum: pCapped,
      balanceDue: bal,
    };
  }, [subtotal, form.discount_amount, form.tax_amount, form.paid_amount]);

  const needsCustomer = balanceDue > 0.001;
  const needsReceipt = paidNum > 0.001;
  const linesValid =
    lineRows.length > 0 &&
    lineRows.every((r) => {
      const iid = Number(r.item_id);
      return (
        String(r.item_id).trim() !== "" &&
        Number.isFinite(iid) &&
        iid > 0 &&
        !calculateRow(r).error
      );
    });
  const canSubmit =
    linesValid &&
    (!needsCustomer || String(form.customer_id).trim() !== "") &&
    (!needsReceipt || String(form.receipt_account_id).trim() !== "") &&
    total >= 0;

  const setField = (field, value) => {
    setForm((f) => ({ ...f, [field]: value }));
    if (error) setError(null);
  };

  const setLine = (key, updates) => {
    setLineRows((rows) =>
      rows.map((r) => (r.key === key ? { ...r, ...updates } : r)),
    );
    if (error) setError(null);
  };

  const addLineRow = () => {
    setLineRows((rows) => [
      ...rows,
      { key: `new-${Date.now()}`, item_id: "", quantity: "1", unit_price: "0" },
    ]);
  };

  const removeLineRow = (key) => {
    setLineRows((rows) =>
      rows.length <= 1 ? rows : rows.filter((r) => r.key !== key),
    );
  };

  const onItemChange = (key, itemId) => {
    const it = itemList.find((i) => String(i.id) === String(itemId));
    setLine(key, {
      selected_unit: it?.default_selling_unit, pricing_unit: it?.sale_pricing_unit,
      selling_mode: "weight", requested_amount: "", actual_measured_quantity: "", quantity: "1",
      item_id: String(itemId),
      unit_price: it ? formatInputDecimal(it.sale_price) : "0",
    });
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!canSubmit) {
      if (!linesValid)
        setError("Add at least one line with an item, quantity, and price.");
      else if (needsCustomer)
        setError("Select a customer when there is a balance due.");
      else if (needsReceipt)
        setError("Select a receipt account when payment is greater than zero.");
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      const sale_items = lineRows.map((r) => ({
        item_id: parseInt(r.item_id, 10),
        quantity: String(r.quantity),
        unit_price: formatInputDecimal(r.unit_price), selected_unit: r.selected_unit, pricing_unit: r.pricing_unit,
        selling_mode: r.selling_mode || "weight", requested_amount: r.requested_amount,
        actual_measured_quantity: calculateRow(r).actual_measured_quantity,
      }));
      const payload = {
        sale_items,
        discount_amount: String(Number(form.discount_amount) || 0),
        tax_amount: String(Number(form.tax_amount) || 0),
        paid_amount: String(paidNum),
        payment_method: form.payment_method,
        notes: form.notes,
        customer_id: form.customer_id ? form.customer_id : null,
        receipt_account_id: form.receipt_account_id
          ? form.receipt_account_id
          : null,
      };
      await axiosClient.put(`/api/sales/${billId}`, payload);
      await dispatch(fetchItems()).unwrap();
      navigate(`/bills/${billId}`);
    } catch (e) {
      setError(e.response?.data?.message || e.message || "Update failed.");
    } finally {
      setSubmitting(false);
    }
  };

  if (loading) {
    return (
      <div className="p-6">
        <div className="rounded-2xl border border-slate-200 bg-white p-12 text-center shadow-sm">
          <div className="mx-auto h-8 w-8 animate-spin rounded-full border-b-2 border-slate-900" />
          <p className="mt-4 text-sm font-semibold text-slate-700">
            Loading bill…
          </p>
        </div>
      </div>
    );
  }

  if (!bill && error && !submitting) {
    return (
      <div className="p-6">
        <div className="max-w-2xl rounded-2xl border border-rose-200 bg-rose-50 p-5 text-rose-700">
          <p className="text-sm font-semibold">{error}</p>
          <Link
            to="/bills"
            className="mt-3 inline-flex text-sm font-semibold text-slate-800 underline"
          >
            Back to bills
          </Link>
        </div>
      </div>
    );
  }

  if (!bill) {
    return null;
  }

  return (
    <div className="space-y-6">
      <CompactPageHeader title="Edit bill" subtitle={`${bill.invoice_number} / ${new Date(bill.sale_date).toLocaleString()}`}><Link className="secondary-btn" to={`/bills/${billId}`}><ArrowLeft size={14} />Back to bill</Link></CompactPageHeader>

      <section className="stats-grid"><CompactStatsCard title="Subtotal" value={formatCurrency(subtotal)} /><CompactStatsCard title="Discount" value={formatCurrency(discount)} /><CompactStatsCard title="Tax" value={formatCurrency(tax)} /><CompactStatsCard title="Total" value={formatCurrency(total)} /><CompactStatsCard title="Paid" value={formatCurrency(paidNum)} /><CompactStatsCard title="Balance due" value={formatCurrency(balanceDue)} accent /></section>

      <p className="report-note">Saving updates this invoice's stock, customer balance and payment records.</p>

      <div className="grid gap-3">
        <form onSubmit={handleSubmit} className="space-y-6">
          <section className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">
            <div className="flex flex-col gap-3 border-b border-slate-200 px-5 py-4 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <h2 className="text-base font-bold text-slate-950">
                  Line items
                </h2>
                <p className="mt-1 text-xs text-slate-500">
                  At least one line is required. Select item, quantity and unit
                  price.
                </p>
              </div>
              <button
                type="button"
                onClick={addLineRow}
                className="secondary-btn inline-flex items-center gap-2 text-sm"
              >
                <Plus size={16} />
                Add line
              </button>
            </div>

            <div className="">
              <ResponsiveTable listing={false}><table className="invoice-editor-table">
                <thead className="border-b border-slate-200 bg-slate-50 text-xs uppercase tracking-[0.12em] text-slate-500">
                  <tr>
                    <th className="px-4 py-3 font-semibold">Item</th>
                    <th className="px-4 py-3 font-semibold">Stock</th>
                    <th className="px-4 py-3 font-semibold">Qty</th>
                    <th className="px-4 py-3 font-semibold">Unit price</th>
                    <th className="px-4 py-3 text-right font-semibold">
                      Line total
                    </th>
                    <th className="px-3 py-3" />
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {lineRows.map((row) => {
                    const it = itemList.find(
                      (i) => String(i.id) === String(row.item_id),
                    );
                    const line = calculateRow(row).line_total;
                    return (
                      <tr
                        key={row.key}
                        className="transition hover:bg-slate-50/80"
                      >
                        <td className="px-4 py-3">
                          <select
                            aria-label="Invoice item"
                            value={row.item_id}
                            onChange={(e) =>
                              onItemChange(row.key, e.target.value)
                            }
                            className="w-full rounded-xl border border-slate-200 bg-white p-2 text-sm focus:border-[#ffcf83] focus:outline-none focus:ring-2 focus:ring-[#ffcf83]/40"
                          >
                            <option value="">
                              {itemList.length
                                ? "Select item"
                                : "Loading items…"}
                            </option>
                            {itemList.map((p) => (
                              <option key={p.id} value={p.id}>
                                {p.item_name} ({p.sku})
                              </option>
                            ))}
                          </select>
                        </td>
                        <td className="px-4 py-3 font-medium text-slate-600">
                          {it != null ? stockDisplay(it.stock_quantity, it.unit) : "—"}
                        </td>
                        <td className="px-4 py-3" colSpan={2}>
                          {it && <UomLineEditor item={it} value={row} showStock={false} onChange={patch => setLine(row.key, patch)} />}
                        </td>
                        <td className="px-4 py-3 text-right font-bold text-slate-950">
                          {formatCurrency(line)}
                        </td>
                        <td className="px-3 py-3 text-center">
                          <button
                            type="button"
                            onClick={() => removeLineRow(row.key)}
                            className="inline-flex h-9 w-9 items-center justify-center rounded-xl border border-rose-200 bg-white text-rose-600 transition hover:bg-rose-50 disabled:cursor-not-allowed disabled:opacity-40"
                            title="Remove line" aria-label="Remove invoice line"
                            disabled={lineRows.length <= 1}
                          >
                            <Trash2 size={16} />
                          </button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table></ResponsiveTable>
            </div>
          </section>

          <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
            <h2 className="text-base font-bold text-slate-950">
              People & payment
            </h2>
            <p className="mt-1 text-xs text-slate-500">
              Customer and receipt account requirements stay unchanged.
            </p>

            <div className="mt-5 grid gap-4 md:grid-cols-2">
              <div>
                <label className="label">
                  Customer{" "}
                  {needsCustomer ? (
                    <span className="text-red-600">*</span>
                  ) : null}
                </label>
                <select
                  value={form.customer_id}
                  onChange={(e) => setField("customer_id", e.target.value)}
                  className="w-full rounded-xl border border-slate-200 bg-white p-2.5 focus:border-[#ffcf83] focus:outline-none focus:ring-2 focus:ring-[#ffcf83]/40"
                >
                  <option value="">Walk-in (no account)</option>
                  {customerList.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.full_name}
                    </option>
                  ))}
                </select>
                {needsCustomer ? (
                  <p className="mt-1 text-xs text-amber-800">
                    Required while balance due is greater than zero.
                  </p>
                ) : null}
              </div>

              <div>
                <label className="label">
                  Receipt account{" "}
                  {needsReceipt ? (
                    <span className="text-red-600">*</span>
                  ) : null}
                </label>
                <select
                  value={form.receipt_account_id}
                  onChange={(e) =>
                    setField("receipt_account_id", e.target.value)
                  }
                  className="w-full rounded-xl border border-slate-200 bg-white p-2.5 focus:border-[#ffcf83] focus:outline-none focus:ring-2 focus:ring-[#ffcf83]/40"
                >
                  <option value="">
                    {accountList.length
                      ? "Select where payment was received"
                      : "No accounts"}
                  </option>
                  {accountList.map((a) => (
                    <option key={a.id} value={a.id}>
                      {a.account_name}
                    </option>
                  ))}
                </select>
                {needsReceipt ? (
                  <p className="mt-1 text-xs text-amber-800">
                    Required when paid amount is greater than zero.
                  </p>
                ) : null}
              </div>

              <div>
                <label className="label">Payment method</label>
                <select
                  value={form.payment_method}
                  onChange={(e) => setField("payment_method", e.target.value)}
                  className="w-full rounded-xl border border-slate-200 bg-white p-2.5 focus:border-[#ffcf83] focus:outline-none focus:ring-2 focus:ring-[#ffcf83]/40"
                >
                  <option value="cash">Cash</option>
                  <option value="bank_transfer">Bank transfer</option>
                  <option value="card">Card</option>
                  <option value="cheque">Cheque</option>
                  <option value="other">Other</option>
                </select>
              </div>

              <div>
                <label className="label">Paid amount</label>
                <input
                  type="number"
                  min="0"
                  step="0.01"
                  value={form.paid_amount}
                  onChange={(e) => setField("paid_amount", e.target.value)}
                  className="w-full rounded-xl border border-slate-200 p-2.5 focus:border-[#ffcf83] focus:outline-none focus:ring-2 focus:ring-[#ffcf83]/40"
                />
                <p className="mt-1 text-xs text-slate-500">
                  Cannot exceed the new total ({formatCurrency(total)}).
                </p>
              </div>

              <div className="md:col-span-2">
                <label className="label">Notes</label>
                <textarea
                  value={form.notes}
                  onChange={(e) => setField("notes", e.target.value)}
                  rows={3}
                  className="w-full rounded-xl border border-slate-200 p-2.5 text-sm focus:border-[#ffcf83] focus:outline-none focus:ring-2 focus:ring-[#ffcf83]/40"
                  placeholder="Optional note on this sale…"
                />
              </div>
            </div>
          </section>

          <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
            <h2 className="text-base font-bold text-slate-950">Amounts</h2>
            <div className="mt-5 grid gap-4 sm:grid-cols-2">
              <div>
                <label className="label">Discount amount</label>
                <input
                  type="number"
                  min="0"
                  step="0.01"
                  value={form.discount_amount}
                  onChange={(e) => setField("discount_amount", e.target.value)}
                  className="w-full rounded-xl border border-slate-200 p-2.5 focus:border-[#ffcf83] focus:outline-none focus:ring-2 focus:ring-[#ffcf83]/40"
                />
              </div>
              <div>
                <label className="label">Tax amount</label>
                <input
                  type="number"
                  min="0"
                  step="0.01"
                  value={form.tax_amount}
                  onChange={(e) => setField("tax_amount", e.target.value)}
                  className="w-full rounded-xl border border-slate-200 p-2.5 focus:border-[#ffcf83] focus:outline-none focus:ring-2 focus:ring-[#ffcf83]/40"
                />
              </div>
            </div>
          </section>

          {error ? (
            <div className="rounded-2xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">
              {error}
            </div>
          ) : null}

          <div className="flex flex-wrap gap-3">
            <button
              type="button"
              className="secondary-btn"
              onClick={() => navigate(`/bills/${billId}`)}
              disabled={submitting}
            >
              Cancel
            </button>
            <button
              type="submit"
              className="primary-btn inline-flex items-center gap-2"
              disabled={submitting || !canSubmit}
            >
              {submitting ? (
                "Saving…"
              ) : (
                <>
                  <Save size={16} />
                  Save changes
                </>
              )}
            </button>
          </div>
        </form>


      </div>
    </div>
  );
}

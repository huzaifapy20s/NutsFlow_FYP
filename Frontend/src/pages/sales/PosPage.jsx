import axiosClient from "../../api/axiosClient";
import { variantSearchText } from "../../utils/catalog";
import { useEffect, useMemo, useRef, useState } from "react";
import { useDispatch, useSelector } from "react-redux";
import { Link, useNavigate, useParams } from "react-router-dom";
import { ArrowUpRight, Check, CheckCircle2, ChevronRight, Keyboard, LoaderCircle, Pencil, Plus, Printer, ReceiptText, Search, ShoppingBag, Trash2, UserRound, X } from "lucide-react";
import { fetchItems } from "../../features/items/itemsSlice";
import { fetchCustomers } from "../../features/customers/customersSlice";
import { loadBillForEdit, addToCart, clearCart, removeFromCart, setPosField, submitSale, subtotalFromCart, updateCartItem } from "../../features/pos/posSlice";
import PosLineEntry from "../../components/PosLineEntry";
import { calculateLine, exceedsQuantity, invoiceTotals, stockDisplay, sumMoney } from "../../utils/uom";
import { formatCurrency, formatRate, formatInputDecimal } from "../../utils/formatters";
import "./pos.css";

const EMPTY = [];
const confirmationStyle = { display:"flex", alignItems:"flex-start", gap:8, fontSize:11, fontWeight:400, letterSpacing:0, lineHeight:1.4 };

export default function PosPage() {
  const dispatch = useDispatch();
  const navigate = useNavigate();
  const { billId } = useParams();
  const editingBill = Boolean(billId);
  const [billError,setBillError] = useState("");
  const pos = useSelector(state => state.pos);
  const itemsState = useSelector(state => state.items);
  const customers = useSelector(state => state.customers.list);
  const items = useMemo(() => (Array.isArray(itemsState.list) ? itemsState.list : EMPTY).map(item => ({...item,
    stock_quantity:sumMoney([item.stock_quantity, pos.originalQuantities?.[item.id] || "0"])})), [itemsState.list, pos.originalQuantities]);
  const customerOptions = Array.isArray(customers) ? customers : EMPTY;
  const [query, setQuery] = useState("");
  const [searchOpen, setSearchOpen] = useState(false);
  const [activeResult, setActiveResult] = useState(0);
  const [draft, setDraft] = useState(null);
  const [editingId, setEditingId] = useState(null);
  const [localError, setLocalError] = useState("");
  const [savedBill, setSavedBill] = useState(null);
  const [confirmClear, setConfirmClear] = useState(false);
  const searchRef = useRef(null);
  const entryRef = useRef(null);
  const saveRef = useRef(null);

  useEffect(() => { dispatch(fetchItems()); dispatch(fetchCustomers()); }, [dispatch]);


  useEffect(() => {
    const refresh = () => dispatch(fetchItems());
    window.addEventListener("focus", refresh);
    window.addEventListener("nutsflow:records-changed", refresh);
    const timer = setInterval(refresh, 30000);
    return () => { clearInterval(timer); window.removeEventListener("focus", refresh); window.removeEventListener("nutsflow:records-changed", refresh); };
  }, [dispatch]);
  useEffect(() => {
    if (!billId) return;
    let live = true;
    const controller = new AbortController();
    Promise.all([axiosClient.get(`/api/sales/${billId}`,{signal:controller.signal}), dispatch(fetchItems()).unwrap()]).then(([response,products])=>{
      if(live) {if(response.data.data.sale_status!=="completed") throw new Error("Cancelled bills cannot be edited.");dispatch(loadBillForEdit({bill:response.data.data,items:products.data}));setBillError("");}
    }).catch(e=>{if(live)setBillError(e.response?.data?.message || e.message || "Unable to load bill.");});
    return ()=>{live=false;controller.abort();};
  },[billId,dispatch]);
  useEffect(() => {
    if (!billId && pos.editingSaleId) dispatch(clearCart());
  },[billId,pos.editingSaleId,dispatch]);
  const billReady = editingBill ? pos.editingSaleId === Number(billId) : !pos.editingSaleId;
  const changedPrice = [...pos.cartItems, ...(draft ? [draft] : [])].some(row => {
    const item = items.find(i => i.id === (row.item_id || row.id));
    return item && row.sale_price != null && (row.sale_pricing_unit !== item.sale_pricing_unit || Number(row.sale_price) !== Number(item.sale_price));
  });
  const results = useMemo(() => {
    const term = query.trim().toLowerCase();
    if (!term) return EMPTY;
    return items.filter(item => item.is_sellable !== false && variantSearchText(item).includes(term))
      .sort((a, b) => Number([b.sku, ...(b.sku_aliases || [])].some(sku => sku?.toLowerCase() === term)) - Number([a.sku, ...(a.sku_aliases || [])].some(sku => sku?.toLowerCase() === term))).slice(0, 8);
  }, [query, items]);
  const subtotal = subtotalFromCart(pos.cartItems);
  const percent = Math.min(100, Math.max(0, Number(String(pos.discount_percent).replace(/,/g, ".")) || 0));
  const rawPaid = String(pos.paid_amount || "0").replace(/,/g, ".");
  const paidValid = /^\d+(\.\d*)?$/.test(rawPaid);
  const totals = invoiceTotals(String(subtotal), { ...(pos.discount_amount_override != null ? {discount:pos.discount_amount_override} : {percent:String(percent)}), tax:pos.tax_amount || "0", paid: paidValid ? rawPaid : "0" });
  const total = Number(totals.total);
  const customerNeeded = Number(totals.balance) > 0 && !pos.customer_id;
  const reserved = draft ? sumMoney(pos.cartItems.filter(row => row.item_id === draft.id && row.cart_id !== editingId).map(row => calculateLine(row, row).base_quantity)) : "0";
  const cartError = useMemo(() => {
    const quantities = {};
    for (const row of pos.cartItems) {
      const calculated = calculateLine(row, row);
      if (calculated.error) return `${row.item_name}: ${calculated.error}`;
      quantities[row.item_id] = sumMoney([quantities[row.item_id] || "0", calculated.base_quantity]);
      const available = items.find(item => item.id === row.item_id)?.stock_quantity ?? row.available_stock;
      if (exceedsQuantity(quantities[row.item_id], available)) return `Insufficient stock for ${row.item_name}. Edit its bill lines.`;
    }
    return "";
  }, [pos.cartItems, items]);
  useEffect(() => {
    if (paidValid && Number(rawPaid) > total) dispatch(setPosField({ field: "paid_amount", value: total.toFixed(2) }));
  }, [paidValid, rawPaid, total, dispatch]);
  useEffect(() => {
    const handleKey = event => {
      if (event.key === "F2") { event.preventDefault(); searchRef.current?.focus(); searchRef.current?.select(); }
      if (event.key === "F8") { event.preventDefault(); dispatch(setPosField({ field: "paid_amount", value: total.toFixed(2) })); }
      if (event.key === "F9") { event.preventDefault(); saveRef.current?.click(); }
      if (event.key === "Escape") { setSearchOpen(false); setQuery(""); setDraft(null); setEditingId(null); searchRef.current?.focus(); }
    };
    window.addEventListener("keydown", handleKey);
    return () => window.removeEventListener("keydown", handleKey);
  }, [dispatch, total]);

  const field = (name, value) => { dispatch(setPosField({ field: name, value })); setLocalError(""); };
  const resetEntry = () => { setDraft(null); setEditingId(null); searchRef.current?.focus(); };
  const chooseItem = item => {
    setDraft({ ...item, quantity: "1", unit_price: formatInputDecimal(item.sale_price), selected_unit: item.default_selling_unit,
      pricing_unit: item.sale_pricing_unit, selling_mode: "weight", requested_amount: "", actual_measured_quantity: "" });
    setEditingId(null); setQuery(""); setSearchOpen(false); setSavedBill(null);
    requestAnimationFrame(() => { entryRef.current?.focus(); entryRef.current?.select(); });
  };
  const editLine = row => {
    const latest = items.find(item => item.id === row.item_id);
    setDraft({ ...row, quantity: formatInputDecimal(row.quantity), unit_price: formatInputDecimal(row.unit_price),
      actual_measured_quantity: formatInputDecimal(row.actual_measured_quantity), stock_quantity: latest?.stock_quantity ?? row.available_stock });
    setEditingId(row.cart_id); setSearchOpen(false);
    requestAnimationFrame(() => { entryRef.current?.focus(); entryRef.current?.select(); });
  };
  const saveLine = () => {
    if (editingId) dispatch(updateCartItem({ itemId: editingId, patch: draft })); else dispatch(addToCart(draft));
    setLocalError(""); setConfirmClear(false); resetEntry();
  };
  const saveBill = async (print = false) => {
    if (!billReady || !pos.cartItems.length || pos.submitting || draft) return;
    if (cartError || !paidValid || customerNeeded) {
      setLocalError(cartError || (!paidValid ? "Enter a valid paid amount." : "Choose a customer for a balance due, or pay the full total.")); return;
    }
    setLocalError("");
    const result = await dispatch(submitSale());
    if (submitSale.fulfilled.match(result)) {
      setSavedBill(result.payload); dispatch(fetchItems()); searchRef.current?.focus();
      if (print || editingBill) navigate(`/bills/${result.payload.id}`);
    }
  };
  const canSave = billReady && pos.cartItems.length > 0 && !pos.submitting && !draft && !cartError && paidValid && !customerNeeded;
  const hint = draft ? "Add or update the current item to finish this bill." : customerNeeded ? "Credit sale? Select a customer. Cash sale? Choose Exact below." : "";

  return <div className="pos-shell">
    <div className="pos-toolbar"><div className="flex min-w-0 items-center gap-3"><div className="pos-toolbar-icon"><ReceiptText size={19} /></div>
      <div><h1 className="text-lg font-bold tracking-tight text-slate-950">Point of sale</h1><p className="text-[11px] text-slate-500">Search. Add. Bill.</p></div><span className="pos-session-badge"><span /> {editingBill ? `Editing ${pos.invoice_number || "bill"}` : "New sale"}</span></div>
      <div className="flex shrink-0 items-center gap-2"><Link to="/bills" className="pos-text-button">Recent bills <ArrowUpRight size={14} /></Link>
        {confirmClear ? <><button type="button" className="pos-text-button text-rose-700" onClick={() => { dispatch(clearCart()); resetEntry(); setConfirmClear(false); setSavedBill(null); setLocalError(""); if(editingBill) navigate("/sales/pos"); }}>Clear all?</button>
          <button type="button" className="pos-icon-button" aria-label="Keep current bill" onClick={() => setConfirmClear(false)}><X size={15} /></button></> :
          <button type="button" className="pos-text-button" disabled={pos.submitting || (!pos.cartItems.length && !draft)} onClick={() => setConfirmClear(true)}><Plus size={15} /> New bill</button>}</div></div>

    {(billError || !billReady) && <p role="status" className="text-sm text-rose-700">{billError || "Loading bill for editing..."}</p>}<div className="pos-workspace"><section className="pos-bill-panel" aria-label="Sale items">
      <div className="pos-search-zone" onBlur={event => { if (!event.currentTarget.contains(event.relatedTarget)) setSearchOpen(false); }}>
        <div className="pos-search-input"><Search size={20} strokeWidth={1.8} />
          <input ref={searchRef} autoFocus type="search" className="no-native-search-clear" aria-label="Search products" role="combobox" aria-autocomplete="list" aria-controls="pos-search-results"
            aria-expanded={Boolean(searchOpen && query.trim())} aria-activedescendant={searchOpen && results.length ? `pos-result-${results[activeResult]?.id}` : undefined}
            placeholder="Search product name or SKU..." value={query} onFocus={() => setSearchOpen(true)} onChange={event => { setQuery(event.target.value); setActiveResult(0); setSearchOpen(true); }}
            onKeyDown={event => {
              if (event.key === "ArrowDown" || event.key === "ArrowUp") { event.preventDefault(); setSearchOpen(true); setActiveResult(index => results.length ? (index + (event.key === "ArrowDown" ? 1 : -1) + results.length) % results.length : 0); }
              if (event.key === "Enter") { event.preventDefault(); const item = results[activeResult]; if (item && Number(item.stock_quantity) > 0) chooseItem(item); }
            }} />
          {query ? <button type="button" className="pos-icon-button" aria-label="Clear product search" onClick={() => { setQuery(""); searchRef.current?.focus(); }}><X size={16} /></button> : <kbd>F2</kbd>}</div>
        {searchOpen && query.trim() && <div id="pos-search-results" role="listbox" aria-label="Matching products" className="pos-search-results">
          <div className="pos-search-caption">{itemsState.loading ? "Loading products..." : `${results.length} matches`}<span>↑ ↓ navigate · Enter select</span></div>
          {results.map((item, index) => <button type="button" role="option" aria-selected={index === activeResult} tabIndex={-1} id={`pos-result-${item.id}`} key={item.id}
            className={`pos-search-result ${index === activeResult ? "is-active" : ""}`} disabled={Number(item.stock_quantity) <= 0} onMouseEnter={() => setActiveResult(index)} onMouseDown={event => event.preventDefault()} onClick={() => chooseItem(item)}>
            <span className="pos-result-icon"><ShoppingBag size={17} /></span><span className="min-w-0 flex-1"><strong>{item.item_name}</strong><small>{item.sku} &middot; {item.grade_name || "Unspecified grade"} / {Number(item.stock_quantity) > 0 ? stockDisplay(item.stock_quantity, item.unit) + " available" : "Out of stock"}</small></span>
            <span className="pos-result-rate">{formatRate(item.sale_price, item.sale_pricing_unit)}</span><Plus size={16} /></button>)}
          {!results.length && <p className="p-5 text-sm text-slate-500">{itemsState.error || "No matching products. Try another name or SKU."}</p>}</div>}
      </div>
      <PosLineEntry value={draft} reserved={reserved} editing={Boolean(editingId)} inputRef={entryRef} onChange={patch => setDraft(current => ({ ...current, ...patch }))} onSubmit={saveLine} onCancel={resetEntry} />
      <div className="pos-cart-heading"><h2>Current bill <span>{pos.cartItems.length}</span></h2><span>Click the pencil to edit a line</span></div>
      <div className="pos-cart-scroll">{pos.cartItems.length ? <table className="pos-cart-table"><thead><tr><th>#</th><th>Product</th><th>Quantity</th><th>Rate</th><th>Amount</th><th><span className="sr-only">Actions</span></th></tr></thead>
        <tbody>{pos.cartItems.map((row, index) => {
          const calculated = calculateLine(row, row);
          return <tr key={row.cart_id} className={editingId === row.cart_id ? "is-editing" : ""}>
            <td className="pos-line-number">{String(index + 1).padStart(2, "0")}</td>
            <td><p className="pos-product-name">{row.item_name}</p><p className="pos-product-meta">{row.sku} &middot; {row.selling_mode === "amount" ? `By amount · ${formatCurrency(row.requested_amount)}` : row.unit === "g" ? "By weight" : "By quantity"}{calculated.error && <span className="ml-1 text-rose-600">Check quantity</span>}</p></td>
            <td className="whitespace-nowrap font-semibold tabular-nums">{stockDisplay(calculated.base_quantity, row.base_unit || row.unit)}</td>
            <td className="whitespace-nowrap text-xs text-slate-500">{formatRate(row.unit_price, row.pricing_unit)}</td><td className="whitespace-nowrap text-right font-bold tabular-nums">{formatCurrency(calculated.line_total)}</td>
            <td><div className="flex justify-end gap-1"><button type="button" className="pos-icon-button" aria-label={`Edit ${row.item_name} line ${index + 1}`} onClick={() => editLine(row)}><Pencil size={14} /></button>
              <button type="button" className="pos-icon-button pos-remove-button" aria-label={`Remove ${row.item_name} line ${index + 1}`} onClick={() => { dispatch(removeFromCart(row.cart_id)); if (editingId === row.cart_id) resetEntry(); }}><Trash2 size={14} /></button></div></td></tr>;
        })}</tbody></table> : <div className="pos-empty-bill"><div className="pos-empty-receipt"><ReceiptText size={35} strokeWidth={1.1} /></div><h2>Your next bill starts here</h2><p>Search a product above and add it to the bill.</p>
          <span><Search size={12} /> Find a product <ChevronRight size={12} /> Add quantity <ChevronRight size={12} /> Save bill</span></div>}</div>
      {changedPrice && <p role="status" className="p-2 text-xs text-amber-700">An item selling price has changed. Existing bill rates are preserved; review them before checkout.</p>}<div className="pos-cart-footer"><span>{pos.cartItems.length} bill {pos.cartItems.length === 1 ? "line" : "lines"}</span><span className="flex items-center gap-1.5"><CheckCircle2 size={13} /> Live totals</span></div>
    </section>

    <aside className="pos-payment-panel" aria-label="Payment and checkout"><div className="pos-payment-heading"><div><p>CHECKOUT</p><h2>Payment details</h2></div><span><UserRound size={17} /></span></div>
      <div className="pos-payment-fields"><div><label htmlFor="pos-customer">Customer</label><select id="pos-customer" value={pos.customer_id} onChange={event => field("customer_id", event.target.value)}><option value="">Walk-in customer</option>{customerOptions.map(customer => <option key={customer.id} value={customer.id}>{customer.full_name}</option>)}</select></div>
        <div className="pos-note-field"><label htmlFor="pos-method">Payment method</label><select id="pos-method" value={pos.payment_method} onChange={event => field("payment_method", event.target.value)}><option value="cash">Cash</option><option value="bank_transfer">Bank Account</option></select></div>

        <div className="pos-payment-grid"><div><label htmlFor="pos-discount">Discount (%)</label><div className="pos-input-suffix"><input id="pos-discount" type="number" min="0" max="100" step="any" value={pos.discount_percent} onChange={event => field("discount_percent", event.target.value)} /><span>%</span></div></div>
          <div><div className="pos-paid-label"><label htmlFor="pos-paid">Paid (PKR)</label><button type="button" title="Pay the exact total (F8)" onClick={() => field("paid_amount", totals.total)}>Exact <kbd>F8</kbd></button></div><input id="pos-paid" type="text" inputMode="decimal" value={pos.paid_amount} onChange={event => field("paid_amount", event.target.value.replace(/[^\d.,]/g, ""))} /></div></div>
        {(Number(totals.balance) > 0 || Boolean(pos.due_date)) && (
          <div className="pos-note-field">
            <label htmlFor="pos-due-date">Due date <span>optional</span></label>
            <input
              id="pos-due-date"
              type="date"
              min={editingBill?.sale_date ? String(editingBill.sale_date).slice(0, 10) : new Date().toLocaleDateString("en-CA")}
              value={pos.due_date || ""}
              onChange={event => field("due_date", event.target.value)}
            />
          </div>
        )}
        {editingBill&&<div className="pos-note-field">
          <label>Correction reason<input value={pos.correction_reason} onChange={e=>field("correction_reason",e.target.value)} /></label>
          <label className="mt-2" style={confirmationStyle}>
            <input type="checkbox" style={{width:"auto",flexShrink:0}} checked={pos.stock_recovery_confirmed} onChange={e=>field("stock_recovery_confirmed",e.target.checked)}/>
            This corrects an incorrect bill and reflects the goods actually supplied or recovered.
          </label>
          {Number(totals.paid)<Number(pos.original_paid)&&<label className="mt-2" style={confirmationStyle}>
            <input type="checkbox" style={{width:"auto",flexShrink:0}} checked={pos.payment_correction_confirmed} onChange={e=>field("payment_correction_confirmed",e.target.checked)}/>
            The recorded payment was incorrect or any refund has already been settled.
          </label>}
        </div>}
        <div className="pos-note-field"><label htmlFor="pos-notes">Note <span>optional</span></label><input id="pos-notes" placeholder="Add a note to this bill" value={pos.notes} onChange={event => field("notes", event.target.value)} /></div></div>
      <div className="pos-payment-summary">
        <div className="pos-summary-row"><span>Subtotal</span><span>{formatCurrency(subtotal)}</span></div><div className="pos-summary-row"><span>Discount {percent > 0 ? `(${percent}%)` : ""}</span><span>{Number(totals.discount) > 0 ? "− " : ""}{formatCurrency(totals.discount)}</span></div>
        {Number(pos.tax_amount) > 0 && <div className="pos-summary-row"><span>Tax</span><span>{formatCurrency(pos.tax_amount)}</span></div>}<div className="pos-grand-total"><span>Total payable<small>PKR</small></span><strong>{total.toLocaleString("en-PK", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}</strong></div>
        <div className={`pos-balance ${Number(totals.balance) > 0 ? "has-balance" : ""}`}><span>{Number(totals.balance) > 0 ? "Balance due" : "Balance settled"}</span><strong>{formatCurrency(totals.balance)}</strong></div>
        <div className="pos-checkout-message" aria-live="polite">{localError || pos.error || cartError || !paidValid ? <p role="alert" className="text-rose-700">{localError || pos.error || cartError || "Enter a valid paid amount."}</p> : savedBill ? <p role="status" className="flex items-center gap-1.5 text-emerald-700"><CheckCircle2 size={13} />{savedBill.invoice_number} saved <Link to={`/bills/${savedBill.id}`} aria-label="View saved bill"><ArrowUpRight size={13} /></Link></p> : hint ? <p>{hint}</p> : <p className="flex items-center gap-1.5 text-emerald-700"><Check size={12} />{pos.cartItems.length ? "Ready to generate your bill" : "Add items to begin"}</p>}</div>
        <button ref={saveRef} type="button" className="pos-save-button" disabled={!canSave} onClick={() => saveBill(false)}>{pos.submitting ? <LoaderCircle size={17} className="animate-spin" /> : <ReceiptText size={17} />}{pos.submitting ? "Saving bill..." : editingBill ? "Update bill" : "Save bill"}<kbd>F9</kbd></button>
        <button type="button" className="pos-print-button" disabled={!canSave} onClick={() => saveBill(true)}><Printer size={15} />{editingBill ? " Update & print" : " Save & print"}</button>
      </div>
    </aside></div>
    <div className="pos-shortcuts"><span><Keyboard size={13} /> Keyboard ready</span><span><kbd>F2</kbd> Search <kbd>Enter</kbd> Add item <kbd>F8</kbd> Exact payment <kbd>F9</kbd> Save bill <kbd>Esc</kbd> Cancel entry</span></div>
  </div>;
}

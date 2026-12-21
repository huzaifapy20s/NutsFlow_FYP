import { useEffect, useRef, useState } from "react";
import { nanoid } from "@reduxjs/toolkit";
import axiosClient from "../api/axiosClient";
import ModalFrame from "./common/ModalFrame";
import ResponsiveTable from "./common/ResponsiveTable";
import { formatCurrency, formatDate, paymentStatusLabel } from "../utils/formatters";
import { allocatePayment } from "../utils/paymentAllocation";

const cents = value => Math.round(Number(value || 0) * 100);

export default function PaymentModal({ kind, partyId, invoiceId, onClose, onSaved }) {
  const [context, setContext] = useState(null), [accounts, setAccounts] = useState([]);
  const [mode, setMode] = useState("new"), [account, setAccount] = useState("");
  const [amount, setAmount] = useState(""), [rows, setRows] = useState({});
  const [manualAllocation, setManualAllocation] = useState(false);
  const [paymentDate, setPaymentDate] = useState(() => new Date().toLocaleDateString("en-CA"));
  const [reference, setReference] = useState(""), [notes, setNotes] = useState("");
  const [advance, setAdvance] = useState(false), [paymentId, setPaymentId] = useState("");
  const [journalId, setJournalId] = useState(""), [verification, setVerification] = useState(""), [verified, setVerified] = useState(false);
  const [cancelId, setCancelId] = useState(null), [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false), [error, setError] = useState("");
  const pending = useRef(null), saving = useRef(false);
  const title = kind === "supplier" ? "Make Payment" : "Receive Payment";
  const base = `/api/payments/${kind}`;
  const load = async () => {
    const response = await axiosClient.get(`${base}/${partyId}/context`);
    setContext(response.data.data);
  };
  useEffect(() => {
    let live = true;
    Promise.all([axiosClient.get(`${base}/${partyId}/context`), axiosClient.get("/api/accounts/financial-accounts", { params: { lookup: true } })])
      .then(([data, financial]) => {
        if (!live) return;
        const value = data.data.data;
        setContext(value);
        setAccounts(financial.data.data.filter(a => a.is_active && ["cash", "bank"].includes(a.account_type)));
        const invoice = value.invoices.find(i => i.id === invoiceId);
        if (invoice && cents(invoice.balance_due) > 0) { setRows({ [invoice.id]: invoice.balance_due }); setAmount(invoice.balance_due); }
      }).catch(e => { if (live) setError(e.response?.data?.message || "Unable to load payments."); });
    return () => { live = false; };
  }, [base, partyId, invoiceId]);
  const effectiveRows = mode === "new" && !manualAllocation ? allocatePayment(context?.invoices || [], amount, invoiceId) : rows;
  const allocated = Object.values(effectiveRows).reduce((sum, value) => sum + cents(value), 0);
  const changeAllocation = (id, value) => {
    const next = { ...effectiveRows, [id]: value };
    setManualAllocation(true);
    setRows(next);
    if (mode === "new" && !advance) setAmount((Object.values(next).reduce((sum, entry) => sum + cents(entry), 0) / 100).toFixed(2));
  };
  const selected = context?.payments.find(p => String(p.id) === paymentId);
  const available = mode === "advance" ? cents(selected?.unallocated_amount) : cents(amount);
  const submit = async event => {
    event.preventDefault();
    if (saving.current) return;
    const allocations = Object.entries(effectiveRows).filter(([, value]) => cents(value) > 0).map(([id, value]) => ({ invoice_id: Number(id), amount: value }));
    let url = base, payload;
    if (cancelId) { url += `/${cancelId}/cancel`; payload = { reason }; }
    else if (mode === "advance") { url += `/${paymentId}/allocate`; payload = { allocations }; }
    else if (mode === "journal") {
      url += "/adopt-journal";
      payload = { [`${kind}_id`]: partyId, journal_id: journalId, account_id: account, verification_note: verification, verified_cash_posting: verified, allocations };
    } else payload = { [`${kind}_id`]: partyId, account_id: account, amount, payment_date: paymentDate, reference_number: reference, notes, allow_advance: advance, allocations };
    const signature = JSON.stringify([url, payload]);
    if (pending.current?.signature !== signature) pending.current = { signature, key: nanoid() };
    saving.current = true; setBusy(true); setError("");
    try {
      await axiosClient.post(url, { ...payload, request_key: pending.current.key });
      pending.current = null; setRows({}); setAmount(""); setCancelId(null); setReason(""); setPaymentId(""); setMode("history"); setManualAllocation(false); setAdvance(false);
      await load(); onSaved?.();
    } catch (e) { setError(e.response?.data?.message || "Unable to confirm payment. Retry unchanged to safely check the same request."); }
    finally { saving.current = false; setBusy(false); }
  };
  return <ModalFrame label={title} onClose={() => { if (!saving.current) onClose(); }}>
    <div className="max-h-[92vh] w-full max-w-4xl overflow-y-auto rounded-2xl border border-slate-200 bg-white shadow-2xl">
      <div className="h-1.5 bg-[#ffcf83]" /><header className="flex items-center justify-between border-b p-4"><h3 className="font-bold">{title}</h3><button className="secondary-btn" disabled={busy} onClick={onClose}>Back</button></header>
      <div className="space-y-3 p-4">
        {error && <p role="alert" className="text-sm text-rose-700">{error}</p>}
        {!context ? <p>Loading payment details...</p> : <>
          <p className="text-sm">Party balance: {formatCurrency(context.party_balance)}</p>
          <nav className="flex flex-wrap gap-2">{[["new", title], ["advance", "Allocate Advance"], ["journal", "Link Verified Journal"], ["history", "Payment History"]].map(([value, label]) => <button key={value} disabled={busy} className={mode === value ? "primary-btn" : "secondary-btn"} onClick={() => { setMode(value); setCancelId(null); setRows({}); setManualAllocation(false); setAdvance(false); }}>{label}</button>)}</nav>
          <form className="space-y-3" onSubmit={submit}><fieldset disabled={busy} className="space-y-3">
            {mode === "history" ? <>
              <ResponsiveTable><table><thead><tr>{["Date / Reference", "Account", "Amount", "Allocated / Advance", "Status / Actions"].map(h => <th key={h}>{h}</th>)}</tr></thead>
                <tbody>{context.payments.map(p => <tr key={p.id}><td>{p.payment_date.slice(0, 10)}<p>{p.reference_number}</p><p className="text-xs text-slate-500">Journal #{p.source_journal_id || "legacy"}</p></td><td>{p.account_name}</td><td>{formatCurrency(p.amount)}</td><td>{formatCurrency(p.allocated_amount)} / {formatCurrency(p.unallocated_amount)}{p.allocations.map(a => <p key={a.id} className="text-xs">Invoice #{a.invoice_id}: {formatCurrency(a.amount)}</p>)}</td><td>{p.status}<p>{p.cancellation_reason}</p>{p.status === "active" && p.source_journal_id && <button type="button" className="secondary-btn" onClick={() => { setCancelId(p.id); setReason(""); }}>Cancel Payment</button>}</td></tr>)}</tbody></table></ResponsiveTable>
              {cancelId && <div className="space-y-2"><p>Reverse payment #{cancelId}, restore invoice dues and reverse its Cash / Bank posting.</p><label className="label">Cancellation reason<input required value={reason} onChange={e => setReason(e.target.value)} /></label><button className="danger-btn" disabled={busy}>Confirm Accounting Reversal</button></div>}
            </> : <>
              {mode === "advance" ? <label className="label">Unallocated payment<select required value={paymentId} onChange={e => setPaymentId(e.target.value)}><option value="">Select payment</option>{context.payments.filter(p => p.status === "active" && p.source_journal_id && cents(p.unallocated_amount) > 0).map(p => <option key={p.id} value={p.id}>#{p.id} — {formatCurrency(p.unallocated_amount)} — {p.reference_number}</option>)}</select></label> : <label className="label">Cash / Bank account<select required value={account} onChange={e => setAccount(e.target.value)}><option value="">Select account</option>{accounts.map(a => <option key={a.id} value={a.id}>{a.account_name} ({a.account_type})</option>)}</select></label>}
              {mode === "new" && <div className="grid gap-3 sm:grid-cols-2"><label className="label">Actual amount paid / received<input required type="number" min="0.01" step="0.01" value={amount} onChange={e => { setAmount(e.target.value); setManualAllocation(false); }} /></label><label className="label">Payment date<input required type="date" value={paymentDate} onChange={e => setPaymentDate(e.target.value)} /></label><label className="label">Reference<input maxLength={100} value={reference} onChange={e => setReference(e.target.value)} /></label><label className="label">Notes<input value={notes} onChange={e => setNotes(e.target.value)} /></label></div>}
              {mode === "journal" && <div className="space-y-2"><p className="text-xs text-slate-600">Link only a verified historical party payment. No accounting entry or cash movement will be posted. Ambiguous journals require separate reconciliation.</p><label className="label">Journal ID<input required type="number" min="1" value={journalId} onChange={e => setJournalId(e.target.value)} /></label><label className="label">Verification evidence / reconciliation reference<textarea required value={verification} onChange={e => setVerification(e.target.value)} /></label><label className="flex items-center gap-2 text-xs"><input required type="checkbox" checked={verified} onChange={e => setVerified(e.target.checked)} />I verified the party, Cash / Bank posting and reconciled balances.</label></div>}
              <ResponsiveTable><table><thead><tr>{["Invoice", "Status", "Outstanding", "Allocate amount"].map(h => <th key={h}>{h}</th>)}</tr></thead><tbody>{context.invoices.filter(i => cents(i.balance_due) > 0).map(i => <tr key={i.id}><td><div className="font-medium">{i.invoice_number || `#${i.id}`}</div>{i.due_date && <div className="mt-0.5 flex flex-wrap items-center gap-1 text-[11px] text-slate-500"><span>Due {formatDate(i.due_date)}</span>{i.is_overdue && <span className="rounded-full bg-rose-100 px-1.5 py-0.5 text-[10px] font-semibold text-rose-700">Overdue {i.overdue_days}d</span>}</div>}</td><td>{paymentStatusLabel(i.payment_status)}</td><td>{formatCurrency(i.balance_due)}</td><td><input aria-label={`Allocate ${i.invoice_number || i.id}`} type="number" min="0" max={i.balance_due} step="0.01" value={effectiveRows[i.id] || ""} onChange={e => changeAllocation(i.id, e.target.value)} /></td></tr>)}</tbody></table></ResponsiveTable>
              {mode === "new" && <p className="text-sm">Actual Cash / Bank movement: {formatCurrency(amount)}. Invoice allocation: {formatCurrency(allocated / 100)}.</p>}
              <p>Allocated: {formatCurrency(allocated / 100)}{mode !== "journal" && ` | Remaining advance: ${formatCurrency((available - allocated) / 100)}`}</p>
              {mode === "new" && <label className="flex items-center gap-2 text-xs"><input type="checkbox" checked={advance} onChange={e => setAdvance(e.target.checked)} />Keep any unallocated amount as a party advance.</label>}
              <button className="primary-btn" disabled={busy || (mode !== "journal" && allocated > available)}>{busy ? "Saving..." : mode === "journal" ? "Link Verified Payment" : mode === "advance" ? "Apply Advance" : title}</button>
            </>}
          </fieldset></form>
        </>}
      </div>
    </div>
  </ModalFrame>;
}

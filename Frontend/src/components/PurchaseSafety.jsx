import { useEffect, useState } from "react";
import ModalFrame from "./common/ModalFrame";
import ResponsiveTable from "./common/ResponsiveTable";
import Pagination from "./common/Pagination";
import ListFeedback from "./common/ListFeedback";
import useServerList from "../hooks/useServerList";
import axiosClient from "../api/axiosClient";
import { formatCurrency } from "../utils/formatters";

export function PurchaseHistory({ purchaseId }) {
  const history = useServerList(`/api/purchases/${purchaseId}/history`);
  return <>
    <ListFeedback list={history}/>
    {!history.loading && !history.error && !history.rows.length && <p className="text-xs text-slate-500">No recorded history. Legacy history is unavailable.</p>}
    <ResponsiveTable><table><thead><tr>{["Date", "Action", "Reason / Changes", "User"].map(title=><th key={title}>{title}</th>)}</tr></thead>
      <tbody>{history.rows.map(row=><tr key={row.id}>
        <td>{new Date(row.created_at).toLocaleString()}</td><td>{row.action}</td>
        <td>{row.reason}
          {row.old_values && <p>Total: {formatCurrency(row.old_values.total_amount)} &rarr; {formatCurrency(row.new_values.total_amount)}</p>}
          <details><summary>Invoice and accounting references</summary>
            <p>Original #{row.original_journal_id || "-"}; posting #{row.journal_id || "-"}; reversal #{row.reversal_id || "-"}</p>
            <p>Stock movements: {row.movement_ids?.join(", ") || "-"}</p>
            <p>Price history: {row.price_change_ids?.join(", ") || "-"}</p>
            <pre className="whitespace-pre-wrap break-all text-[10px]">{JSON.stringify({before:row.old_values,after:row.new_values},null,2)}</pre>
          </details>
        </td><td>{row.performed_by}</td>
      </tr>)}</tbody></table></ResponsiveTable>
    <Pagination pagination={history.pagination} onPageChange={history.setPage} loading={history.loading}/>
  </>;
}

export function PurchaseCancelModal({ purchaseId, onClose, onSaved }) {
  const [purchase, setPurchase] = useState(null);
  const [reason, setReason] = useState("");
  const [settled, setSettled] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(()=>{
    const controller = new AbortController();
    axiosClient.get(`/api/purchases/${purchaseId}`, {signal:controller.signal})
      .then(response=>setPurchase(response.data.data))
      .catch(error=>{if(!controller.signal.aborted)setError(error.response?.data?.message || "Unable to load purchase.");});
    return ()=>controller.abort();
  },[purchaseId]);
  const cancel = async event => {
    event.preventDefault();
    if(busy || !purchase)return;
    setBusy(true);setError("");
    try {
      await axiosClient.post(`/api/purchases/${purchaseId}/cancel`, {
        expected_revision:purchase.revision, reason, payment_correction_confirmed:settled,
      });
      onSaved();onClose();
    } catch(error) {
      setError(error.response?.data?.message || "Unable to cancel purchase.");
    } finally {setBusy(false);}
  };
  return <ModalFrame label="Cancel Purchase" onClose={()=>{if(!busy)onClose();}}>
    <div className="max-h-[90vh] w-full max-w-2xl overflow-y-auto rounded-2xl border border-slate-200 bg-white shadow-2xl">
      <div className="h-1.5 bg-[#ffcf83]"/>
      <header className="flex items-center justify-between border-b p-4"><h3 className="text-lg font-bold">Cancel Purchase</h3><button className="secondary-btn" disabled={busy} onClick={onClose}>Back</button></header>
      <div className="p-4">
        {error && <p role="alert" className="mb-3 text-xs text-rose-700">{error}</p>}
        {!purchase && !error && <p role="status">Loading purchase...</p>}
        {purchase && <form onSubmit={cancel}>
          <p className="mb-3 text-sm font-semibold">{purchase.invoice_number} &middot; {formatCurrency(purchase.total_amount)}</p>
          <p className="mb-3 text-xs">Cancel an incorrect purchase only after its supplier settlement is resolved. The original invoice and history remain. Linked payments and unsafe stock activity will block cancellation.</p>
          <label className="label">Reason<textarea required value={reason} onChange={event=>setReason(event.target.value)}/></label>
          {Number(purchase.paid_amount)>0 && <label className="my-3 flex items-start gap-2 text-xs">
            <input type="checkbox" required checked={settled} onChange={event=>setSettled(event.target.checked)}/>
            The recorded payment was incorrect or the supplier refund has already been received and settled. No refund remains outstanding.
          </label>}
          <button type="submit" className="primary-btn" disabled={busy || purchase.purchase_status!=="completed"}>{busy?"Cancelling...":"Cancel Purchase"}</button>
        </form>}
      </div>
    </div>
  </ModalFrame>;
}

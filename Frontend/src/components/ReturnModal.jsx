import { useEffect, useState } from "react";
import { nanoid } from "@reduxjs/toolkit";
import axiosClient from "../api/axiosClient";
import ModalFrame from "./common/ModalFrame";
import ResponsiveTable from "./common/ResponsiveTable";
import Pagination from "./common/Pagination";
import ListFeedback from "./common/ListFeedback";
import useServerList from "../hooks/useServerList";
import { formatCurrency, formatRate } from "../utils/formatters";
import { stockDisplay, unitFactor } from "../utils/uom";

export default function ReturnModal({kind,invoiceId,onClose,onSaved}) {
  const [invoice,setInvoice]=useState(null),[accounts,setAccounts]=useState([]),[rows,setRows]=useState({});
  const [reason,setReason]=useState(""),[settlement,setSettlement]=useState("outstanding"),[account,setAccount]=useState("");
  const [received,setReceived]=useState(false),[settled,setSettled]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState("");
  const [key,setKey]=useState(()=>nanoid()),[tab,setTab]=useState("Items"),[cancel,setCancel]=useState(null),[cancelReason,setCancelReason]=useState(""),[confirmed,setConfirmed]=useState(false);
  const history=useServerList(`/api/returns/${kind}/${invoiceId}/history`);
  const load=()=>axiosClient.get(`/api/returns/${kind}/${invoiceId}`).then(response=>setInvoice(response.data.data));
  useEffect(()=>{let live=true;Promise.all([axiosClient.get(`/api/returns/${kind}/${invoiceId}`),axiosClient.get("/api/accounts/financial-accounts",{params:{lookup:true}})]).then(([data,financial])=>{if(live){setInvoice(data.data.data);setAccounts(financial.data.data);}}).catch(error=>{if(live)setError(error.response?.data?.message || "Unable to load return details.");});return()=>{live=false;};},[kind,invoiceId]);
  const change=(line,field,value)=>setRows(current=>({...current,[line.line_id]:{...current[line.line_id],[field]:value}}));
  const amount=line=>{
    const row=rows[line.line_id];if(!row?.quantity)return 0;
    const quantity=Number(row.quantity)*Number(unitFactor(row.unit || line.selected_unit,line.base_unit));
    return Math.round(Number(line.allocation)*(Number(line.returned)+quantity)/Number(line.quantity)*100)/100-Number(line.returned_amount);
  };
  const total=(invoice?.items || []).reduce((sum,line)=>sum+amount(line),0);
  const refund=Math.max(0,total-Number(invoice?.balance_due || 0));
  const save=async event=>{
    event.preventDefault();if(busy)return;setBusy(true);setError("");
    try {
      if(cancel)await axiosClient.post(`/api/returns/${cancel.id}/cancel`,{expected_revision:cancel.revision,reason:cancelReason,correction_confirmed:confirmed,settled});
      else await axiosClient.post(`/api/returns/${kind}/${invoiceId}`,{request_key:key,reason,settlement,account_id:account || null,goods_received:received,settled,
        lines:invoice.items.filter(line=>Number(rows[line.line_id]?.quantity)>0).map(line=>({line_id:line.line_id,quantity:rows[line.line_id].quantity,unit:rows[line.line_id].unit || line.selected_unit,condition:rows[line.line_id].condition || "sellable"}))});
      setRows({});setReason("");setKey(nanoid());setCancel(null);setSettled(false);setReceived(false);setConfirmed(false);await load();history.reload();onSaved?.();setTab("History");
    } catch(error){setError(error.response?.data?.message || "Unable to save return.");}finally{setBusy(false);}
  };
  return <ModalFrame label="Return Items" onClose={()=>{if(!busy)onClose();}}><div className="max-h-[92vh] w-full max-w-4xl overflow-y-auto rounded-2xl border border-slate-200 bg-white shadow-2xl">
    <div className="h-1.5 bg-[#ffcf83]"/><header className="flex items-center justify-between border-b p-4"><div><h3 className="font-bold">Return Items - {invoice?.invoice_reference}</h3><p className="text-xs text-slate-500">{invoice?.party_name} | {invoice?.return_status?.replaceAll("_"," ")}</p></div><button className="secondary-btn" disabled={busy} onClick={onClose}>Back</button></header>
    <div className="space-y-3 p-4">{error&&<p role="alert" className="text-xs text-rose-700">{error}</p>}
    <nav className="flex gap-2">{["Items","History"].map(value=><button key={value} className={tab===value?"primary-btn":"secondary-btn"} disabled={busy} onClick={()=>{setTab(value);setCancel(null);}}>{value}</button>)}</nav>
    {tab==="Items"&&invoice&&<form className="space-y-3" onSubmit={save}>
      <ResponsiveTable><table><thead><tr>{["Item","Original / Returned / Remaining","Original Price","Return Quantity","Return Amount"].map(value=><th key={value}>{value}</th>)}</tr></thead><tbody>{invoice.items.map(line=><tr key={line.line_id}>
        <td>{line.item_name}{kind==="purchases"&&<p className="text-xs">Available: {stockDisplay(line.available_stock,line.base_unit)}</p>}</td>
        <td>{stockDisplay(line.quantity,line.base_unit)} / {stockDisplay(line.returned,line.base_unit)} / {stockDisplay(line.remaining,line.base_unit)}</td><td>{formatRate(line.rate,line.pricing_unit)}</td>
        <td><input aria-label={`Return quantity ${line.line_id}`} type="number" min="0" step="any" value={rows[line.line_id]?.quantity || ""} onChange={event=>change(line,"quantity",event.target.value)}/>
        <select aria-label={`Return unit ${line.line_id}`} value={rows[line.line_id]?.unit || line.selected_unit} onChange={event=>change(line,"unit",event.target.value)}>{(line.base_unit==="g"?["kg","g","mg"]:[line.base_unit]).map(unit=><option key={unit}>{unit}</option>)}</select>
        {kind==="sales"&&<select aria-label={`Item condition ${line.line_id}`} value={rows[line.line_id]?.condition || "sellable"} onChange={event=>change(line,"condition",event.target.value)}><option value="sellable">Sellable</option><option value="damaged">Damaged - write off</option></select>}</td>
        <td>{formatCurrency(amount(line))}</td>
      </tr>)}</tbody></table></ResponsiveTable>
      <p className="text-sm font-semibold">Return amount: {formatCurrency(total)} | Outstanding adjustment: {formatCurrency(Math.min(total,Number(invoice.balance_due)))} | Refund: {formatCurrency(refund)}</p>
      <p className="text-xs text-slate-500">Outstanding balance is adjusted first; only the remainder is refunded. Original invoice prices, discount and tax apply. Final amounts are validated when saved. Damaged goods are written off and never added to sellable stock.</p>
      <label className="label">Return reason<textarea required value={reason} onChange={event=>setReason(event.target.value)}/></label>
      <label className="label">Settlement method<select value={settlement} onChange={event=>{setSettlement(event.target.value);setAccount("");setSettled(false);}}><option value="outstanding">Adjust outstanding balance</option><option value="cash">Cash refund {kind==="sales"?"paid":"received"}</option><option value="bank">Bank refund {kind==="sales"?"paid":"received"}</option><option disabled value="pending">Credit / refund pending - unavailable</option></select></label>
      <p className="text-xs text-slate-500">Pending refunds require a credit settlement workflow which is not configured. No payment is posted for an outstanding-balance adjustment.</p>
      {settlement!=="outstanding"&&refund>0&&<><label className="label">Refund account<select required value={account} onChange={event=>setAccount(event.target.value)}><option value="">Select account</option>{accounts.filter(row=>row.is_active&&row.account_type===settlement).map(row=><option key={row.id} value={row.id}>{row.account_name}</option>)}</select></label><label className="flex items-start gap-2 text-xs"><input type="checkbox" required checked={settled} onChange={event=>setSettled(event.target.checked)}/>The refund was actually {kind==="sales"?"paid":"received"}; it has not been posted separately.</label></>}
      {kind==="sales"&&<label className="flex items-start gap-2 text-xs"><input required type="checkbox" checked={received} onChange={event=>setReceived(event.target.checked)}/>Goods have actually been received in the selected condition.</label>}
      <button className="primary-btn" disabled={busy || !Object.values(rows).some(row=>Number(row.quantity)>0)}>{busy?"Saving...":"Confirm Return"}</button>
    </form>}
    {tab==="History"&&<><ListFeedback list={history}/><ResponsiveTable><table><thead><tr>{["Return","Amount","Settlement","Status / History"].map(value=><th key={value}>{value}</th>)}</tr></thead><tbody>{history.rows.map(row=><tr key={row.id}><td>{row.reference}<p>{row.reason}</p></td><td>{formatCurrency(row.amount)}</td><td>{row.settlement}</td><td>{row.status}<details><summary>History</summary>{row.lines?.map(line=><p key={line.line_id}>{line.item_name}: {stockDisplay(line.quantity,line.base_unit)} - {formatCurrency(line.amount)} - {line.condition}</p>)}{row.audit.map((entry,index)=><p key={index}>{entry.at}: {entry.action} | User #{entry.user_id} | {entry.reason}</p>)}</details>{row.status==="completed"&&<button className="secondary-btn" onClick={()=>{setCancel(row);setCancelReason("");setConfirmed(false);setSettled(false);}}>Cancel return</button>}</td></tr>)}</tbody></table></ResponsiveTable><Pagination pagination={history.pagination} onPageChange={history.setPage} loading={history.loading}/>
      {cancel&&<form className="space-y-3 rounded-xl border p-3" onSubmit={save}><p className="text-xs">Correct an incorrectly recorded return only after goods and payment settlement are resolved.</p><label className="label">Cancellation reason<input required value={cancelReason} onChange={event=>setCancelReason(event.target.value)}/></label><label className="flex gap-2 text-xs"><input required type="checkbox" checked={confirmed} onChange={event=>setConfirmed(event.target.checked)}/>The goods correction is resolved.</label>{Number(cancel.refund)>0&&<label className="flex gap-2 text-xs"><input required type="checkbox" checked={settled} onChange={event=>setSettled(event.target.checked)}/>The refund correction is settled and has not been posted separately.</label>}<button className="primary-btn" disabled={busy}>Confirm cancellation</button></form>}
    </>}
    </div></div></ModalFrame>;
}

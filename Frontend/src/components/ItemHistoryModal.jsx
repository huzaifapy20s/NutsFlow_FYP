import { useEffect, useState } from "react";
import { X } from "lucide-react";
import { Link } from "react-router-dom";
import ModalFrame from "./common/ModalFrame";
import Pagination from "./common/Pagination";
import ListFeedback from "./common/ListFeedback";
import ResponsiveTable from "./common/ResponsiveTable";
import useServerList from "../hooks/useServerList";
import axiosClient from "../api/axiosClient";
import { formatCurrency, formatRate } from "../utils/formatters";
import { stockDisplay } from "../utils/uom";
import "./item-history.css";

const missing = "\u2014";
const rate = (value, unit) => value == null || value === "Unavailable" ? missing : formatRate(value, unit);
function Reference({ row, kind }) {
  const type = kind === "sales" || row.reference_type === "sale" ? "sale" : kind === "purchases" || row.reference_type === "purchase" || row.source?.startsWith("purchase") ? "purchase" : null;
  if (!type || !row.reference_id || row.reference_available === false) return <span>{row.reference || (row.reference_id ? `Reference #${row.reference_id}${row.reference_available === false ? " (reversed)" : ""}` : missing)}</span>;
  return <Link className="text-slate-700 underline" to={type === "sale" ? `/bills/${row.reference_id}` : `/purchases?invoice=${row.reference_id}`}>{row.reference || `Reference #${row.reference_id}`}</Link>;
}
function History({ id, kind }) {
  const list = useServerList(`/api/items/${id}/history/${kind}`);
  const prices = kind.endsWith("prices"), stock = kind === "stock", purchase = kind === "purchases";
  const headings = prices ? ["Date / Source", "Old Rate", "New Rate", "Reference / User"] : stock ? ["Date / Reference", "Type", "Stock In", "Stock Out", "Balance"] : ["Date / " + (purchase ? "Invoice" : "Bill"), ...(purchase ? ["Supplier"] : []), "Quantity", purchase ? "Purchase Rate" : "Sale Rate", "Total"];
  return <section className="item-history-list">
    <ListFeedback list={list} />
    {!list.loading && !list.error && !list.rows.length && <p className="py-3 text-xs text-slate-500">No recorded history. Missing legacy information is unavailable.</p>}
    {!!list.rows.length && <ResponsiveTable><table className="inventory-table"><thead><tr>{headings.map(h => <th key={h}>{h}</th>)}</tr></thead><tbody>{list.rows.map(row => <tr key={row.id}>
      <td key="date"><span>{new Date(row.date).toLocaleString()}</span>{!prices && <div><Reference row={row} kind={kind} />{(row.sale_status === "voided" || row.purchase_status === "cancelled") && <span className="ml-1.5 inline-flex rounded-full bg-rose-100 px-1.5 py-0.5 text-[10px] font-semibold text-rose-700">Cancelled</span>}</div>}{prices && <div className="text-slate-500">{({initial:"Initial reference", manual:"Manual reference", purchase:"Actual purchase", "purchase reversal":"Purchase reversal"})[row.source] || row.source}</div>}</td>
      {prices ? <><td key="old">{rate(row.old_rate, row.unit)}</td><td key="new">{rate(row.new_rate, row.unit)}</td><td key="reference"><Reference row={row} kind={kind} /><div>User: {row.changed_by_name || row.changed_by || missing}</div></td></> : stock ? <><td key="type">{row.source?.replaceAll("_", " ")}</td><td key="in">{Number(row.stock_in) ? stockDisplay(row.stock_in, row.unit) : missing}</td><td key="out">{Number(row.stock_out) ? stockDisplay(row.stock_out, row.unit) : missing}</td><td key="balance">{row.balance == null ? missing : stockDisplay(row.balance, row.unit)}</td></> : <>{purchase && <td key="supplier">{row.supplier || missing}</td>}<td key="quantity">{stockDisplay(row.quantity, row.unit)}</td><td key="rate">{rate(row.rate, row.pricing_unit)}</td><td key="total">{formatCurrency(row.total)}</td></>}
    </tr>)}</tbody></table></ResponsiveTable>}
    {list.summary.quantity != null && <p className="mt-2 text-xs font-semibold">Total {purchase ? "purchased" : "sold"}: {stockDisplay(list.summary.quantity, list.summary.unit)} &middot; Total value: {formatCurrency(list.summary.value)}</p>}
    {list.summary.legacy_balance_unavailable && <p className="mt-2 text-xs text-slate-500">Legacy opening balance is unavailable; running balances cannot be verified.</p>}
    <Pagination pagination={list.pagination} onPageChange={list.setPage} loading={list.loading} />
  </section>;
}
export default function ItemHistoryModal({ item, onClose, admin }) {
  const [current, setCurrent] = useState(item);
  const [error, setError] = useState("");
  const [tab, setTab] = useState("Details");
  useEffect(() => {
    let controller;
    const refresh = () => {
      controller?.abort();
      controller = new AbortController();
      const signal = controller.signal;
      axiosClient.get(`/api/items/${item.id}`, {signal}).then(r => {if (!signal.aborted) {setCurrent(r.data.data); setError("");}}).catch(e => {if (!signal.aborted) setError(e.response?.data?.message || "Unable to refresh item details.");});
    };
    refresh();
    window.addEventListener("nutsflow:records-changed", refresh);
    window.addEventListener("focus", refresh);
    return () => { controller?.abort(); window.removeEventListener("nutsflow:records-changed", refresh); window.removeEventListener("focus", refresh); };
  }, [item.id]);
  const i = current, costUnit = i.cost_display_unit || (i.unit === "g" ? "kg" : i.unit);
  const protectedValue = value => admin ? value : "Restricted";
  const cards = [["Available Stock", stockDisplay(i.stock_quantity, i.unit)], ["Last Purchase", protectedValue(rate(i.latest_purchase_price, i.purchase_pricing_unit))], ["Selling Price", rate(i.sale_price, i.sale_pricing_unit)], ["Average Cost", protectedValue(rate(i.average_cost_display, costUnit))], ["Stock Value", protectedValue(formatCurrency(i.inventory_value))], [`Gross Profit / ${costUnit}`, protectedValue(i.gross_profit_display == null ? missing : formatCurrency(i.gross_profit_display))]];
  const details = [["Category", i.category], ["Parent product", i.parent_product_name], ["Variety", i.variety_name], ["Quality", i.grade_name], ["SKU", i.sku], ["Supported units", [...new Set([...(i.allowed_purchase_units || []), ...(i.allowed_selling_units || [])])].join(", ")], ["Low-stock threshold", stockDisplay(i.low_stock_threshold, i.unit)], ...(admin ? [["Initial purchase reference price", rate(i.initial_purchase_price, i.purchase_pricing_unit)], ["Current default purchase price", rate(i.purchase_price, i.purchase_pricing_unit)], ["Previous actual purchase rate", rate(i.previous_purchase_price, i.purchase_pricing_unit)], ["Latest actual purchase rate", rate(i.latest_purchase_price, i.purchase_pricing_unit)], ["Purchase rate difference", rate(i.purchase_rate_difference, i.purchase_pricing_unit)]] : [])];
  return <ModalFrame label="Item details" onClose={onClose}><div className="item-history-modal rounded-2xl border border-slate-200 bg-white shadow-2xl" style={{width:"92vw", maxWidth:1400, maxHeight:"92vh"}}>
    <div className="h-1.5 w-full bg-[#ffcf83]" />
    <header className="item-history-header flex items-start justify-between gap-3 border-b border-slate-200 px-5 py-3"><div><p className="text-xs font-semibold text-slate-500">Item Details</p><h3 className="text-xl font-bold text-slate-950">{i.item_name}</h3><p className="text-xs text-slate-500">{i.sku} &middot; {i.category}</p></div><button className="rounded-xl border border-slate-200 bg-white p-2 text-slate-500 hover:bg-slate-50" onClick={onClose} aria-label="Close item details"><X size={18} /></button></header>
    {error && <p role="alert" className="px-3 text-xs text-rose-700">{error}</p>}
    <div className="item-history-summary">{cards.map(([label,value]) => <div className="rounded-lg border border-slate-200 bg-slate-50" key={label}><p className="text-xs font-semibold text-slate-500">{label}</p><strong className={`text-sm ${label.startsWith("Gross Profit") && admin && Number(i.gross_profit_display) < 0 ? "text-rose-700" : "text-slate-950"}`}>{value}</strong></div>)}</div>
    <nav className="item-history-tabs border-y border-slate-200" aria-label="Item history tabs" role="tablist">{["Details","Purchases","Sales","Stock History","Price History"].map(t => <button role="tab" aria-selected={tab === t} aria-controls="item-tab-content" id={`item-tab-${t.replaceAll(" ","-")}`} key={t} className="secondary-btn" onClick={() => setTab(t)}>{t}</button>)}</nav>
    <div className="p-3" role="tabpanel" id="item-tab-content" aria-labelledby={`item-tab-${tab.replaceAll(" ","-")}`}>{tab === "Details" ? <dl className="item-history-details">{details.map(([label,value]) => <div key={label}><dt className="text-xs text-slate-500">{label}</dt><dd className="text-sm font-semibold text-slate-900">{value || missing}</dd></div>)}</dl> : !admin ? <p className="text-xs">History is restricted to administrators.</p> : tab === "Price History" ? <><h4 className="mb-2 text-sm font-semibold">Purchase Price History</h4><History id={i.id} kind="purchase-prices" /><h4 className="mb-2 mt-3 text-sm font-semibold">Sale Price History</h4><History id={i.id} kind="sale-prices" /></> : <History key={tab} id={i.id} kind={{Purchases:"purchases",Sales:"sales","Stock History":"stock"}[tab]} />}</div>
  </div></ModalFrame>;
}

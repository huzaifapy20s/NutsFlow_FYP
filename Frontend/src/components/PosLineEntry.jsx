import { ArrowRight, Check, Scale, X } from "lucide-react";
import { calculateLine, exceedsQuantity, stockDisplay, sumMoney } from "../utils/uom";
import { formatCurrency, formatInputDecimal } from "../utils/formatters";

export default function PosLineEntry({ value, reserved, editing, inputRef, onChange, onSubmit, onCancel }) {
  if (!value) return <div className="pos-entry-empty"><div className="pos-entry-empty-icon"><Scale size={22} strokeWidth={1.6} /></div>
    <div><p className="font-semibold text-slate-700">Ready for the next item</p><p className="mt-1 text-xs text-slate-500">Search a name or SKU above. Weight, amount and rate will appear here.</p></div></div>;
  const weight = (value.base_unit || value.unit) === "g";
  const byAmount = value.selling_mode === "amount";
  const calculation = calculateLine(value, value);
  const stockError = exceedsQuantity(sumMoney([reserved, calculation.base_quantity]), value.stock_quantity) ? "Not enough stock, including the other lines in this bill." : null;
  const error = calculation.error || stockError;
  const update = patch => onChange({ ...patch, actual_measured_quantity: "" });
  return <form className="pos-entry" aria-label={editing ? "Edit bill item" : "Add bill item"} onSubmit={event => { event.preventDefault(); if (!error) onSubmit(); }}>
    <div className="pos-entry-heading"><div className="min-w-0"><div className="flex items-center gap-2"><p className="truncate text-sm font-bold text-slate-950">{value.item_name}</p>{editing && <span className="pos-edit-badge">Editing</span>}</div>
      <p className="mt-0.5 truncate text-[11px] text-slate-500">{value.sku} / Stock: {stockDisplay(value.stock_quantity, value.unit)}</p></div>
      <div className="flex shrink-0 items-center gap-2">{weight && <div className="pos-segment" aria-label="Selling mode">{[['weight', 'By weight'], ['amount', 'By amount']].map(([mode, label]) =>
        <button type="button" key={mode} aria-pressed={value.selling_mode === mode} className={value.selling_mode === mode ? "is-active" : ""} onClick={() => update({ selling_mode: mode, ...(mode === "amount" && value.allowed_selling_units?.includes("g") ? { selected_unit: "g" } : {}) })}>{label}</button>)}</div>}
        <button type="button" className="pos-icon-button" aria-label="Cancel item entry" title="Cancel item entry (Esc)" onClick={onCancel}><X size={16} /></button></div></div>
    <div className="pos-entry-fields"><div><label htmlFor="pos-entry-quantity">{byAmount ? "Customer amount (PKR)" : "Quantity"}</label>
      <input ref={inputRef} id="pos-entry-quantity" type="number" min={byAmount ? "0.01" : "0.000000001"} step={byAmount ? "0.01" : "any"} value={byAmount ? value.requested_amount || "" : value.quantity}
        onChange={event => update({ [byAmount ? "requested_amount" : "quantity"]: event.target.value })} /></div>
      <div><label htmlFor="pos-entry-unit">{byAmount ? "Weight unit" : "Unit"}</label><select id="pos-entry-unit" value={value.selected_unit} onChange={event => update({ selected_unit: event.target.value })}>
        {(value.allowed_selling_units || [value.unit]).map(unit => <option key={unit}>{unit}</option>)}</select></div>
      <div><label htmlFor="pos-entry-rate">Selling rate (PKR)</label><div className="pos-rate-input"><input id="pos-entry-rate" type="number" min="0.00000001" step="any" value={value.unit_price} onChange={event => update({ unit_price: event.target.value })} />
        <select aria-label="Rate per unit" value={value.pricing_unit} onChange={event => update({ pricing_unit: event.target.value })}>{(weight ? ["kg", "g", "mg"] : [value.unit]).map(unit => <option key={unit} value={unit}>/ {unit}</option>)}</select></div></div>
      {weight && <div><label htmlFor="pos-entry-measured">Actual weight ({value.selected_unit}) <span className="font-normal normal-case text-slate-400">optional</span></label>
        <input id="pos-entry-measured" type="number" min="0.000000001" step="any" placeholder={formatInputDecimal(calculation.actual_measured_quantity)} value={value.actual_measured_quantity ?? ""} onChange={event => onChange({ actual_measured_quantity: event.target.value })} /></div>}</div>
    {byAmount && <div className="pos-quick-amounts"><span>Quick amount</span>{[100, 200, 300, 500, 1000].map(amount => <button key={amount} type="button" onClick={() => update({ requested_amount: String(amount) })}>{amount.toLocaleString()}</button>)}
      <span className="pos-target">Target: {stockDisplay(calculation.target_base_quantity, value.unit)}</span></div>}
    <div className="pos-entry-bottom"><div className="min-w-0" aria-live="polite">{error ? <p role="alert" className="text-xs font-medium text-rose-700">{error}</p> :
      <p className="truncate text-xs text-slate-500">Deliver <strong className="text-slate-800">{stockDisplay(calculation.base_quantity, value.unit)}</strong>{byAmount && <> / Requested {formatCurrency(value.requested_amount)}</>}
        <span className="pos-precision"> / Precision {stockDisplay(value.weight_precision, value.unit)}</span></p>}</div>
      <div className="flex shrink-0 items-center gap-4"><div className="text-right"><span className="block text-[10px] uppercase tracking-wider text-slate-500">Line total</span><strong className="text-lg tabular-nums text-slate-950">{formatCurrency(calculation.line_total)}</strong></div>
        <button type="submit" className="pos-add-button" disabled={Boolean(error)}>{editing ? <Check size={16} /> : <ArrowRight size={16} />}{editing ? "Update line" : "Add to bill"}<kbd>↵</kbd></button></div></div>
  </form>;
}

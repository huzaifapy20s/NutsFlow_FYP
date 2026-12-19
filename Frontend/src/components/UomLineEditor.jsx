import { calculateLine, stockDisplay, exceedsQuantity, sumMoney } from "../utils/uom";
import { formatCurrency, formatInputDecimal } from "../utils/formatters";

export default function UomLineEditor({ item, value, onChange, reserved = "0", showStock = true, autoFocus = false }) {
  const weight = (item.base_unit || item.unit) === "g";
  const calculated = calculateLine(item, value);
  const selected = value.selected_unit || item.default_selling_unit;
  const amount = value.selling_mode === "amount";
  const stockError = showStock && exceedsQuantity(sumMoney([String(reserved), calculated.base_quantity]), item.stock_quantity) ? "Insufficient available stock, including other cart lines." : null;
  const change = (patch) => onChange({ ...patch });
  return <div className="space-y-3">
    {weight && <div><label className="label">Selling mode</label>
      <select value={value.selling_mode || "weight"} onChange={e => change({ selling_mode: e.target.value, actual_measured_quantity: "", ...(e.target.value === "amount" && item.allowed_selling_units?.includes("g") ? { selected_unit: "g" } : {}) })}>
        <option value="weight">By Weight</option><option value="amount">By Amount</option>
      </select></div>}
    {amount ? <div><label className="label">Requested amount (PKR)</label>
      <input autoFocus={autoFocus} aria-label="Requested amount" type="number" min="0.01" step="0.01" value={value.requested_amount || ""}
        onChange={e => change({ requested_amount: e.target.value, actual_measured_quantity: "" })} />
      <div className="mt-2 flex flex-wrap gap-1">{[100, 200, 300, 500, 1000].map(n =>
        <button key={n} type="button" className="rounded-lg border border-slate-200 bg-white px-2 py-1 text-xs"
          onClick={() => change({ requested_amount: String(n), actual_measured_quantity: "" })}>PKR {n.toLocaleString()}</button>)}</div>
    </div> : <div><label className="label">Quantity</label>
      <input autoFocus={autoFocus} aria-label="Quantity" type="number" min="0.000000001" step="any" value={value.quantity}
        onChange={e => change({ quantity: e.target.value, actual_measured_quantity: "" })} /></div>}
    <div className="grid grid-cols-2 gap-2">
      <div><label className="label">{amount ? "Weight display unit" : "Quantity unit"}</label>
        <select aria-label="Quantity unit" value={selected} onChange={e => change({ selected_unit: e.target.value, actual_measured_quantity: "" })}>
          {(item.allowed_selling_units || [item.unit]).map(u => <option key={u}>{u}</option>)}
        </select></div>
      <div><label className="label">Rate (PKR)</label><input aria-label="Selling rate" type="number" min="0.00000001" step="any"
        value={value.unit_price} onChange={e => change({ unit_price: e.target.value, actual_measured_quantity: "" })} /></div>
      <div><label className="label">Price per</label><select aria-label="Pricing unit" value={value.pricing_unit || item.sale_pricing_unit}
        onChange={e => change({ pricing_unit: e.target.value, actual_measured_quantity: "" })}>
        {(weight ? ["kg", "g", "mg"] : [item.unit]).map(u => <option key={u}>{u}</option>)}</select></div>
      {weight && <div><label className="label">Actual measured ({selected})</label>
        <input aria-label="Actual measured weight" type="number" min="0.000000001" step="any" placeholder={formatInputDecimal(calculated.actual_measured_quantity)}
          value={value.actual_measured_quantity ?? ""} onChange={e => change({ actual_measured_quantity: e.target.value })} /></div>}
    </div>
    {amount && <p className="text-sm text-slate-600">Target: {stockDisplay(calculated.target_base_quantity, item.unit)}. Requested: {formatCurrency(value.requested_amount)}.</p>}
    <p className="text-sm font-semibold">Deliver: {stockDisplay(calculated.base_quantity, item.unit)} · Final: {formatCurrency(calculated.line_total)}</p>
    {weight && <p className="text-xs text-slate-500">Weighing increment: {stockDisplay(item.weight_precision, item.unit)}. Final amount follows measured weight.</p>}
    {(calculated.error || stockError) && <p role="alert" className="text-sm text-rose-700">{calculated.error || stockError}</p>}
  </div>;
}

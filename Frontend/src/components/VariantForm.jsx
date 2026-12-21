import { useEffect, useState } from "react";
import { useDispatch, useSelector } from "react-redux";
import axiosClient from "../api/axiosClient";
import { fetchCatalog } from "../features/catalog/catalogSlice";
import { createItem, updateItem } from "../features/items/itemsSlice";
import { convertQuantity, convertRate, pricingEstimate } from "../utils/uom";
import { formatInputDecimal, formatRate } from "../utils/formatters";
import { averageCostDisplay } from "../utils/presentation";
import CatalogRecordEditor from "./CatalogRecordEditor";
import ModalFrame from "./common/ModalFrame";
import useServerList from "../hooks/useServerList";
import Pagination from "./common/Pagination";
import ListFeedback from "./common/ListFeedback";

const DEFAULT = { category_id: "", parent_product_id: "", variety_id: "", grade_id: "", origin: "", size: "", processing: "", form: "", description: "",
  unit: "g", stock_unit: "kg", default_purchase_unit: "kg", default_selling_unit: "kg", allowed_purchase_units: ["kg", "g", "mg"], allowed_selling_units: ["kg", "g", "mg"],
  sale_pricing_unit: "kg", purchase_pricing_unit: "kg", sale_price: "0", purchase_price: "0", stock_quantity: "0", low_stock_threshold: "0", average_cost: "0", weight_precision: "0.001", is_active: true };

export default function VariantForm({ item, allowOpeningStock = true, onSaved, onCancel, onUseExisting }) {
  const dispatch = useDispatch();
  const catalog = useSelector(state => state.catalog);
  const [draft, setDraft] = useState(() => {
    const result = { ...DEFAULT, ...item, stock_unit: item?.unit || "kg" };
    for (const name of ["sale_price", "purchase_price", "stock_quantity", "low_stock_threshold", "average_cost", "weight_precision"]) result[name] = formatInputDecimal(result[name]);
    return result;
  });
  const [preview, setPreview] = useState(null);
  const [error, setError] = useState("");
  const [previewError, setPreviewError] = useState("");
  const [saving, setSaving] = useState(false);
  const [quick, setQuick] = useState(null);
  const [opening, setOpening] = useState(false);
  const [openingCost, setOpeningCost] = useState("");
  const [stockTouched, setStockTouched] = useState(false);
  const [correction, setCorrection] = useState({ sku: "", reason: "" });
  const [showSkuHistory, setShowSkuHistory] = useState(false);
  const historyList = useServerList(item ? `/api/items/${item.id}/sku-history` : null, {}, { enabled: Boolean(item && showSkuHistory) });
  const [currentSku, setCurrentSku] = useState(item?.sku || "");
  const admin = useSelector(state => state.auth.user?.role) === "admin";
  useEffect(() => { dispatch(fetchCatalog()); }, [dispatch]);
  const { parent_product_id, variety_id, grade_id, origin, size, processing, form } = draft;
  useEffect(() => {
    if (!parent_product_id) return;
    const controller = new AbortController();
    const timer = setTimeout(async () => {
      try {
        const response = await axiosClient.post("/api/items/sku-preview", { parent_product_id, variety_id, grade_id, origin, size, processing, form }, { signal: controller.signal });
        setPreview(response.data.data); setPreviewError("");
      } catch (failure) { if (failure.code !== "ERR_CANCELED") { setPreview(null); setPreviewError(failure.response?.data?.message || "Unable to preview SKU."); } }
    }, 200);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [parent_product_id, variety_id, grade_id, origin, size, processing, form]);
  const change = (name, value) => {
    setDraft(current => {
      const next = { ...current, [name]: value };
      if (name === "category_id") { next.parent_product_id = ""; next.variety_id = ""; }
      if (name === "parent_product_id") next.variety_id = "";
      if (name === "stock_unit") for (const field of ["stock_quantity", "low_stock_threshold"]) next[field] = convertQuantity(current[field], current.stock_unit, value, current.unit);
      if (name === "unit") {
        const weight = value === "g", unit = weight ? "kg" : value;
        Object.assign(next, { stock_unit: unit, default_purchase_unit: unit, default_selling_unit: unit,
          allowed_purchase_units: weight ? ["kg", "g", "mg"] : [value], allowed_selling_units: weight ? ["kg", "g", "mg"] : [value],
          sale_pricing_unit: unit, purchase_pricing_unit: unit, weight_precision: weight ? "0.001" : "1" });
      }
      return next;
    });
    if (name === "category_id" || name === "parent_product_id") setPreview(null);
    if (name === "stock_quantity") setStockTouched(true);
    setError("");
  };
  const duplicate = preview?.duplicate && preview.duplicate.id !== item?.id ? preview.duplicate : null;
  const units = draft.unit === "g" ? ["kg", "g", "mg"] : [draft.unit];
  const currentProfit = item?.cost_available ? pricingEstimate(draft.sale_price, item.average_cost, draft.sale_pricing_unit, item.unit, item.unit).profit : null;
  const options = (records, selected) => records.filter(row => row.is_active || row.id === Number(selected));
  const quickSaved = record => {
    const field = { categories: "category_id", products: "parent_product_id", varieties: "variety_id", grades: "grade_id" }[quick];
    if (quick === "products") {
      setDraft(current => ({ ...current, category_id: String(record.category_id), parent_product_id: String(record.id), variety_id: "" }));
      setPreview(null);
    } else if (quick === "varieties") {
      const parent = catalog.products.find(row => row.id === Number(record.parent_product_id));
      setDraft(current => ({ ...current, ...(parent ? { category_id: String(parent.category_id) } : {}), parent_product_id: String(record.parent_product_id), variety_id: String(record.id) }));
      setPreview(null);
    } else change(field, String(record.id));
    setQuick(null);
  };
  const submit = async event => {
    event.preventDefault();
    if (duplicate || quick) return;
    setSaving(true); setError("");
    try {
      const payload = { ...draft };
      delete payload.sku;
      if (item) {
        delete payload.average_cost;
        if (!stockTouched) delete payload.stock_quantity;
      }
      if (!item) {
        payload.stock_quantity = allowOpeningStock && opening ? draft.stock_quantity : "0";
        payload.average_cost = allowOpeningStock && opening ? convertRate(openingCost || draft.purchase_price, draft.purchase_pricing_unit, draft.unit, draft.unit) : "0";
        if (Number(payload.stock_quantity) > 0 && Number(payload.average_cost) <= 0) throw new Error("Enter the actual opening-stock cost for inventory valuation.");
      }
      const saved = item ? await dispatch(updateItem({ id: item.id, draft: payload })).unwrap() : await dispatch(createItem(payload)).unwrap();
      onSaved(saved);
    } catch (failure) { setError(failure.message || String(failure)); } finally { setSaving(false); }
  };
  const selectExisting = async () => {
    try { const response = await axiosClient.get(`/api/items/${duplicate.id}`); (onUseExisting || onSaved)(response.data.data); }
    catch { setError("Unable to load the existing variant."); }
  };
  const correctSku = async () => {
    setSaving(true); setError("");
    try {
      const response = await axiosClient.post(`/api/items/${item.id}/sku-correction`, correction);
      setCurrentSku(response.data.data.sku);
      setShowSkuHistory(true);
      setCorrection({ sku: "", reason: "" });
    } catch (failure) { setError(failure.response?.data?.message || "Unable to correct SKU."); } finally { setSaving(false); }
  };
  const dropdown = (name, label, rows, quickKind, optional = false) => <div>
    <div className="mb-1 flex items-center justify-between"><label className="label mb-0" htmlFor={`variant-${name}`}>{label}</label>
      {admin && <button type="button" className="text-xs font-semibold text-amber-700" onClick={() => setQuick(quickKind)}>+ New</button>}</div>
    <select id={`variant-${name}`} required={!optional} value={draft[name] || ""} onChange={event => change(name, event.target.value)}>
      <option value="">{optional ? "Unspecified" : `Choose ${label.toLowerCase()}`}</option>{options(rows, draft[name]).map(row => <option key={row.id} value={row.id}>{row.name}{!row.is_active ? " (inactive)" : ""}</option>)}</select></div>;
  return <form onSubmit={submit} className="space-y-5">
    {(error || catalog.error) && <p role="alert" className="rounded-xl border border-rose-200 bg-rose-50 p-3 text-sm text-rose-700">{error || catalog.error}</p>}
    <fieldset className="space-y-3"><legend className="mb-3 text-sm font-bold text-slate-900">Product information</legend><div className="grid gap-3 sm:grid-cols-2">
      {dropdown("category_id", "Category", catalog.categories, "categories")}
      {dropdown("parent_product_id", "Parent product", catalog.products.filter(row => row.category_id === Number(draft.category_id)), "products")}
      {dropdown("variety_id", "Variety", catalog.varieties.filter(row => row.parent_product_id === Number(draft.parent_product_id)), "varieties", true)}
      {dropdown("grade_id", "Quality / grade", catalog.grades, "grades", true)}
      <label className="text-xs font-semibold text-slate-500">Display name<input aria-label="Generated display name" readOnly value={preview?.item_name || item?.item_name || "Choose product attributes"} /></label>
      <label className="text-xs font-semibold text-slate-500">{item ? "Stable SKU" : "SKU preview"}<input aria-label="Generated SKU" readOnly value={item ? currentSku : preview?.sku || "Generated after selection"} /></label>
    </div>
    {previewError && <p className="text-sm text-rose-700">{previewError}</p>}
    {duplicate && <div className="rounded-xl border border-amber-200 bg-amber-50 p-3 text-sm text-amber-800"><p>Equivalent variant: <strong>{duplicate.item_name}</strong> ({duplicate.sku}){!duplicate.is_active && " — inactive; reactivate it in inventory."}</p>
      {duplicate.is_active && <button type="button" className="mt-2 font-semibold underline" onClick={selectExisting}>Use existing variant</button>}</div>}
    {quick && <ModalFrame label={`New ${({ categories: "category", products: "parent product", varieties: "variety", grades: "quality / grade" })[quick]}`} onClose={() => setQuick(null)}>
      <div className="w-full rounded-xl border border-slate-200 bg-white p-3 shadow-xl" style={{ maxWidth: "min(480px, calc(100vw - 24px))" }}>
        <CatalogRecordEditor key={quick} kind={quick} record={{ category_id: draft.category_id, parent_product_id: draft.parent_product_id }} onSaved={quickSaved} onCancel={() => setQuick(null)} />
      </div>
    </ModalFrame>}
    <details className="rounded-xl border border-slate-200 p-3"><summary className="cursor-pointer text-xs font-semibold text-slate-600">Optional distinguishing attributes</summary><div className="mt-3 grid gap-3 sm:grid-cols-2">
      {[['origin', 'Origin'], ['size', 'Size'], ['processing', 'Processing'], ['form', 'Form']].map(([name, label]) => <label key={name} className="text-xs text-slate-500">{label}<input value={draft[name] || ""} maxLength={80} onChange={event => change(name, event.target.value)} /></label>)}
      <label className="text-xs text-slate-500 sm:col-span-2">Description<textarea rows={2} value={draft.description || ""} onChange={event => change("description", event.target.value)} /></label></div></details>
    </fieldset>
    <fieldset className="rounded-xl border border-slate-200 p-4"><legend className="px-2 text-sm font-bold">Pricing</legend><div className="grid gap-3 sm:grid-cols-2">
      {[['purchase_price', 'Purchase Price', 'purchase_pricing_unit'], ['sale_price', 'Sale Price', 'sale_pricing_unit']].map(([name, label, unitField]) => <div key={name}><label className="label" htmlFor={`variant-${name}`}>{label}</label><div className="flex gap-2"><input id={`variant-${name}`} required type="number" min="0" step="any" value={draft[name]} onChange={event => change(name, event.target.value)} /><select aria-label={`${label} unit`} className="max-w-24" value={draft[unitField]} onChange={event => change(unitField, event.target.value)}>{units.map(unit => <option key={unit} value={unit}>/ {unit}</option>)}</select></div></div>)}
    </div><p className="mt-3 text-xs text-slate-500">Reference purchase price is for estimates. Actual WAC comes from purchases: <strong>{item?.cost_available ? averageCostDisplay(item) : "Not available"}</strong>.</p>
{currentProfit != null && Number(currentProfit) <= 0 && <p className={`mt-2 text-xs ${Number(currentProfit) < 0 ? "text-rose-700" : "text-amber-700"}`}>{Number(currentProfit) < 0 ? `Selling price is below your average stock cost. Estimated loss: ${formatRate(currentProfit.replace("-", ""), draft.sale_pricing_unit)}.` : "No gross profit at this selling price."}</p>}
</fieldset>
    <fieldset className="rounded-xl border border-slate-200 p-4"><legend className="px-2 text-sm font-bold">Units and weighing</legend><div className="grid gap-3 sm:grid-cols-2">
      <label className="text-xs text-slate-500">Base inventory unit<input aria-label="Base inventory unit" list="variant-base-units" value={draft.unit} disabled={Boolean(item)} onChange={event => change("unit", event.target.value)} required /><datalist id="variant-base-units"><option value="g" /><option value="pcs" /><option value="box" /></datalist></label>
      <label className="text-xs text-slate-500">Weighing increment ({draft.unit})<input type="number" min="0.000001" step="any" value={draft.weight_precision} onChange={event => change("weight_precision", event.target.value)} required /></label>
      {[['default_purchase_unit', 'Default purchase unit'], ['default_selling_unit', 'Default selling unit']].map(([name, label]) => <label key={name} className="text-xs text-slate-500">{label}<select value={draft[name]} onChange={event => change(name, event.target.value)}>{units.map(unit => <option key={unit}>{unit}</option>)}</select></label>)}
      {[['allowed_purchase_units', 'Allowed purchase units'], ['allowed_selling_units', 'Allowed selling units']].map(([name, label]) => <div key={name}><span className="label">{label}</span><div className="flex gap-4">{units.map(unit => <label key={unit} className="flex items-center gap-1 text-xs text-slate-600"><input type="checkbox" className="w-auto" checked={draft[name]?.includes(unit)} onChange={event => change(name, event.target.checked ? [...draft[name], unit] : draft[name].filter(value => value !== unit))} />{unit}</label>)}</div></div>)}
    </div></fieldset>
    <fieldset className="rounded-xl border border-slate-200 p-4"><legend className="px-2 text-sm font-bold">Inventory</legend><div className="grid gap-3 sm:grid-cols-2">
      <label className="text-xs text-slate-500">Low-stock threshold<input type="number" min="0" step="any" value={draft.low_stock_threshold} onChange={event => change("low_stock_threshold", event.target.value)} required /></label>
      <label className="text-xs text-slate-500">Threshold / stock entry unit<select value={draft.stock_unit} onChange={event => change("stock_unit", event.target.value)}>{units.map(unit => <option key={unit}>{unit}</option>)}</select></label>
      <label className="flex items-center gap-2 text-sm text-slate-600"><input type="checkbox" className="w-auto" checked={draft.is_active} onChange={event => change("is_active", event.target.checked)} />Active variant</label>
      {item && <label className="text-xs text-slate-500">Stock quantity ({draft.stock_unit})<input type="number" min="0" step="any" value={draft.stock_quantity} onChange={event => change("stock_quantity", event.target.value)} /></label>}
    </div>{!item && allowOpeningStock && <label className="mt-3 flex items-center gap-2 text-sm text-slate-600"><input type="checkbox" className="w-auto" checked={opening} onChange={event => setOpening(event.target.checked)} />Record opening stock with inventory accounting</label>}
      {!item && allowOpeningStock && opening && <div className="mt-3 grid gap-3 sm:grid-cols-2"><label className="text-xs text-slate-500">Opening quantity ({draft.stock_unit})<input type="number" min="0.000000001" step="any" required value={draft.stock_quantity} onChange={event => change("stock_quantity", event.target.value)} /></label><label className="text-xs text-slate-500">Actual opening cost per {draft.purchase_pricing_unit}<input type="number" min="0.00000001" step="any" required value={openingCost} placeholder={draft.purchase_price} onChange={event => setOpeningCost(event.target.value)} /></label></div>}
      {!item && <p className="mt-3 text-xs text-slate-500">{allowOpeningStock ? "A new variant starts with zero stock unless opening stock is explicitly recorded." : "Creating this variant adds no stock. Stock is added when the purchase is finalized."}</p>}</fieldset>
    {item && admin && <details className="rounded-xl border border-slate-200 p-4"><summary className="cursor-pointer text-xs font-semibold text-slate-600">Administrator SKU correction and audit history</summary><p className="mt-2 text-xs text-slate-500">Existing invoice SKUs remain unchanged. Old SKUs remain searchable aliases.</p><div className="mt-3 grid gap-3 sm:grid-cols-2"><input aria-label="Corrected SKU" placeholder="Corrected SKU" value={correction.sku} onChange={event => setCorrection(current => ({ ...current, sku: event.target.value }))} /><input aria-label="SKU correction reason" placeholder="Reason required" maxLength={500} value={correction.reason} onChange={event => setCorrection(current => ({ ...current, reason: event.target.value }))} /></div><div className="mt-3 flex gap-2"><button type="button" className="secondary-btn" disabled={saving || !correction.sku || !correction.reason} onClick={correctSku}>Correct SKU</button><button type="button" className="secondary-btn" onClick={() => setShowSkuHistory(true)}>View audit history</button></div>{historyList.rows.map((row, index) => <p key={index} className="mt-2 text-xs text-slate-500">{row.old_sku} → {row.new_sku}: {row.reason}</p>)}{showSkuHistory && <><ListFeedback list={historyList} /><Pagination pagination={historyList.pagination} onPageChange={historyList.setPage} loading={historyList.loading} label="SKU audit" /></>}</details>}
    <div className="flex justify-end gap-2 border-t border-slate-200 pt-4"><button type="button" className="secondary-btn" onClick={onCancel}>Cancel</button><button className="primary-btn" type="submit" disabled={saving || Boolean(duplicate) || Boolean(quick) || !draft.parent_product_id || Boolean(previewError)}>{saving ? "Saving..." : item ? "Update variant" : "Create variant"}</button></div>
  </form>;
}

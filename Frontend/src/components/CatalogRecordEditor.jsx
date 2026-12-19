import { useEffect, useState } from "react";
import { useDispatch, useSelector } from "react-redux";
import { fetchCatalog, saveCatalogRecord } from "../features/catalog/catalogSlice";

export default function CatalogRecordEditor({ kind, record = {}, onSaved, onCancel }) {
  const dispatch = useDispatch();
  const catalog = useSelector(state => state.catalog);
  useEffect(() => { dispatch(fetchCatalog()); }, [dispatch]);
  const [draft, setDraft] = useState({ name: "", code: "", category_id: "", parent_product_id: "", description: "", is_active: true, ...record });
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const field = (name, value) => setDraft(current => ({ ...current, [name]: value }));
  const save = async () => {
    setSaving(true); setError("");
    try {
      const payload = { ...draft }; if (!payload.code) delete payload.code;
      const saved = await dispatch(saveCatalogRecord({ kind, id: record.id, payload })).unwrap();
      onSaved(saved);
    } catch (message) { setError(String(message)); } finally { setSaving(false); }
  };
  return <div className="space-y-3 rounded-xl border border-amber-200 bg-amber-50/40 p-4" onKeyDown={event => {
    if (event.key === "Enter" && event.target.tagName !== "TEXTAREA") { event.preventDefault(); save(); }
  }}>
    <p className="text-sm font-semibold text-slate-900">{record.id ? "Edit" : "New"} {({ categories: "category", products: "parent product", varieties: "variety", grades: "quality grade" })[kind]}</p>
    <div className="grid gap-3 sm:grid-cols-2">
      <label className="text-xs font-semibold text-slate-600">Name<input aria-label="Catalog name" value={draft.name} onChange={event => field("name", event.target.value)} maxLength={kind === "categories" || kind === "products" ? 150 : 100} /></label>
      {kind !== "categories" && <label className="text-xs font-semibold text-slate-600">Code<input aria-label="Catalog code" value={draft.code} onChange={event => field("code", event.target.value)} maxLength={20} placeholder="e.g. ALM, W320, PRM" /></label>}
      {kind === "products" && <label className="text-xs font-semibold text-slate-600">Category<select aria-label="Catalog category" value={draft.category_id} onChange={event => field("category_id", event.target.value)}><option value="">Choose category</option>{catalog.categories.filter(row => row.is_active || row.id === Number(draft.category_id)).map(row => <option key={row.id} value={row.id}>{row.name}</option>)}</select></label>}
      {kind === "varieties" && <label className="text-xs font-semibold text-slate-600">Parent product<select aria-label="Catalog parent product" value={draft.parent_product_id} onChange={event => field("parent_product_id", event.target.value)}><option value="">Choose parent product</option>{catalog.products.filter(row => row.is_active || row.id === Number(draft.parent_product_id)).map(row => <option key={row.id} value={row.id}>{row.name}</option>)}</select></label>}
      {kind === "products" && <label className="text-xs font-semibold text-slate-600">Description<input value={draft.description || ""} onChange={event => field("description", event.target.value)} /></label>}
    </div>
    <label className="flex items-center gap-2 text-xs text-slate-600"><input type="checkbox" className="w-auto" checked={draft.is_active} onChange={event => field("is_active", event.target.checked)} />Active</label>
    {error && <p role="alert" className="text-sm text-rose-700">{error}</p>}
    <div className="flex justify-end gap-2"><button type="button" className="secondary-btn" onClick={onCancel}>Cancel</button><button type="button" className="primary-btn" disabled={saving} onClick={save}>{saving ? "Saving..." : "Save catalog record"}</button></div>
    {kind !== "categories" && <p className="text-xs text-slate-500">Codes are normalized to uppercase letters and numbers. Changing a code affects future SKUs; existing SKUs stay unchanged.</p>}
  </div>;
}

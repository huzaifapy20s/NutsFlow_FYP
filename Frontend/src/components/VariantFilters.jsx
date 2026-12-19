import { useEffect, useRef } from "react";
import { useDispatch, useSelector } from "react-redux";
import { fetchCatalog } from "../features/catalog/catalogSlice";

export default function VariantFilters({ value, onChange, inventory = false }) {
  const dispatch = useDispatch();
  const initialStatus = useRef(value.status || "active").current;
  const catalog = useSelector(state => state.catalog);
  useEffect(() => { dispatch(fetchCatalog()); }, [dispatch]);
  const options = [
    ['category_id', 'All categories', catalog.categories],
    ['parent_product_id', 'All parent products', catalog.products.filter(row => !value.category_id || row.category_id === Number(value.category_id))],
    ['variety_id', 'All varieties', catalog.varieties.filter(row => !value.parent_product_id || row.parent_product_id === Number(value.parent_product_id))],
    ['grade_id', 'All grades', catalog.grades],
  ];
  const change = (name, next) => {
    const patch = { ...value, [name]: next };
    if (name === "category_id") { patch.parent_product_id = ""; patch.variety_id = ""; }
    if (name === "parent_product_id") patch.variety_id = "";
    onChange(patch);
  };
  const activeCount = ['variety_id', 'grade_id', 'stock_status'].filter(name => value[name]).length + (inventory && value.status && value.status !== initialStatus ? 1 : 0);
  const anyFilters = options.some(([name]) => value[name]) || activeCount > 0;
  const select = ([name, label, rows]) => <select key={name} aria-label={label} value={value[name] || ""} onChange={event => change(name, event.target.value)}><option value="">{label}</option>{rows.map(row => <option key={row.id} value={row.id}>{row.name}{!row.is_active ? " (inactive)" : ""}</option>)}</select>;
  return <div className="variant-filters"><div className="filter-primary">
    {options.slice(0,2).map(select)}
    <details className="more-filters"><summary>More filters{activeCount > 0 ? ` (${activeCount})` : ""}</summary><div className="filter-options">
      {options.slice(2).map(select)}
      {inventory && <><select aria-label="Stock status" value={value.stock_status || ""} onChange={event => change("stock_status", event.target.value)}><option value="">All stock statuses</option><option value="available">In stock</option><option value="low">Low stock</option><option value="out">Out of stock</option></select>
        <select aria-label="Variant status" value={value.status || "active"} onChange={event => change("status", event.target.value)}><option value="active">Active variants</option><option value="all">All variants</option><option value="inactive">Inactive / unavailable variants</option></select></>}
    </div></details>
    {anyFilters && <button type="button" className="clear-filters" onClick={() => onChange({ ...value, category_id: "", parent_product_id: "", variety_id: "", grade_id: "", stock_status: "", ...(inventory ? { status: initialStatus } : {}) })}>Clear filters</button>}
  </div></div>;
}

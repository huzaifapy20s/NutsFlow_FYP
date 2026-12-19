import { useState } from "react";
import { variantSearchText } from "../utils/catalog";
import { formatRate } from "../utils/formatters";

export default function VariantPicker({ items, value, onChange, onCreate, label = "Search product variant" }) {
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const selected = items.find(item => String(item.id) === String(value));
  const matches = items.filter(item => item.is_sellable !== false && variantSearchText(item).includes(query.toLowerCase().trim())).slice(0, 8);
  const choose = item => { onChange(item); setOpen(false); setQuery(""); };
  return <div onBlur={event => { if (!event.currentTarget.contains(event.relatedTarget)) setOpen(false); }}>
    <input aria-label={label} role="combobox" aria-expanded={open} aria-autocomplete="list" autoComplete="off"
      placeholder="Search product, variety, grade or SKU" value={open ? query : selected ? `${selected.item_name} · ${selected.sku}` : ""}
      onFocus={() => { setOpen(true); setQuery(""); setActive(0); }} onChange={event => { setQuery(event.target.value); setOpen(true); setActive(0); }}
      onKeyDown={event => {
        if (event.key === "Escape") { event.preventDefault(); setOpen(false); }
        if (event.key === "ArrowDown" || event.key === "ArrowUp") { event.preventDefault(); setActive(index => matches.length ? (index + (event.key === "ArrowDown" ? 1 : -1) + matches.length) % matches.length : 0); }
        if (event.key === "Enter") { event.preventDefault(); if (matches[active]) choose(matches[active]); }
      }} />
    {open && <div className="mt-1 max-h-48 overflow-y-auto rounded-xl border border-slate-200 bg-white shadow-sm" role="listbox">{matches.map((item, index) => <button key={item.id} type="button" role="option" aria-selected={active === index} onMouseDown={event => event.preventDefault()} onClick={() => choose(item)} className={`block w-full border-b border-slate-100 p-2 text-left ${active === index ? 'bg-amber-50' : 'hover:bg-slate-50'}`}><span className="block text-xs font-semibold">{item.item_name}</span><span className="mt-1 block text-[10px] text-slate-500">{item.sku} · {formatRate(item.sale_price, item.sale_pricing_unit)}</span></button>)}{!matches.length && <p className="p-3 text-xs text-slate-500">No matching variant.</p>}{onCreate && <button type="button" className="w-full p-2 text-left text-xs font-semibold text-amber-700" onClick={() => { setOpen(false); onCreate(); }}>+ Create new variant</button>}</div>}
    {!open && selected && <p className="mt-1 text-[10px] text-slate-400">{selected.variety_name || 'Unspecified variety'} · {selected.grade_name || 'Unspecified grade'}</p>}
    {onCreate && !open && <button type="button" className="mt-1 text-[10px] font-semibold text-amber-700" onClick={onCreate}>+ Add new item</button>}
  </div>;
}

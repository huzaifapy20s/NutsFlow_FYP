import { createPortal } from "react-dom";
import { useState, useRef, useLayoutEffect } from "react";
import { variantSearchText } from "../utils/catalog";
import { formatRate } from "../utils/formatters";

export default function VariantPicker({ items, value, onChange, onCreate, overlay = false, purchase = false, label = "Search product variant" }) {
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const anchor = useRef(null);
  const [portalTarget, setPortalTarget] = useState(null);
  const [position, setPosition] = useState(null);
  useLayoutEffect(() => {
    if (!overlay || !open) return;
    const place = () => {
      const rect = anchor.current.getBoundingClientRect();
      const below = window.innerHeight - rect.bottom - 12;
      const above = rect.top - 12;
      const up = below < 180 && above > below;
      setPosition({ position: "fixed", left: rect.left, width: rect.width,
        maxHeight: Math.min(280, Math.max(80, up ? above : below)),
        ...(up ? { bottom: window.innerHeight - rect.top + 4 } : { top: rect.bottom + 4 }), zIndex: 90 });
    };
    place();
    window.addEventListener("resize", place);
    window.addEventListener("scroll", place, true);
    return () => { window.removeEventListener("resize", place); window.removeEventListener("scroll", place, true); };
  }, [overlay, open]);
  const selected = items.find(item => String(item.id) === String(value));
  const matches = items.filter(item => item.is_sellable !== false && variantSearchText(item).includes(query.toLowerCase().trim())).slice(0, 8);
  const choose = item => { onChange(item); setOpen(false); setQuery(""); };
  const results = <div style={overlay ? position : undefined} className={`${overlay ? "purchase-search-results" : "mt-1"} max-h-48 overflow-y-auto rounded-xl border border-slate-200 bg-white shadow-sm`} role="listbox">{matches.map((item, index) => <button key={item.id} type="button" role="option" aria-selected={active === index} onMouseDown={event => event.preventDefault()} onClick={() => choose(item)} className={`block w-full border-b border-slate-100 p-2 text-left ${active === index ? 'bg-amber-50' : 'hover:bg-slate-50'}`}><span className="block text-xs font-semibold">{item.item_name}</span><span className="mt-1 block text-[10px] text-slate-500">{item.sku} · {formatRate(purchase ? item.purchase_price : item.sale_price, purchase ? item.purchase_pricing_unit : item.sale_pricing_unit)}</span></button>)}{!matches.length && <p className="p-3 text-xs text-slate-500">No matching variant.</p>}{onCreate && <button type="button" className="w-full p-2 text-left text-xs font-semibold text-amber-700" onMouseDown={event => event.preventDefault()} onClick={() => { setOpen(false); onCreate(); }}>+ Create new variant</button>}</div>;
  return <div onBlur={event => { if (!event.currentTarget.contains(event.relatedTarget)) setOpen(false); }}>
    <input ref={anchor} aria-label={label} role="combobox" aria-expanded={open} aria-autocomplete="list" autoComplete="off"
      placeholder="Search product, variety, grade or SKU" value={open ? query : selected ? `${selected.item_name} · ${selected.sku}` : ""}
      onClick={() => { if (overlay && !open) { setOpen(true); setQuery(""); setActive(0); } }}
      onFocus={event => { if (overlay) setPortalTarget(event.currentTarget.closest('[role="dialog"]') || document.body); setOpen(true); setQuery(""); setActive(0); }} onChange={event => { setQuery(event.target.value); setOpen(true); setActive(0); }}
      onKeyDown={event => {
        if (event.key === "Escape") { event.preventDefault(); setOpen(false); }
        if (event.key === "ArrowDown" || event.key === "ArrowUp") { event.preventDefault(); setActive(index => matches.length ? (index + (event.key === "ArrowDown" ? 1 : -1) + matches.length) % matches.length : 0); }
        if (event.key === "Enter") { event.preventDefault(); if (matches[active]) choose(matches[active]); }
      }} />
    {open && (overlay ? position && portalTarget && createPortal(results, portalTarget) : results)}
    {!overlay && !open && selected && <p className="mt-1 text-[10px] text-slate-400">{selected.variety_name || 'Unspecified variety'} · {selected.grade_name || 'Unspecified grade'}</p>}
    {!overlay && onCreate && !open && <button type="button" className="mt-1 text-[10px] font-semibold text-amber-700" onClick={onCreate}>+ Add new item</button>}
  </div>;
}

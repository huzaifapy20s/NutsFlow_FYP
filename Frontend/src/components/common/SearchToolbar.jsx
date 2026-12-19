import { Search, X } from "lucide-react";
import { useId } from "react";

export default function SearchToolbar({ value = "", onChange, placeholder = "Search records…", count, children, sort, onSort, sortOptions }) {
  const id = useId();
  return <div className="listing-toolbar"><div className="toolbar-search"><label htmlFor={id} className="sr-only">{placeholder}</label><Search size={15} /><input id={id} type="search" className="no-native-search-clear" placeholder={placeholder} value={value} onChange={event => onChange(event.target.value)} />{value && <button type="button" className="search-clear" aria-label="Clear search" onClick={() => onChange("")}><X size={13} /></button>}</div>
    <div className="toolbar-actions">{count !== undefined && <span className="toolbar-count">{count} records</span>}{sortOptions && <select className="toolbar-sort" aria-label="Sort records" value={sort} onChange={event => onSort(event.target.value)}>{sortOptions.map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select>}{children}</div>
  </div>;
}

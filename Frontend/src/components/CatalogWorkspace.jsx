import { useState } from "react";
import { useDispatch, useSelector } from "react-redux";
import { Link } from "react-router-dom";
import { Plus } from "lucide-react";
import useServerList from "../hooks/useServerList";
import { deleteCatalogRecord, saveCatalogRecord } from "../features/catalog/catalogSlice";
import CatalogRecordEditor from "./CatalogRecordEditor";
import ActionMenu from "./ActionMenu";
import CompactPageHeader from "./common/CompactPageHeader";
import SearchToolbar from "./common/SearchToolbar";
import PagedDataTable from "./common/PagedDataTable";

const TABS = [["categories", "Categories"], ["products", "Parent products"], ["varieties", "Varieties"], ["grades", "Quality grades"]];

export default function CatalogWorkspace() {
  const dispatch = useDispatch();
  const admin = useSelector(state => state.auth.user?.role) === "admin";
  const [kind, setKind] = useState("products");
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("");
  const [sort, setSort] = useState("id");
  const [record, setRecord] = useState(null);
  const [active, setActive] = useState(null);
  const [error, setError] = useState("");
  const list = useServerList(`/api/catalog/${kind}`, { search, status, sort_by: sort });
  const act = async action => { try { await dispatch(action).unwrap(); setError(""); list.reload(); } catch (message) { setError(String(message)); } };
  const selectTab = key => { setKind(key); setRecord(null); setSearch(""); setError(""); setActive(null); };
  const columns = [
    { key: "name", title: "Name", width: "32%", render: row => <strong>{row.name}</strong> },
    { key: "code", title: "Code", render: row => row.code || "—" },
    { key: "group", title: "Grouping", render: row => row.category_name || row.parent_product_name || "Reusable" },
    { key: "status", title: "Status", render: row => <span className={`status-badge ${row.is_active ? "status-good" : ""}`}>{row.is_active ? "Active" : "Inactive"}</span> },
    { key: "actions", title: "Actions", width: "120px", render: row => <div className="flex flex-wrap items-center gap-2">{kind === "products" && <Link className="text-[11px] text-amber-800 underline" to={`/items?parent_product_id=${row.id}`}>Variants</Link>}{admin && <ActionMenu open={active === row.id} onClose={() => setActive(null)}><button type="button" className="secondary-btn" aria-label={`Actions for ${row.name}`} onClick={() => setActive(active === row.id ? null : row.id)}>Actions</button><div className="catalog-actions"><button type="button" onClick={() => setRecord(row)}>Edit</button><button type="button" onClick={() => act(saveCatalogRecord({ kind, id: row.id, payload: { ...row, is_active: !row.is_active } }))}>{row.is_active ? "Deactivate" : "Activate"}</button><button type="button" className="text-rose-600" onClick={() => act(deleteCatalogRecord({ kind, id: row.id }))}>Delete unused</button></div></ActionMenu>}</div> },
  ];
  return <div><CompactPageHeader title="Product catalog" subtitle="Categories, parent products, varieties and grades"><Link to="/items" className="secondary-btn">View variants</Link></CompactPageHeader>
    <section className="panel"><div className="tabs" role="tablist" aria-label="Catalog groups" onKeyDown={event => {
      if (!["ArrowLeft", "ArrowRight"].includes(event.key)) return;
      event.preventDefault(); const index = (TABS.findIndex(row => row[0] === kind) + (event.key === "ArrowRight" ? 1 : TABS.length - 1)) % TABS.length;
      selectTab(TABS[index][0]); event.currentTarget.querySelectorAll('[role="tab"]')[index].focus();
    }}>{TABS.map(([key, label]) => <button key={key} type="button" role="tab" id={`catalog-tab-${key}`} aria-controls="catalog-panel" tabIndex={key === kind ? 0 : -1} aria-selected={kind === key} onClick={() => selectTab(key)}>{label}</button>)}</div>
      <div id="catalog-panel" role="tabpanel" aria-labelledby={`catalog-tab-${kind}`}><SearchToolbar value={search} onChange={setSearch} placeholder="Search catalog name or code..." count={list.pagination?.total_records} sort={sort} onSort={setSort} sortOptions={[["id", "Record order"], ["name", "Name A–Z"]]}><select className="toolbar-sort" aria-label="Catalog status" value={status} onChange={event => setStatus(event.target.value)}><option value="">All statuses</option><option value="active">Active</option><option value="inactive">Inactive</option></select>{admin && <button type="button" className="primary-btn" onClick={() => setRecord({})}><Plus size={14} />Add new</button>}</SearchToolbar>
        {error && <p role="alert" className="list-feedback list-error">{error}</p>}
        {record && <div className="p-3"><CatalogRecordEditor key={`${kind}-${record.id || "new"}`} kind={kind} record={record} onSaved={() => { setRecord(null); list.reload(); }} onCancel={() => setRecord(null)} /></div>}
        <PagedDataTable list={list} columns={columns} />
      </div>
    </section>{!admin && <p className="report-note">Catalog configuration is managed by an administrator.</p>}
  </div>;
}

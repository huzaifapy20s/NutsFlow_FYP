import DataTable from "./DataTable";
import ListFeedback from "./ListFeedback";
import Pagination from "./Pagination";

export default function PagedDataTable({ list, columns, emptyText = "No records match these filters.", className = "" }) {
  return <div aria-busy={list.loading}><ListFeedback list={list} />{!list.error && (!list.loading || list.rows.length > 0) && <DataTable columns={columns} rows={list.rows} offset={list.offset} emptyText={emptyText} className={className} />}<Pagination pagination={list.pagination} onPageChange={list.setPage} loading={list.loading} /></div>;
}

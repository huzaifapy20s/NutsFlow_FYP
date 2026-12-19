import { ChevronFirst, ChevronLast, ChevronLeft, ChevronRight } from "lucide-react";

export default function Pagination({ pagination, onPageChange, loading = false, label = "Records" }) {
  if (!pagination) return null;
  const { page = 1, per_page = 10, total_records = 0, total_pages = 0 } = pagination;
  const numbers = [...new Set([1, page - 1, page, page + 1, total_pages])].filter(number => number > 0 && number <= total_pages);
  const start = total_records ? (page - 1) * per_page + 1 : 0;
  const end = Math.min(page * per_page, total_records);
  return <footer className="pagination-footer"><p aria-live="polite">Showing <strong>{start}–{end}</strong> of <strong>{total_records}</strong> records</p><nav aria-label={`${label} pagination`} className="pagination-buttons">
    <button type="button" aria-label="First page" title="First page" disabled={loading || page <= 1} onClick={() => onPageChange(1)}><ChevronFirst size={15} /></button>
    <button type="button" aria-label="Previous page" title="Previous page" disabled={loading || page <= 1} onClick={() => onPageChange(page - 1)}><ChevronLeft size={15} /></button>
    {numbers.map((number, index) => <span key={number} className="contents">{index > 0 && number - numbers[index - 1] > 1 && <span className="pagination-ellipsis" aria-hidden="true">…</span>}<button type="button" aria-label={`Go to page ${number}`} aria-current={page === number ? "page" : undefined} disabled={loading} onClick={() => onPageChange(number)}>{number}</button></span>)}
    <button type="button" aria-label="Next page" title="Next page" disabled={loading || page >= total_pages} onClick={() => onPageChange(page + 1)}><ChevronRight size={15} /></button>
    <button type="button" aria-label="Last page" title="Last page" disabled={loading || page >= total_pages} onClick={() => onPageChange(total_pages)}><ChevronLast size={15} /></button>
  </nav></footer>;
}

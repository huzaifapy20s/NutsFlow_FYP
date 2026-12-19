export default function ListFeedback({ list }) {
  if (list.error) return <div role="alert" className="list-feedback list-error"><span>{list.error}</span><button type="button" className="secondary-btn" onClick={list.reload}>Retry</button></div>;
  if (list.loading) return <div className="list-feedback" role="status">Loading records…</div>;
  return null;
}

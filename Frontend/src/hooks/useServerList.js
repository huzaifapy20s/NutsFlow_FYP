import { useEffect, useReducer, useState } from "react";
import axiosClient from "../api/axiosClient";

const EMPTY_ROWS = [];
const EMPTY_SUMMARY = {};
export default function useServerList(url, params = {}, { enabled = true } = {}) {
  const criteria = JSON.stringify([url, Object.fromEntries(Object.entries(params).filter(([, value]) => value !== "" && value !== undefined && value !== null).sort(([a], [b]) => a.localeCompare(b)))]);
  const [selection, setSelection] = useState({ criteria, page: 1 });
  // A new search/filter also replaces its page context, including when cleared.
  // Otherwise returning to an earlier query could resurrect its old last page.
  if (selection.criteria !== criteria) setSelection({ criteria, page: 1 });
  const [revision, reload] = useReducer(value => value + 1, 0);
  const [view, setView] = useState(null);
  const page = selection.criteria === criteria ? selection.page : 1;
  const requestKey = JSON.stringify([criteria, page, revision]);
  const setPage = value => setSelection({ criteria, page: Math.max(1, Number(value) || 1) });
  useEffect(() => {
    if (!enabled) return;
    const controller = new AbortController();
    const [endpoint, query] = JSON.parse(criteria);
    const timer = setTimeout(() => {
      axiosClient.get(endpoint, { params: { ...query, page, per_page: 10 }, signal: controller.signal }).then(response => {
        if (controller.signal.aborted) return;
        const body = response.data;
        setView({ requestKey, criteria, rows: Array.isArray(body.data) ? body.data : [], data: body.data,
          pagination: body.pagination, summary: body.summary || {}, error: "" });
        if (body.pagination && body.pagination.page !== page) setSelection({ criteria, page: body.pagination.page });
      }).catch(error => {
        if (controller.signal.aborted) return;
        setView({ requestKey, criteria, rows: [], summary: {}, error: error.response?.data?.message || "Unable to load records. Please try again." });
      });
    }, params.search ? 180 : 0);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [criteria, page, revision, requestKey, enabled, params.search]);
  useEffect(() => {
    window.addEventListener("nutsflow:records-changed", reload);
    return () => window.removeEventListener("nutsflow:records-changed", reload);
  }, []);
  const current = view?.criteria === criteria ? view : null;
  return { rows: current?.rows || EMPTY_ROWS, summary: current?.summary || EMPTY_SUMMARY, data: current?.data,
    pagination: current?.pagination, error: current?.error || "", loading: enabled && view?.requestKey !== requestKey,
    page, setPage, reload, offset: ((current?.pagination?.page || page) - 1) * (current?.pagination?.per_page || 10) };
}

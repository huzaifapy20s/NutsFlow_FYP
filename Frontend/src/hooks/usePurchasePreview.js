import { useEffect, useState } from "react";
import axiosClient from "../api/axiosClient";

export default function usePurchasePreview(payload, enabled) {
  const key = JSON.stringify(payload);
  const [view, setView] = useState(null);
  useEffect(() => {
    if (!enabled || !payload.purchase_items.length) return;
    const controller = new AbortController();
    const timer = setTimeout(() => {
      axiosClient.post("/api/purchases/preview", JSON.parse(key), { signal: controller.signal }).then(response => {
        if (!controller.signal.aborted) setView({ key, rows: response.data.data });
      }).catch(error => {
        if (!controller.signal.aborted) setView({ key, rows: [], error: error.response?.data?.message || "Cost preview unavailable." });
      });
    }, 200);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [key, enabled, payload.purchase_items.length]);
  return enabled && view?.key === key ? view : { rows: [], error: "" };
}

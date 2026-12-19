import { useState } from "react";
import { Check, Copy } from "lucide-react";

export default function SkuText({ value }) {
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState(false);
  return <span className="sku-field"><span className="sku-text" title={value} tabIndex={0}>{value || "—"}</span><span className="sku-tooltip" role="tooltip">{value || "—"}</span>
    {value && <button type="button" className="sku-copy" aria-label={`Copy SKU ${value}`} title={copied ? "Copied" : "Copy full SKU"} onClick={async () => {
      try { await navigator.clipboard.writeText(value); setCopied(true); setError(false); setTimeout(() => setCopied(false), 1600); }
      catch { setError(true); }
    }}>{copied ? <Check size={12} /> : <Copy size={12} />}</button>}{error && <span role="status" className="sr-only">Copy unavailable. Focus the SKU to read the full value.</span>}
  </span>;
}

export function formatCurrency(value) {
  const numericValue = Number(value || 0);
  return new Intl.NumberFormat("en-PK", {
    style: "currency",
    currency: "PKR",
    maximumFractionDigits: 2,
  }).format(numericValue);
}

// Presentation rounding only. Never write these shortened values into a bill.
export function formatDecimal(value, { maximumFractionDigits = 2, useGrouping = false } = {}) {
  maximumFractionDigits = Math.min(2, Math.max(0, Math.trunc(Number(maximumFractionDigits)) || 0));
  let text = String(value ?? "0");
  if (!/^-?\d+(\.\d*)?$/.test(text)) {
    const number = Number(text);
    if (!Number.isFinite(number)) return "0";
    text = number.toLocaleString("en-US", { useGrouping: false, maximumFractionDigits: 20 });
  }
  const negative = text.startsWith("-");
  const [whole, fraction = ""] = text.replace(/^-/, "").split(".");
  const scale = 10n ** BigInt(maximumFractionDigits);
  let rounded = BigInt(whole) * scale + BigInt(fraction.slice(0, maximumFractionDigits).padEnd(maximumFractionDigits, "0") || "0");
  if (Number(fraction[maximumFractionDigits] || 0) >= 5) rounded += 1n;
  let integer = String(rounded / scale);
  if (useGrouping) integer = integer.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  const decimal = maximumFractionDigits ? String(rounded % scale).padStart(maximumFractionDigits, "0").replace(/0+$/, "") : "";
  return `${negative && rounded ? "-" : ""}${integer}${decimal ? "." + decimal : ""}`;
}

// Remove database padding when loading a form, without rounding editable data.
export function formatInputDecimal(value) {
  if (value == null || value === "") return "";
  return String(value).replace(/(\.\d*?[1-9])0+$|\.0+$/, "$1");
}

export function formatRate(value, unit, { currency = true } = {}) {
  const number = formatDecimal(value, { maximumFractionDigits: 2, useGrouping: true });
  return `${currency ? "Rs " : ""}${number}${unit ? "/" + unit : ""}`;
}

export function formatDate(value) {
  if (!value) return "-";

  if (typeof value === "string" && /^\d{4}-\d{2}-\d{2}$/.test(value)) {
    const [year, month, day] = value.split("-").map(Number);
    return new Date(year, month - 1, day).toLocaleDateString();
  }

  return new Date(value).toLocaleDateString();
}

export const paymentStatusLabel = status => ({ unpaid: "Due", partial: "Partially Paid", paid: "Paid" }[status] || status || "Due");

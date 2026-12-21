export function toIsoDate(d) {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

export function datePresetRange(preset) {
  const today = new Date();
  const end = toIsoDate(today);
  if (preset === "today") {
    return { date_from: end, date_to: end };
  }
  if (preset === "this_month") {
    return { date_from: toIsoDate(new Date(today.getFullYear(), today.getMonth(), 1)), date_to: end };
  }
  if (preset === "last_month") {
    const start = new Date(today.getFullYear(), today.getMonth() - 1, 1);
    const lastDay = new Date(today.getFullYear(), today.getMonth(), 0);
    return { date_from: toIsoDate(start), date_to: toIsoDate(lastDay) };
  }
  if (preset === "this_year") {
    return { date_from: toIsoDate(new Date(today.getFullYear(), 0, 1)), date_to: end };
  }
  return { date_from: "", date_to: "" };
}

export function exportCsv(filename, headers, rows) {
  const escapeCell = (value) => {
    const text = String(value ?? "");
    return /[",\n\r]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
  };
  const csvLines = [headers.map(escapeCell).join(","), ...rows.map((r) => r.map(escapeCell).join(","))];
  const blob = new Blob(["\uFEFF" + csvLines.join("\r\n")], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename.endsWith(".csv") ? filename : `${filename}.csv`;
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  URL.revokeObjectURL(url);
}

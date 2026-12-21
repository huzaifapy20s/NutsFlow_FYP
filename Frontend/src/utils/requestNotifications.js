const writes = new Set(["post", "put", "patch", "delete"]);

export function isSilentRequest(config = {}) {
  const url = (config.url || "").split("?")[0];
  return config.notify === false || url.includes("sku-preview") || url.endsWith("/preview") || /\/auth\/(refresh|me)$/.test(url);
}

export function successNotice(config, message) {
  if (isSilentRequest(config) || !writes.has(config.method?.toLowerCase())) return null;
  return typeof message === "string" && message.trim() ? message : "Changes saved successfully.";
}

export function errorNotice(config = {}, status, message, code) {
  if (code === "ERR_CANCELED" || isSilentRequest(config)) return null;
  if (!status) return "Unable to reach the server. Check your connection and try again.";
  if (status === 401) return /\/auth\/login$/.test(config.url || "") ? message || "Email or password is incorrect." : "Your session has expired. Please sign in again.";
  if (!writes.has(config.method?.toLowerCase()) && status < 500 && status !== 403) return null;
  if (status >= 500) return "The server could not complete this request. Please try again.";
  return typeof message === "string" && message.trim() ? message.slice(0, 300) : "Unable to complete this action. Please try again.";
}

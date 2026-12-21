let snapshot = [];
let sequence = 0;
const listeners = new Set();
const emit = () => listeners.forEach(listener => listener());

export const subscribeNotifications = listener => {
  listeners.add(listener);
  return () => listeners.delete(listener);
};
export const getNotifications = () => snapshot;

export function dismissNotification(id) {
  const next = snapshot.filter(item => item.id !== id);
  if (next.length === snapshot.length) return;
  snapshot = next;
  emit();
}

function publish(type, message, options = {}) {
  if (typeof message !== "string" || !message.trim()) return null;
  const now = Date.now();
  const duplicate = snapshot.find(item => item.type === type && item.message === message.trim() && now - item.createdAt < 4000);
  if (duplicate) return duplicate.id;
  const id = ++sequence;
  snapshot = [...snapshot.slice(-3), { id, type, message: message.trim(), title: options.title,
    duration: options.duration ?? (type === "error" ? 8000 : 4500), createdAt: now }];
  emit();
  return id;
}

export const notify = Object.fromEntries(["success", "error", "warning", "info"].map(type => [type, (message, options) => publish(type, message, options)]));

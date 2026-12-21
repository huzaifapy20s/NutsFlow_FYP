import test, { beforeEach } from "node:test";
import assert from "node:assert/strict";
import { notify, dismissNotification, getNotifications, subscribeNotifications } from "./notifications.js";
import { successNotice, errorNotice } from "./requestNotifications.js";

beforeEach(() => getNotifications().forEach(item => dismissNotification(item.id)));

test("notification lifecycle notifies subscribers, deduplicates and unsubscribes", () => {
  let changes = 0;
  const unsubscribe = subscribeNotifications(() => changes++);
  const id = notify.success("Payment recorded.");
  assert.equal(notify.success("Payment recorded."), id);
  assert.equal(getNotifications().length, 1);
  assert.equal(changes, 1);
  dismissNotification(id);
  assert.equal(getNotifications().length, 0);
  assert.equal(changes, 2);
  unsubscribe();
  notify.info("Inventory refreshed.");
  assert.equal(changes, 2);
});

test("burst requests keep at most four notifications and preserve errors longer", () => {
  for (let i = 0; i < 8; i++) notify.success(`Saved ${i}`);
  assert.equal(getNotifications().length, 4);
  notify.error("Payment failed.");
  assert.equal(getNotifications().length, 4);
  assert.equal(getNotifications().at(-1).duration, 8000);
  notify.warning("Stock is low.", { duration: 0 });
  assert.equal(getNotifications().at(-1).duration, 0);
  assert.equal(notify.success(""), null);
});

test("writes notify once while lookups, token refresh and previews stay quiet", () => {
  assert.equal(successNotice({ method: "post", url: "/api/payments/customer" }, "Payment recorded."), "Payment recorded.");
  for (const url of ["/api/items/sku-preview", "/api/purchases/preview", "/api/auth/refresh"]) {
    assert.equal(successNotice({ method: "post", url }, "Done"), null);
    assert.equal(errorNotice({ method: "post", url }, 400, "Invalid"), null);
  }
  assert.equal(successNotice({ method: "get", url: "/api/items" }, "Fetched"), null);
  assert.equal(successNotice({ method: "post", url: "/api/items", notify: false }, "Done"), null);
});

test("errors remain actionable without exposing server details or cancellation noise", () => {
  const config = { method: "post", url: "/api/items" };
  assert.equal(errorNotice(config, 400, "Name is required."), "Name is required.");
  assert.equal(errorNotice(config, 500, "SQL private details").includes("SQL"), false);
  assert.match(errorNotice(config, undefined), /reach the server/);
  assert.match(errorNotice(config, 401), /session has expired/);
  assert.equal(errorNotice({ method: "get" }, 404, "Not found"), null);
  assert.equal(errorNotice(config, undefined, undefined, "ERR_CANCELED"), null);
});

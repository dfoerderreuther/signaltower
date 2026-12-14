import assert from "node:assert/strict";
import { test } from "node:test";
import { updateBrowserTab } from "../src/lib/browserTab.ts";

test("project titles update and cleanup restores the previous title", (t) => {
  const document = { title: "Original", querySelector: () => null };
  Object.defineProperty(globalThis, "document", { configurable: true, value: document });
  t.after(() => Reflect.deleteProperty(globalThis, "document"));
  const cleanup = updateBrowserTab("My project | <docs>", false);
  assert.equal(document.title, "signal tower | My project | <docs>");
  cleanup();
  assert.equal(document.title, "Original");
  const reset = updateBrowserTab(undefined, false);
  assert.equal(document.title, "signal tower");
  reset();
});

test("working animates the favicon and cleanup stops it and restores the icon", (t) => {
  const icon = { href: "original.svg" };
  const document = { title: "Original", querySelector: () => icon };
  Object.defineProperty(globalThis, "document", { configurable: true, value: document });
  t.after(() => Reflect.deleteProperty(globalThis, "document"));
  let tick!: () => void;
  const interval = t.mock.method(globalThis, "setInterval", (callback: () => void) => {
    tick = callback;
    return 42;
  });
  const clear = t.mock.method(globalThis, "clearInterval", () => {});
  const cleanup = updateBrowserTab("Busy project", true);
  const firstFrame = icon.href;
  assert.match(firstFrame, /^data:image\/svg\+xml,/);
  tick();
  assert.notEqual(icon.href, firstFrame);
  assert.equal(document.title, "signal tower | Busy project");
  cleanup();
  assert.equal(icon.href, "original.svg");
  assert.equal(clear.mock.calls[0].arguments[0], 42);
  const idleCleanup = updateBrowserTab("Idle project", false);
  assert.equal(interval.mock.callCount(), 1);
  assert.equal(icon.href, "original.svg");
  idleCleanup();
});

import { test } from "node:test";
import assert from "node:assert/strict";
import { isDocEntry, mdName } from "../src/lib/docs.ts";

test("docs list folders and markdown files only", () => {
  assert.equal(isDocEntry({ name: "README.md", dir: false }), true);
  assert.equal(isDocEntry({ name: "notes.markdown", dir: false }), true);
  assert.equal(isDocEntry({ name: "specs", dir: true }), true);
  assert.equal(isDocEntry({ name: "main.py", dir: false }), false);
  assert.equal(isDocEntry({ name: ".agentsproject", dir: true }), false);
  assert.equal(isDocEntry({ name: "node_modules", dir: true }), false);
});

test("new documents get a .md extension", () => {
  assert.equal(mdName("plan"), "plan.md");
  assert.equal(mdName("plan.md"), "plan.md");
  assert.equal(mdName("Plan.MD"), "Plan.MD");
});

const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

test("schema fallback updates tables and preserves earlier retrieval context", () => {
  const node = () => ({ addEventListener() {}, append() {}, replaceChildren() {} });
  const context = vm.createContext({
    document: { querySelector: node, querySelectorAll: () => [], createElement: node },
    fetch: () => new Promise(() => {}),
  });
  vm.runInContext(readFileSync(join(__dirname, "..", "web", "app.js"), "utf8"), context);

  const snapshot = vm.runInContext(`
    outcome = { status: "pending", attempts: [], events: [], tables: [], bridges: [], knowledge: [] };
    ingest({ type: "event", event: {
      stage: "schema", state: "done", elapsed_ms: 10,
      tables: ["policyinfo"], bridges: ["bridge"], knowledge: [{ key: "policy", text: "policy facts" }],
    } });
    ingest({ type: "event", event: {
      stage: "schema", state: "fallback", elapsed_ms: 15, tables: ["policyinfo", "customerinfo"],
    } });
    JSON.stringify({ tables: outcome.tables, bridges: outcome.bridges, knowledge: outcome.knowledge });
  `, context);

  assert.deepEqual(JSON.parse(snapshot), {
    tables: ["policyinfo", "customerinfo"],
    bridges: ["bridge"],
    knowledge: [{ key: "policy", text: "policy facts" }],
  });
});

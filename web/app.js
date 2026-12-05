"use strict";

const $ = (selector) => document.querySelector(selector);
const source = $("#source");
const birdDb = $("#bird-db");
const question = $("#question");
const submit = $("#run");
const mode = $("#mode");
const useRag = $("#use-rag");
const queryProfile = $("#query-model-profile");
const queryPromptLanguage = $("#query-prompt-language");
let outcome = null;
let activeTab = "result";
let catalogSequence = 0;
const recentQueries = [];

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

async function request(url, options) {
  const response = await fetch(url, options);
  const payload = await response.json();
  if (!response.ok) {
    throw new Error(typeof payload.detail === "string" ? payload.detail : "请求参数无效或服务不可用。");
  }
  return payload;
}

function dataTable(headers, rows) {
  const wrap = element("div", undefined, "table-wrap");
  const table = element("table");
  const head = element("thead");
  const headerRow = element("tr");
  headers.forEach((name) => headerRow.append(element("th", name)));
  head.append(headerRow);
  table.append(head);
  const body = element("tbody");
  for (const record of rows) {
    const row = element("tr");
    record.forEach((value) => {
      const raw = value === null ? "NULL" : String(value);
      const display = /^-?\d{1,12}\.\d{5,}$/.test(raw)
        ? Intl.NumberFormat("zh-CN", { maximumFractionDigits: 4, useGrouping: false }).format(Number(raw))
        : raw;
      const cell = element("td", display);
      if (display !== raw) cell.title = raw;
      row.append(cell);
    });
    body.append(row);
  }
  table.append(body);
  wrap.append(table);
  return wrap;
}

function drawExamples() {
  const examples = {
    insurance: ["按产品类型统计平均保费和产品数量", "按理赔类型汇总理赔金额，从高到低排序", "按保单状态统计保单数量"],
    insurance_demo: ["查询每个客户购买的保单数和总应缴保费", "按产品类型统计保单数和实缴保费", "按员工编号统计已审核的理赔数"],
  }[source.value] || [];
  const target = $("#examples");
  target.replaceChildren();
  const label = examples.length ? "例如：" + examples[0] : "输入关于所选 BIRD 数据库的问题";
  question.placeholder = label;
  for (const example of examples) {
    const button = element("button", example, "chip");
    button.type = "button";
    button.addEventListener("click", () => {
      question.value = example;
      question.focus();
    });
    target.append(button);
  }
}

function drawRetrieval() {
  const target = $("#retrieval-body");
  target.replaceChildren();
  if (!outcome) {
    target.append(element("p", "执行后显示命中的表、关联路径和业务知识。", "empty"));
    return;
  }
  if (outcome.intent) {
    const card = element("div", undefined, "intent-summary");
    card.append(element("strong", "提取的查询意图"),
      element("p", outcome.intent.rewritten_question));
    for (const [label, key] of [["对象", "entities"], ["指标", "metrics"], ["筛选", "filters"],
      ["分组", "group_by"], ["排序", "ordering"]]) {
      if (outcome.intent[key]?.length) card.append(element("small", label + " · " + outcome.intent[key].join("、")));
    }
    target.append(card);
  }
  const tags = element("div", undefined, "tags");
  outcome.tables.forEach((name) => tags.append(element("span", name, "tag")));
  target.append(tags);
  if (outcome.bridges.length) {
    target.append(element("p", "补齐的桥接表：" + outcome.bridges.join("、"), "empty"));
  }
  for (const note of outcome.knowledge) {
    const block = element("div", undefined, "note");
    block.append(element("strong", note.key), element("p", note.text));
    target.append(block);
  }
  if (!outcome.knowledge.length && outcome.tables.length) {
    target.append(element("p", "当前查询使用表结构与字段上下文。", "empty"));
  }
}

function drawTrace(target) {
  const list = element("ol", undefined, "trace");
  const events = new Map();
  (outcome.events || []).forEach((event) => events.set(event.stage + ":" + (event.attempt || "0"), event));
  const statusLabels = { running: "进行中", done: "已完成", failed: "未通过", stopped: "已结束", fallback: "已回退" };
  for (const event of events.values()) {
    const step = element("li", undefined, "event event-" + event.state);
    const heading = element("div", undefined, "event-heading");
    heading.append(element("strong", event.title),
      element("span", statusLabels[event.state] + " · " + (event.elapsed_ms / 1000).toFixed(1) + "s"));
    step.append(heading);
    if (event.detail) step.append(element("p", event.detail));
    if (event.intent?.model || event.model) step.append(element("p", "模型 · " + (event.intent?.model || event.model)));
    if (event.sql) {
      const block = element("details");
      block.append(element("summary", "查看 SQL"), element("pre", event.sql));
      step.append(block);
    }
    list.append(step);
  }
  target.append(events.size ? list : element("p", "正在创建执行任务…", "empty"));
}

function drawResult() {
  const target = $("#result-body");
  target.replaceChildren();
  $("#query-meta").textContent = "";
  if (!outcome) {
    target.append(element("p", "输入问题后，结果和生成的 SQL 会显示在这里。", "empty"));
    return;
  }
  const timing = (outcome.elapsed_ms / 1000).toFixed(2) + " s";
  const rows = outcome.result?.rows;
  $("#query-meta").textContent = rows ? rows.length + " 行 · " + timing : timing;
  if (activeTab === "trace") {
    drawTrace(target);
  } else if (activeTab === "sql") {
    const last = outcome.attempts.findLast((attempt) => attempt.sql) || outcome.events?.findLast((event) => event.sql);
    target.append(last ? element("pre", last.sql) : element("p", "当前请求没有可显示的 SQL。", "empty"));
  } else if (outcome.status === "pending") {
    target.append(element("p", "任务运行中，可在执行轨迹查看进度。", "empty"));
  } else if (!rows) {
    target.append(element("div", outcome.message || "查询未完成。", "notice"));
  } else {
    if (outcome.status === "partial") {
      const notice = element("div", undefined, "notice");
      notice.append(element("strong", "部分结果"), element("p", outcome.message));
      target.append(notice);
    }
    target.append(rows.length ? dataTable(outcome.result.columns, rows)
      : element("p", "查询成功，结果为 0 行。", "empty"));
    if (outcome.result.truncated) target.append(element("p", "预览仅显示前 100 行。", "empty"));
  }
}

function selectTab(tab) {
  activeTab = tab;
  for (const button of document.querySelectorAll(".tab")) {
    const on = button.dataset.tab === tab;
    button.classList.toggle("active", on);
    button.setAttribute("aria-pressed", String(on));
  }
  drawResult();
}

async function loadCatalog() {
  const revision = ++catalogSequence;
  const target = $("#catalog");
  $("#catalog-meta").textContent = "正在读取 Schema";
  target.replaceChildren();
  try {
    const query = new URLSearchParams({ source: source.value, db_id: birdDb.value });
    const catalog = await request("/api/catalog?" + query);
    if (revision !== catalogSequence) return;
    $("#catalog-meta").textContent = catalog.tables.length + " 张表 · 只读" +
      (catalog.data_note ? " · " + catalog.data_note : "");
    for (const table of catalog.tables) {
      const box = element("details");
      const title = element("summary", table.name);
      title.append(element("small", table.columns.length + " 列"));
      const cols = element("ul", undefined, "column-list");
      table.columns.forEach((column) => cols.append(element("li", column.name + " · " + column.datatype)));
      box.append(title, cols);
      target.append(box);
    }
  } catch (error) {
    if (revision === catalogSequence) $("#catalog-meta").textContent = error.message;
  }
}

function onSource() {
  $("#bird-db-picker").hidden = source.value !== "bird";
  outcome = null;
  drawExamples();
  drawRetrieval();
  selectTab("result");
  loadCatalog();
}

async function loadHealth() {
  try {
    const state = await request("/api/health");
    $("#server-status").textContent = state.model_configured ? state.model + " 已配置" : "模型密钥待配置";
    $("#server-status").classList.toggle("ready", state.model_configured);
    populateModelProfiles(queryProfile, state.model_profiles, state.active_model_profile);
    const demo = $("#insurance-demo-option");
    demo.hidden = demo.disabled = !state.insurance_demo_configured;
    if (demo.disabled && source.value === "insurance_demo") source.value = "insurance";
    const selected = birdDb.value;
    birdDb.replaceChildren(...state.bird_databases.map((id) => new Option(id, id)));
    if (state.bird_databases.includes(selected)) birdDb.value = selected;
  } catch {
    $("#server-status").textContent = "本机服务不可用";
  }
}

function populateModelProfiles(select, profiles, defaultId, emptyLabel = "") {
  const wanted = select.value;
  const active = profiles.find((profile) => profile.id === defaultId);
  const placeholder = emptyLabel || (active ? "默认配置 · " + active.name : "默认配置");
  select.replaceChildren(new Option(placeholder, ""), ...profiles.map((profile) => {
    const suffix = profile.id === defaultId ? "（默认）" : "";
    return new Option(profile.name + " · " + profile.model + suffix, profile.id);
  }));
  select.value = profiles.some((profile) => profile.id === wanted) ? wanted : "";
}

async function showBenchmark() {
  const target = $("#bench-results");
  target.replaceChildren(element("p", "正在读取评测结果。", "empty"));
  try {
    const summaries = await request("/api/benchmarks");
    target.replaceChildren();
    const full = summaries["bird-agent-500"];
    if (full) {
      const block = element("section", undefined, "panel bench-section");
      block.append(element("h2", "全量评测 · " + full.n + " 题"),
        element("p", full.model + " · 意图 " + full.intent_model + " · " + (full.evidence ? "使用官方 evidence" : "未使用 evidence")
          + " · SQLite 各正确题重复计时 " + full.timing_repeats + " 次", "bench-caption"));
      block.append(dataTable(["难度", "题数", "EX", "VES", "R-VES"], [
        ["总体", full.n, full.ex_pct + "%", full.ves ?? "—", full.r_ves ?? "—"],
        ...Object.entries(full.by_difficulty).map(([label, d]) => [label, d.n, d.ex_pct + "%", d.ves ?? "—", d.r_ves ?? "—"]),
      ]));
      target.append(block);
    }
    const rag = summaries["bird-agent-paired"];
    const base = summaries["bird-agent-baseline"];
    if (rag && base) {
      const block = element("section", undefined, "panel bench-section");
      block.append(element("h2", "同题对照 · " + base.n + " 题"),
        element("p", "同模型、同题目、同 evidence，比较 EX。", "bench-caption"));
      for (const [label, score] of [["全量 Schema", base.ex_pct], ["完整 Agent", rag.ex_pct]]) {
        const row = element("div", undefined, "meter-row");
        const meter = element("div", undefined, "meter");
        const bar = element("span");
        bar.style.width = Math.max(0, Math.min(100, score)) + "%";
        meter.append(bar);
        row.append(element("span", label), meter, element("strong", score + "%"));
        block.append(row);
      }
      target.append(block);
    }
    if (!target.childElementCount) target.append(element("p", "评测完成后会在这里显示结果。", "empty"));
  } catch (error) {
    target.replaceChildren(element("p", error.message, "notice"));
  }
}

function navigate(page) {
  const pages = {
    query: ["query-view", "nav-query", "查询工作台"],
    benchmark: ["benchmark-view", "nav-bird", "BIRD 评测"],
    settings: ["settings-view", "nav-settings", "设置"],
  };
  for (const [name, [view, id]] of Object.entries(pages)) {
    const active = page === name;
    $("#" + view).hidden = !active;
    const button = $("#" + id);
    button.classList.toggle("active", active);
    if (active) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
  }
  $("#breadcrumb").textContent = "工作区 / " + pages[page][2];
  if (page === "benchmark") {
    showBenchmark();
    openEvaluations();
  }
  if (page === "settings") loadSettings();
}

function rememberQuery(payload, result) {
  recentQueries.unshift({ payload, result });
  if (recentQueries.length > 8) recentQueries.pop();
  const container = $("#recent-list");
  container.replaceChildren();
  for (const entry of recentQueries) {
    const item = element("button", entry.payload.question, "recent-item");
    item.type = "button";
    item.title = entry.payload.question;
    item.addEventListener("click", () => {
      if (submit.disabled) return;
      source.value = entry.payload.source;
      birdDb.value = entry.payload.db_id;
      mode.value = entry.payload.mode;
      queryProfile.value = entry.payload.model_profile_id ?? "";
      queryPromptLanguage.value = entry.payload.prompt_language ?? "zh";
      useRag.checked = entry.payload.use_rag;
      useRag.disabled = mode.value !== "rag";
      question.value = entry.payload.question;
      onSource();
      outcome = entry.result;
      navigate("query");
      drawResult();
      drawRetrieval();
    });
    container.append(item);
  }
  $("#recent").hidden = false;
}

function ingest(message) {
  if (message.type === "error") throw new Error(message.message);
  if (message.type === "result") {
    outcome = message.result;
    return true;
  }
  if (message.type === "event") {
    const event = message.event;
    outcome.events.push(event);
    outcome.elapsed_ms = event.elapsed_ms;
    if (event.intent) outcome.intent = event.intent;
    if (Array.isArray(event.tables)) outcome.tables = event.tables;
    if (Array.isArray(event.bridges)) outcome.bridges = event.bridges;
    if (Array.isArray(event.knowledge)) outcome.knowledge = event.knowledge;
    drawResult();
    drawRetrieval();
  }
  return false;
}

async function streamQuery(payload) {
  const response = await fetch("/api/query/stream", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload),
  });
  if (!response.ok) {
    const error = await response.json();
    throw new Error(typeof error.detail === "string" ? error.detail : "查询请求失败。");
  }
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let pending = "";
  let finished = false;
  try {
    while (true) {
      const { value, done } = await reader.read();
      pending += done ? decoder.decode() : decoder.decode(value, { stream: true });
      const lines = pending.split("\n");
      pending = lines.pop();
      for (const line of lines) if (line.trim()) finished = ingest(JSON.parse(line)) || finished;
      if (done) break;
    }
    if (pending.trim()) finished = ingest(JSON.parse(pending)) || finished;
    if (!finished) throw new Error("查询连接中断，未收到最终结果。");
  } finally {
    await reader.cancel().catch(() => {});
  }
}

$("#query-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  if (submit.disabled) return;
  const payload = { question: question.value.trim(), source: source.value, db_id: birdDb.value, mode: mode.value,
    use_rag: mode.value === "rag" && useRag.checked, model_profile_id: queryProfile.value || null,
    prompt_language: queryPromptLanguage.value };
  if (payload.question.length < 2) return;
  const inputs = [submit, source, birdDb, mode, useRag, queryProfile, queryPromptLanguage];
  inputs.forEach((input) => { input.disabled = true; });
  outcome = { status: "pending", attempts: [], tables: [], bridges: [], knowledge: [], events: [], elapsed_ms: 0 };
  drawRetrieval();
  selectTab("trace");
  try {
    await streamQuery(payload);
    drawResult();
    drawRetrieval();
    rememberQuery(payload, outcome);
  } catch (error) {
    outcome.status = "connection";
    outcome.message = error.message;
    $("#result-body").replaceChildren(element("div", error.message, "notice"));
  } finally {
    inputs.forEach((input) => { input.disabled = false; });
    useRag.disabled = mode.value !== "rag";
  }
});
document.querySelectorAll(".tab").forEach((button) => button.addEventListener("click", () => selectTab(button.dataset.tab)));
source.addEventListener("change", onSource);
mode.addEventListener("change", () => { useRag.disabled = mode.value !== "rag"; });
birdDb.addEventListener("change", onSource);
$("#nav-query").addEventListener("click", () => navigate("query"));
$("#nav-bird").addEventListener("click", () => navigate("benchmark"));
$("#nav-settings").addEventListener("click", () => navigate("settings"));
question.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
    event.preventDefault();
    if (!submit.disabled) $("#query-form").requestSubmit();
  }
});
loadHealth().then(onSource);

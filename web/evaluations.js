"use strict";

const evaluationForm = $("#evaluation-form");
const evaluationButton = $("#start-evaluation");
const evaluationStatus = $("#evaluation-status");
const activeStates = new Set(["queued", "running", "cancelling"]);
const runLabels = {
  queued: "排队中", running: "运行中", cancelling: "正在停止", completed: "已完成",
  failed: "失败", cancelled: "已停止", interrupted: "已中断",
};
const promptLanguageLabels = { zh: "中文", en: "英文" };
let chosenRun = null;
let savedEvaluationModels = {};
let displayedEvaluationProfile = null;
let latestEvaluationOptions = null;
let evaluationPending = false;
let evaluationPoll = 0;
let evaluationRequest = 0;
let runningEvaluation = false;

function setEvaluationStatus(message, error = false) {
  evaluationStatus.textContent = message;
  evaluationStatus.classList.toggle("error", error);
}

function updateEvaluationControls() {
  const baseline = evaluationForm.elements.mode.value === "baseline";
  $("#evaluation-rag").disabled = baseline;
  evaluationForm.elements.intent_model.disabled = baseline;
  evaluationButton.disabled = evaluationPending || runningEvaluation
    || !latestEvaluationOptions?.dataset || !selectedEvaluationProfile()?.configured;
}

function selectedEvaluationProfile() {
  if (!latestEvaluationOptions) return null;
  const id = evaluationForm.elements.model_profile_id.value || latestEvaluationOptions.active_model_profile;
  return latestEvaluationOptions.model_profiles.find((profile) => profile.id === id);
}

function showEvaluationModels() {
  const profile = selectedEvaluationProfile();
  if (!profile) return;
  for (const key of ["model", "intent_model"]) {
    const input = evaluationForm.elements[key];
    if (displayedEvaluationProfile !== profile.id || !input.value || input.value === savedEvaluationModels[key]) {
      input.value = profile[key];
    }
    savedEvaluationModels[key] = profile[key];
  }
  displayedEvaluationProfile = profile.id;
  if (!profile.configured) setEvaluationStatus("请为所选配置保存模型服务密钥。");
  else if (evaluationStatus.textContent === "请为所选配置保存模型服务密钥。") setEvaluationStatus("");
  updateEvaluationControls();
}

function loadEvaluationOptions(options) {
  const previousDocs = new Set([...$("#evaluation-docs").querySelectorAll("input:checked")].map((input) => input.value));
  latestEvaluationOptions = options;
  populateModelProfiles(evaluationForm.elements.model_profile_id, options.model_profiles, options.active_model_profile);
  showEvaluationModels();
  const target = $("#evaluation-docs");
  target.replaceChildren();
  for (const doc of options.documents) {
    const line = element("label", undefined, "evaluation-doc-option");
    const input = element("input");
    input.type = "checkbox";
    input.name = "document_ids";
    input.value = doc.id;
    input.checked = previousDocs.has(doc.id);
    line.append(input, element("span", doc.name), element("small", doc.chunks + " 个片段"));
    target.append(line);
  }
  if (!target.childElementCount) target.append(element("p", "暂无适用于 BIRD 的已启用文档。", "empty"));
  $("#evaluation-dataset").textContent = options.dataset
    ? "SQLite · " + options.dataset.questions + " 道题 · " + options.dataset.databases + " 个数据库"
    : "请在「设置 → 数据源」中指定有效的 BIRD 目录。";
  if (options.dataset) {
    const available = Math.min(options.dataset.questions, 500);
    evaluationForm.elements.limit.max = available;
    evaluationForm.elements.limit.value = Math.min(Number(evaluationForm.elements.limit.value), available);
  }
  updateEvaluationControls();
}

function runConfiguration(run) {
  const mode = run.mode === "rag" ? "完整 Agent" : "全量 Schema 基线";
  const docs = run.documents.length ? run.documents.map((doc) => doc.name).join("、") : "无";
  const language = promptLanguageLabels[run.prompt_language ?? run.summary?.prompt_language];
  return [
    mode + " · " + run.total + " 题 · 种子 " + run.seed,
    "SQL 生成 " + run.model + (run.intent_model ? " · 意图提取 " + run.intent_model : ""),
    ...(run.model_profile ? ["模型配置 " + run.model_profile.name + " · " + run.model_profile.wire_api] : []),
    ...(language ? ["提示词语言 " + language] : []),
    "官方 evidence " + (run.evidence ? "启用" : "关闭") + " · RAG 文档 " + docs,
  ];
}

function drawEvaluationDetail(run) {
  const target = $("#evaluation-detail");
  target.replaceChildren();
  if (!run) {
    target.append(element("p", "还没有从工作台发起的评测。", "empty"));
    return;
  }
  const header = element("div", undefined, "evaluation-detail-head");
  header.append(element("h3", runLabels[run.status]), element("span", new Date(run.created_at).toLocaleString("zh-CN")));
  target.append(header);
  for (const detail of runConfiguration(run)) target.append(element("p", detail, "empty"));
  if (activeStates.has(run.status)) {
    const label = { prepare: "检查数据和模型", evaluate: "生成 SQL 并比较结果", timing: "对正确题重复计时" };
    target.append(element("p", label[run.stage] + " · " + run.done + " / " + run.total, "bench-caption"));
    const progress = element("progress");
    progress.max = run.total;
    progress.value = run.done;
    progress.setAttribute("aria-label", "评测阶段进度");
    target.append(progress);
    const cancel = element("button", "停止评测", "doc-action");
    cancel.type = "button";
    cancel.disabled = run.status === "cancelling";
    cancel.addEventListener("click", async () => {
      cancel.disabled = true;
      try {
        await request("/api/evaluations/runs/" + run.id + "/cancel", { method: "POST" });
        await refreshEvaluations();
      } catch (error) {
        setEvaluationStatus(error.message, true);
        cancel.disabled = false;
      }
    });
    target.append(cancel);
  }
  if (run.message) target.append(element("p", run.message, run.status === "failed" ? "notice" : "empty"));
  if (run.summary) {
    const summary = run.summary;
    target.append(dataTable(["EX", "正确 / 题数", "VES", "R-VES", "已执行"], [[
      summary.ex_pct + "%", summary.correct + " / " + summary.n,
      summary.ves ?? "—", summary.r_ves ?? "—", summary.executed,
    ]]));
    const download = element("a", "下载逐题预测 JSONL", "evaluation-download");
    download.href = "/api/evaluations/runs/" + run.id + "/predictions";
    download.download = "";
    target.append(download);
  }
}

function drawEvaluationHistory(runs) {
  const target = $("#evaluation-history");
  target.replaceChildren();
  if (!runs.length) return;
  const table = dataTable(["模型", "题数", "配置", "提示词语言", "文档", "EX", "状态", ""], runs.map((run) => [
    run.model, run.total, run.mode === "rag" ? "Agent" : "基线",
    promptLanguageLabels[run.prompt_language ?? run.summary?.prompt_language] ?? "—", run.documents.length,
    run.summary ? run.summary.ex_pct + "%" : "—", runLabels[run.status], "",
  ]));
  [...table.querySelectorAll("tbody tr")].forEach((row, index) => {
    const run = runs[index];
    const button = element("button", "详情", "doc-action");
    button.type = "button";
    button.setAttribute("aria-label", "查看 " + run.model + " " + run.total + " 题评测");
    button.setAttribute("aria-pressed", String(chosenRun === run.id));
    button.addEventListener("click", () => {
      chosenRun = run.id;
      drawEvaluationDetail(run);
      drawEvaluationHistory(runs);
    });
    row.lastElementChild.replaceChildren(button);
  });
  target.append(table);
}

async function refreshEvaluations() {
  clearTimeout(evaluationPoll);
  const sequence = ++evaluationRequest;
  try {
    const runs = await request("/api/evaluations/runs");
    if (sequence !== evaluationRequest) return;
    runningEvaluation = runs.some((run) => activeStates.has(run.status));
    const selected = runs.find((run) => run.id === chosenRun) || runs[0];
    chosenRun = selected?.id ?? null;
    drawEvaluationDetail(selected);
    drawEvaluationHistory(runs);
    updateEvaluationControls();
    if (runningEvaluation && !$("#benchmark-view").hidden) evaluationPoll = setTimeout(refreshEvaluations, 1600);
  } catch (error) {
    if (sequence !== evaluationRequest) return;
    setEvaluationStatus(error.message, true);
    if (runningEvaluation && !$("#benchmark-view").hidden) evaluationPoll = setTimeout(refreshEvaluations, 4000);
  }
}

async function openEvaluations() {
  const status = request("/api/evaluations/options").then(loadEvaluationOptions)
    .catch((error) => setEvaluationStatus(error.message, true));
  await Promise.all([status, refreshEvaluations()]);
}

evaluationForm.elements.mode.addEventListener("change", updateEvaluationControls);
evaluationForm.elements.model_profile_id.addEventListener("change", showEvaluationModels);
evaluationForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (evaluationButton.disabled) return;
  const data = new FormData(evaluationForm);
  evaluationPending = true;
  updateEvaluationControls();
  setEvaluationStatus("正在创建评测…");
  try {
    const run = await request("/api/evaluations/runs", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        model: data.get("model"), intent_model: data.get("intent_model") || "",
        model_profile_id: data.get("model_profile_id") || null,
        mode: data.get("mode"), limit: Number(data.get("limit")), seed: Number(data.get("seed")),
        prompt_language: data.get("prompt_language"),
        repeats: Number(data.get("repeats")), evidence: data.has("evidence"),
        document_ids: data.getAll("document_ids"),
      }),
    });
    chosenRun = run.id;
    runningEvaluation = true;
    setEvaluationStatus("评测任务已创建。");
    await refreshEvaluations();
  } catch (error) {
    setEvaluationStatus(error.message, true);
  } finally {
    evaluationPending = false;
    updateEvaluationControls();
  }
});
$("#evaluation-doc-settings").addEventListener("click", () => {
  navigate("settings");
  document.querySelector('[data-setting="rag"]').click();
});
$("#evaluation-select-docs").addEventListener("click", () => {
  const boxes = [...$("#evaluation-docs").querySelectorAll('input[type="checkbox"]')];
  const checked = boxes.some((box) => !box.checked);
  boxes.forEach((box) => { box.checked = checked; });
});

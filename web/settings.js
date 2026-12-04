"use strict";

const modelForm = $("#model-form");
const databaseForm = $("#database-form");
const ragForm = $("#rag-form");
const documentForm = $("#document-form");
const savedModelProfile = $("#saved-model-profile");
const reuseModelProfile = modelForm.elements.reuse_profile_id;
let settingsLoaded = false;
let modelSettings = null;
let modelBusy = false;

function fillForm(form, values) {
  for (const [key, value] of Object.entries(values)) {
    const field = form.elements.namedItem(key);
    if (!field) continue;
    if (field.type === "checkbox") field.checked = Boolean(value);
    else field.value = value ?? "";
  }
}

function setStatus(form, value, error = false) {
  const status = form.querySelector('.setting-status[role="status"]');
  status.textContent = value;
  status.classList.toggle("error", error);
}

function showModel(values) {
  fillForm(modelForm, values);
  updateModelProtocol();
  modelForm.elements.api_key.value = "";
  modelForm.elements.api_key.placeholder = values.has_key
    ? "已配置，留空保留同一服务的密钥" : "填写 API 密钥";
}

function showSelectedModelProfile() {
  const profile = modelSettings?.model_profiles.find((item) => item.id === savedModelProfile.value);
  showModel(profile || { name: "", model: "", intent_model: "", ...reusableService() });
  const active = modelSettings?.model_profiles.find((item) => item.id === modelSettings.active_model_profile);
  $("#model-profile-default").textContent = active ? "默认配置 · " + active.name + " · " + active.model : "";
  updateProfileButtons();
}

function updateProfileButtons() {
  sectionButtons(modelForm, !modelSettings || modelBusy);
  savedModelProfile.disabled = !modelSettings || modelBusy;
  $("#reuse-model-service").hidden = Boolean(savedModelProfile.value);
  reuseModelProfile.disabled = Boolean(savedModelProfile.value) || modelBusy;
  $("#test-model-profile").disabled ||= !savedModelProfile.value;
  $("#activate-model-profile").disabled ||= !savedModelProfile.value
    || savedModelProfile.value === modelSettings?.active_model_profile;
}

function setModelProfiles(state, selected = state.active_model_profile) {
  modelSettings = state;
  populateModelProfiles(savedModelProfile, state.model_profiles, state.active_model_profile, "新增未保存的配置");
  populateModelProfiles(reuseModelProfile, state.model_profiles, state.active_model_profile, "不沿用，手动填写");
  savedModelProfile.value = selected;
  showSelectedModelProfile();
}

function reusableService() {
  const profile = modelSettings?.model_profiles.find((item) => item.id === reuseModelProfile.value);
  return {
    base_url: profile?.base_url || "", wire_api: profile?.wire_api || "chat_completions",
    timeout: profile?.timeout ?? 40, disable_thinking: profile?.disable_thinking ?? false,
    has_key: profile?.has_key ?? false,
  };
}

reuseModelProfile.addEventListener("change", () => {
  showModel(reusableService());
  setStatus(modelForm, "");
});

savedModelProfile.addEventListener("change", () => {
  showSelectedModelProfile();
  setStatus(modelForm, "");
});
$("#new-model-profile").addEventListener("click", () => {
  reuseModelProfile.value = savedModelProfile.value || modelSettings?.active_model_profile || "";
  savedModelProfile.value = "";
  showSelectedModelProfile();
  setStatus(modelForm, "");
  modelForm.elements.name.focus();
});

function updateModelProtocol() {
  $("#dashscope-thinking").hidden = modelForm.elements.wire_api.value === "responses";
}

modelForm.elements.wire_api.addEventListener("change", updateModelProtocol);

async function loadSettings() {
  if (settingsLoaded) return;
  const status = $("#settings-load-status");
  status.textContent = "正在读取本机配置…";
  try {
    const state = await request("/api/settings");
    setModelProfiles(state);
    fillForm(databaseForm, { port: 5432, sslmode: "verify-ca", ...Object.fromEntries(
      Object.entries(state.postgres).filter(([, value]) => value !== null)), bird_dir: state.bird_dir,
      demo_dbname: state.demo_dbname });
    databaseForm.elements.password.placeholder = state.postgres.has_password ? "已配置，留空保留密码" : "填写数据库密码";
    fillForm(ragForm, { top_k: state.rag.top_k });
    drawDocuments(state.rag.documents);
    settingsLoaded = true;
    status.textContent = "";
  } catch (error) {
    status.textContent = error.message;
  }
}

async function settingRequest(endpoint, method, data) {
  const options = { method };
  if (data !== undefined) {
    options.headers = { "Content-Type": "application/json" };
    options.body = JSON.stringify(data);
  }
  return request("/api/settings" + endpoint, options);
}

function sectionButtons(form, disabled) {
  form.querySelectorAll("button").forEach((button) => { button.disabled = disabled; });
}

function bindForm(form, endpoint, method, transform, success) {
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!settingsLoaded) return;
    const data = Object.fromEntries(new FormData(form));
    sectionButtons(form, true);
    setStatus(form, "正在保存…");
    try {
      const result = await settingRequest(endpoint, method, transform(data));
      await success(result);
      setStatus(form, endpoint === "/documents" ? "文档已添加。" : "已保存，下一次查询生效。");
    } catch (error) {
      setStatus(form, error.message, true);
    } finally {
      sectionButtons(form, false);
    }
  });
}

async function modelAction(pending, action) {
  if (!modelSettings || modelBusy) return;
  modelBusy = true;
  updateProfileButtons();
  setStatus(modelForm, pending);
  try {
    setStatus(modelForm, await action());
  } catch (error) {
    setStatus(modelForm, error.message, true);
  } finally {
    modelBusy = false;
    updateProfileButtons();
  }
}

modelForm.addEventListener("submit", (event) => {
  event.preventDefault();
  const id = savedModelProfile.value;
  const data = Object.fromEntries(new FormData(modelForm));
  modelAction("正在保存配置…", async () => {
    const result = await settingRequest(id ? "/models/" + id : "/models", id ? "PUT" : "POST", {
      ...data, timeout: Number(data.timeout), disable_thinking: modelForm.elements.disable_thinking.checked,
      reuse_profile_id: data.reuse_profile_id || null,
    });
    setModelProfiles(result, result.saved_model_profile);
    await loadHealth();
    return "配置已保存。";
  });
});

$("#activate-model-profile").addEventListener("click", () => {
  const id = savedModelProfile.value;
  modelAction("正在设置默认配置…", async () => {
    const result = await settingRequest("/models/" + id + "/activate", "POST");
    setModelProfiles(result);
    await loadHealth();
    return "默认模型配置已更新。";
  });
});

$("#test-model-profile").addEventListener("click", () => {
  const id = savedModelProfile.value;
  modelAction("正在测试已保存的配置…", async () => {
    const result = await settingRequest("/models/" + id + "/test", "POST");
    return result.message;
  });
});

bindForm(databaseForm, "/database", "PUT", (data) => ({ ...data, port: Number(data.port) }), async () => {
  databaseForm.elements.password.value = "";
  databaseForm.elements.password.placeholder = "已配置，留空保留密码";
  await loadHealth();
  loadCatalog();
});

bindForm(ragForm, "/rag", "PUT", (data) => ({ top_k: Number(data.top_k) }), (result) => {
  fillForm(ragForm, { top_k: result.rag.top_k });
  drawDocuments(result.rag.documents);
});

bindForm(documentForm, "/documents", "POST", (data) => ({
  name: data.name, text: data.text, scope: data.scope,
}), (result) => {
  drawDocuments(result.rag.documents);
  documentForm.reset();
});

async function updateDocument(doc, method, enabled) {
  const result = await settingRequest("/documents/" + encodeURIComponent(doc.id), method,
    enabled === undefined ? undefined : { enabled });
  drawDocuments(result.rag.documents);
}

function drawDocuments(documents) {
  const list = $("#document-list");
  list.replaceChildren();
  if (!documents.length) list.append(element("p", "还没有上传文档。", "empty"));
  for (const doc of documents) {
    const row = element("div", undefined, "document-row");
    const main = element("div");
    const scopes = { insurance: "保险源库", insurance_demo: "保险演示库", bird: "BIRD Mini-Dev", all: "所有数据源" };
    main.append(element("strong", doc.name), element("small", scopes[doc.scope] + " · " + doc.chunks + " 个片段"));
    const label = element("label");
    const check = element("input");
    check.type = "checkbox";
    check.checked = doc.enabled;
    check.setAttribute("aria-label", "启用 " + doc.name);
    label.append(check, document.createTextNode("启用"));
    const remove = element("button", "删除", "doc-action");
    remove.type = "button";
    remove.setAttribute("aria-label", "删除 " + doc.name);
    check.addEventListener("change", async () => {
      check.disabled = true;
      try {
        await updateDocument(doc, "PATCH", check.checked);
        setStatus(documentForm, check.checked ? "文档已启用。" : "文档已停用。");
      } catch (error) {
        check.checked = doc.enabled;
        setStatus(documentForm, error.message, true);
      } finally {
        check.disabled = false;
      }
    });
    remove.addEventListener("click", async () => {
      if (!window.confirm("删除文档「" + doc.name + "」？")) return;
      remove.disabled = true;
      try {
        await updateDocument(doc, "DELETE");
        setStatus(documentForm, "文档已删除。");
      } catch (error) {
        setStatus(documentForm, error.message, true);
        remove.disabled = false;
      }
    });
    row.append(main, label, remove);
    list.append(row);
  }
}

$("#document-file").addEventListener("change", async (event) => {
  const file = event.target.files[0];
  if (!file) return;
  if (file.size > 240000) {
    setStatus(documentForm, "文件太大，请分成多个文档。", true);
    event.target.value = "";
    return;
  }
  try {
    const text = new TextDecoder("utf-8", { fatal: true }).decode(await file.arrayBuffer());
    if (text.length > 60000) throw new RangeError("文件太大，请分成多个文档。");
    fillForm(documentForm, { name: file.name, text });
    setStatus(documentForm, "文件已读取，点击添加文档生效。");
  } catch (error) {
    setStatus(documentForm, error instanceof RangeError ? error.message : "无法读取文件，请确认文件使用 UTF-8 编码。", true);
    event.target.value = "";
  }
});

for (const button of document.querySelectorAll("[data-setting]")) {
  button.addEventListener("click", () => {
    for (const item of document.querySelectorAll("[data-setting]")) {
      const active = item === button;
      item.classList.toggle("active", active);
      item.setAttribute("aria-pressed", String(active));
    }
    for (const pane of document.querySelectorAll("[data-settings-pane]")) {
      pane.hidden = pane.dataset.settingsPane !== button.dataset.setting;
    }
  });
}

for (const button of document.querySelectorAll("[data-test]")) {
  button.addEventListener("click", async () => {
    const form = button.closest("form");
    sectionButtons(form, true);
    setStatus(form, "正在测试已保存的配置…");
    try {
      const result = await settingRequest("/test/" + button.dataset.test, "POST");
      setStatus(form, result.message);
    } catch (error) {
      setStatus(form, error.message, true);
    } finally {
      sectionButtons(form, false);
    }
  });
}

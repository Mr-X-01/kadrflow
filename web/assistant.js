"use strict";

const AI_PROVIDERS = {
  local: ["Локально — Ollama / LM Studio", "http://127.0.0.1:11434/v1", ""],
  openai: ["OpenAI", "https://api.openai.com/v1", "gpt-4.1-mini"],
  deepseek: ["DeepSeek", "https://api.deepseek.com/v1", "deepseek-chat"],
  polza: ["Polza.ai", "https://polza.ai/api/v1", "deepseek/deepseek-chat"],
  custom: ["Совместимый API", "", ""]
};

function aiModal(title, body, footer = "") {
  $("#modal").innerHTML = `<div class="modal-backdrop" data-close></div>
    <div class="modal-panel workbench settings-panel ai-panel" role="dialog" aria-modal="true" aria-labelledby="aiTitle">
    <div class="modal-head"><h3 id="aiTitle">${esc(title)}</h3><button class="icon-btn" data-close aria-label="Закрыть">${ICONS.close}</button></div>
    <div class="modal-body settings-body">${body}</div><div class="modal-foot">${footer}</div></div>`;
  $("#modal").classList.remove("hidden");
}

async function openAISettings() {
  let conf;
  try { conf = await api("/api/ai/config"); } catch (error) { toast(error.message, "err"); return; }
  aiModal("Модели и ИИ-помощник", `
    <div class="form-card set-section">
      <label class="toggle"><input id="aiEnabled" type="checkbox" ${conf.enabled ? "checked" : ""}><span class="track"></span><span>Разрешить запросы к модели</span></label>
      <label for="aiProvider">Провайдер</label><select id="aiProvider">${Object.entries(AI_PROVIDERS).map(([key, value]) => `<option value="${key}" ${conf.provider === key ? "selected" : ""}>${esc(value[0])}</option>`).join("")}</select>
      <label for="aiBase">Адрес API</label><input id="aiBase" type="url" value="${esc(conf.base_url)}" placeholder="http://127.0.0.1:1234/v1">
      <p class="set-hint">Ollama: запустите сервер и скачайте модель. Для LM Studio включите Local Server и используйте http://127.0.0.1:1234/v1. Локальный сервер сам выбирает CPU/GPU.</p>
      <label for="aiModel">Модель</label><input id="aiModel" list="aiModelList" value="${esc(conf.model)}" placeholder="Имя модели из сервера"><datalist id="aiModelList"></datalist>
      <label for="aiKey">Ключ API ${conf.has_key ? "(уже сохранён)" : ""}</label><input id="aiKey" type="password" autocomplete="new-password" placeholder="Пустое поле сохраняет прежний ключ">
      <label><input id="aiDeleteKey" type="checkbox"> Удалить сохранённый ключ выбранного адреса</label>
      <p class="set-hint">Ключ хранится в системном хранилище паролей. Облачный провайдер получает только текст запроса и выбранный контекст. Видео не отправляется. Запросы к платным API могут тарифицироваться провайдером.</p>
      <p id="aiStatus" role="status" class="set-hint"></p>
      <button class="btn-ghost" id="aiModels" type="button">Сохранить и получить модели</button>
      <button class="btn-ghost" id="aiTest" type="button">Сохранить и проверить связь</button>
      <button class="btn-ghost" id="aiDiscover" type="button">Найти локальный сервер</button>
    </div>`, '<button class="btn-ghost" data-close>Закрыть</button><button class="btn-primary" id="aiSave">Сохранить</button>');
  $("#aiProvider").addEventListener("change", async () => {
    const provider = $("#aiProvider").value;
    $("#aiKey").value = ""; $("#aiDeleteKey").checked = false;
    try {
      const saved = await api(`/api/ai/config?provider=${encodeURIComponent(provider)}`);
      if (!$("#aiProvider") || $("#aiProvider").value !== provider) return;
      $("#aiBase").value = saved.base_url; $("#aiModel").value = saved.model;
      $("#aiStatus").textContent = saved.has_key ? "Ключ этого провайдера уже сохранён." : "Ключ не сохранён. Локальным серверам он обычно не требуется.";
    } catch (error) { if ($("#aiStatus")) $("#aiStatus").textContent = error.message; }
  });
  async function saveAI() {
    const patch = { enabled: $("#aiEnabled").checked, provider: $("#aiProvider").value,
      base_url: $("#aiBase").value.trim(), model: $("#aiModel").value.trim(), delete_key: $("#aiDeleteKey").checked };
    if ($("#aiKey").value) patch.key = $("#aiKey").value;
    await api("/api/ai/config", {method: "POST", body: JSON.stringify(patch)});
    $("#aiKey").value = ""; $("#aiDeleteKey").checked = false;
  }
  for (const [id, task] of [["aiSave", async () => { await saveAI(); $("#aiStatus").textContent = "Настройки сохранены."; }],
    ["aiModels", async () => { await saveAI(); const data = await api("/api/ai/models"); $("#aiModelList").innerHTML = data.models.map((name) => `<option value="${esc(name)}"></option>`).join(""); $("#aiStatus").textContent = `Доступно моделей: ${data.models.length}. Выберите имя и сохраните.`; }],
    ["aiTest", async () => { await saveAI(); const data = await api("/api/ai/test", {method: "POST"}); $("#aiStatus").textContent = `Связь работает: ${data.reply}`; }],
    ["aiDiscover", async () => { const data = await api("/api/ai/discover", {method: "POST"}); if (!data.servers.length) { $("#aiStatus").textContent = "Локальный сервер не найден. Запустите Ollama или Local Server в LM Studio."; return; } const server = data.servers[0]; $("#aiProvider").value = "local"; $("#aiBase").value = server.base_url; $("#aiModel").value = server.models[0] || ""; $("#aiKey").value = ""; $("#aiDeleteKey").checked = false; $("#aiModelList").innerHTML = server.models.map(name => `<option value="${esc(name)}"></option>`).join(""); $("#aiStatus").textContent = `Найден ${server.name}. Моделей: ${server.models.length}. Сохраните настройки.`; }]]) {
    $("#" + id).addEventListener("click", async (event) => {
      const button = event.currentTarget; button.disabled = true; $("#aiStatus").textContent = "Подождите…";
      try { await task(); } catch (error) { $("#aiStatus").textContent = error.message; } finally { button.disabled = false; }
    });
  }
}

function actionSummary(action) {
  if (action.type === "start_cut") return `Начать нарезку: ${action.url}`;
  const labels = {set_settings: "Изменить кодирование", update_project: "Изменить настройки проекта", rerender_clip: "Изменить и пересобрать клип"};
  const names = {encoder: "кодировщик", aspect: "формат", mode: "кадрирование", cut_pauses: "вырезание пауз", sub_size: "размер субтитров", accent: "цвет", subtitles: "субтитры", start: "начало", end: "конец", title: "название", hook: "хук", caption: "подпись", count: "количество", language: "язык"};
  return `${labels[action.type] || action.type}: ${Object.entries(action.values || {}).map(([key, value]) => `${names[key] || key} — ${typeof value === "boolean" ? (value ? "вкл." : "выкл.") : value}`).join(", ")}`;
}

async function openAssistant() {
  const pid = state.detail?.project?.id || null;
  let proposals = [], undoToken = null;
  aiModal("ИИ-помощник", `
    <p class="set-hint">${pid ? "Контекст: выбранный проект и текст его клипов." : "Контекст: список проектов без видео и личных ключей."} Без модели работают справка и основные команды.</p>
    <button class="btn-ghost" id="assistantSettings" type="button">Настроить модель</button>
    <label class="toggle"><input id="assistantAgent" type="checkbox"><span class="track"></span><span>Агент: выполнять допустимые правки по шагам</span></label>
    <p class="set-hint">До 6 шагов на задание. Агент может менять настройки, пересобирать клипы и запускать нарезку ссылки. История действий и отмена правок показаны ниже.</p>
    <div id="assistantHistory" role="log" aria-live="polite" style="white-space:pre-wrap;overflow-wrap:anywhere;max-height:42vh;overflow:auto"></div>
    <div id="assistantActions"></div><p id="assistantStatus" role="status" class="set-hint"></p>
    <label for="assistantMessage">Задание или вопрос</label><textarea id="assistantMessage" rows="3" maxlength="4000" placeholder="Посоветуй, как улучшить клипы, или: вырежи паузы в этом проекте"></textarea>`,
    '<button class="btn-ghost" id="assistantUndo" hidden>Отменить правки</button><button class="btn-primary" id="assistantSend">Отправить</button>');
  $("#assistantSettings").addEventListener("click", openAISettings);
  function append(label, message) {
    const item = document.createElement("p"); item.textContent = `${label}: ${message}`;
    $("#assistantHistory").appendChild(item); item.scrollIntoView({block: "nearest"});
  }
  async function send(message) {
    const button = $("#assistantSend"); button.disabled = true;
    $("#assistantStatus").textContent = "Обрабатываю запрос…";
    try {
      const agentMode = $("#assistantAgent").checked;
      const data = await api(agentMode ? "/api/ai/agent" : "/api/ai/chat", {method: "POST", body: JSON.stringify({message, project_id: pid})});
      if (!$("#assistantHistory")) return;
      append("Помощник", data.reply);
      for (const step of data.steps || []) {
        append(`Шаг ${step.number}`, step.actions.map(actionSummary).join("; "));
        step.results.forEach(result => append(result.ok ? "Выполнено" : "Ошибка", result.message));
      }
      if (data.undo_token) { undoToken = data.undo_token; $("#assistantUndo").hidden = false; }
      $("#assistantStatus").textContent = `${data.engine}${data.warning ? ` · ${data.warning}` : ""}`;
      proposals = data.actions;
      $("#assistantActions").innerHTML = proposals.length ? `<ol>${proposals.map((action) => `<li>${esc(actionSummary(action))}</li>`).join("")}</ol><button class="btn-primary" id="assistantApply">Выполнить действия</button>` : "";
      $("#assistantApply")?.addEventListener("click", applyActions);
    } catch (error) { if ($("#assistantStatus")) $("#assistantStatus").textContent = error.message; }
    finally { button.disabled = false; }
  }
  async function applyActions(event) {
    const button = event.currentTarget;
    button.disabled = true;
    try {
      const data = await api("/api/ai/apply", {method: "POST", body: JSON.stringify({actions: proposals})});
      if (!$("#assistantHistory")) return;
      data.results.forEach((result) => append(result.ok ? "Выполнено" : "Ошибка", result.message));
      undoToken = data.undo_token; $("#assistantUndo").hidden = !undoToken;
      $("#assistantActions").innerHTML = "";
      $("#assistantStatus").textContent = "Правки проекта влияют на будущую нарезку. Пересборка клипа выполняется в фоне.";
    } catch (error) { if ($("#assistantStatus")) $("#assistantStatus").textContent = error.message; button.disabled = false; }
  }
  $("#assistantSend").addEventListener("click", () => {
    const input = $("#assistantMessage"); const message = input.value.trim(); if (!message) return;
    append("Вы", message); input.value = ""; send(message);
  });
  $("#assistantUndo").addEventListener("click", async (event) => {
    const button = event.currentTarget;
    button.disabled = true;
    try { await api("/api/ai/undo", {method: "POST", body: JSON.stringify({token: undoToken})}); if ($("#assistantHistory")) append("Помощник", "Правки отменены."); button.hidden = true; }
    catch (error) { if ($("#assistantStatus")) $("#assistantStatus").textContent = error.message; }
    finally { button.disabled = false; }
  });
  $("#assistantMessage").focus();
}

$("#assistantBtn")?.addEventListener("click", openAssistant);

async function openSpeechModels() {
  aiModal("Распознавание речи — Whisper", `<p class="set-hint">Модели распознают речь локально. Tiny/Base быстрее; Medium/Large требуют больше памяти. Скачивание выполняется только по кнопке. Во время обработки менять модель нельзя.</p><label for="speechEngine">Движок</label><select id="speechEngine"><option value="auto">Авто: whisper.cpp, если установлен, иначе faster-whisper</option><option value="faster-whisper">faster-whisper · CPU / NVIDIA CUDA</option><option value="whisper.cpp">whisper.cpp · Metal / Vulkan / CPU</option></select><button class="btn-ghost" id="speechEngineSave">Выбрать движок</button><div id="speechModels"></div><p id="speechStatus" role="status" class="set-hint"></p>`, '<button class="btn-ghost" data-close>Закрыть</button>');
  const root = $("#speechModels");
  let busy = false;
  let initial = true;
  $("#speechEngineSave").addEventListener("click", async event => {
    const button=event.currentTarget;button.disabled=true;
    try { await api("/api/models/engine", {method:"POST",body:JSON.stringify({engine:$("#speechEngine").value})}); $("#speechStatus").textContent="Движок выбран."; }
    catch(error) { if($("#speechStatus"))$("#speechStatus").textContent=error.message; }
    finally {button.disabled=false;}
  });
  async function refresh() {
    if (!root.isConnected || busy) return;
    try {
      const data = await api("/api/models");
      if (!root.isConnected) return;
      if(initial) { $("#speechEngine").value=data.engine;initial=false; }
      root.innerHTML = data.models.map(item => `<div class="form-card set-section"><b>${esc(item.name)}${item.name===data.selected?" · выбрана":""}</b><p class="set-hint">faster-whisper: ${item.error?esc(item.error):({queued:"В очереди",downloading:"Скачивание…",ready:"Готова"}[item.status] || (item.cached?"Скачана":"Не скачана"))}<br>whisper.cpp GGML: ${item.cpp_status?.error?esc(item.cpp_status.error):({queued:"В очереди",downloading:"Скачивание…",ready:"Готова"}[item.cpp_status?.status] || (item.cpp_cached?"Скачана":"Не скачана"))}</p><button class="btn-ghost" data-model="${esc(item.name)}" data-kind="select" ${(item.name===data.selected||(!item.cached&&!(data.cpp_available&&item.cpp_cached)))?"disabled":""}>Выбрать</button><button class="btn-ghost" data-model="${esc(item.name)}" data-kind="download" ${(item.cached||["queued","downloading"].includes(item.status))?"disabled":""}>Скачать faster-whisper</button><button class="btn-ghost" data-model="${esc(item.name)}" data-kind="download-cpp" ${(item.cpp_cached||["queued","downloading"].includes(item.cpp_status?.status))?"disabled":""}>Скачать GGML</button></div>`).join("");
      root.querySelectorAll("button").forEach(button => button.addEventListener("click", async () => {
        busy=true; button.disabled=true;
        try { const result=await api(`/api/models/${button.dataset.kind}`, {method:"POST",body:JSON.stringify({name:button.dataset.model})}); if ($("#speechStatus")) $("#speechStatus").textContent=result.environment_override?"Модель задана переменной KADRFLOW_WHISPER; изменение будет доступно после её удаления.":button.dataset.kind==="select"?"Модель выбрана.":"Модель поставлена в очередь скачивания."; }
        catch(error) { if ($("#speechStatus")) $("#speechStatus").textContent=error.message; }
        finally { busy=false; refresh(); }
      }));
    } catch(error) { if ($("#speechStatus")) $("#speechStatus").textContent=error.message; }
  }
  await refresh();
  const interval=setInterval(()=>{if(!root.isConnected)clearInterval(interval);else refresh();},2000);
}

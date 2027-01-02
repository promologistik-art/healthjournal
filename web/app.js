const API_BASE = "/v1/";
const STORAGE = {
  installationId: "hj.web.installation_id",
  installationSecret: "hj.web.installation_secret",
  session: "hj.web.session",
  theme: "hj.web.theme"
};

const SITE_VERSION = "1.0.0";
const APP_VERSION = "1.0.0";
let deferredInstallPrompt = null;

const state = {
  page: "home",
  theme: localStorage.getItem(STORAGE.theme) === "green" ? "green" : "dark",
  session: null,
  measurements: [],
  medications: [],
  medicationEntries: [],
  sequence: 0,
  syncing: false,
  error: "",
  notice: "",
  period: 30,
  linkedIdentities: [],
  telegramConfig: null,
  accountSettingsLoaded: false,
  accountSettingsLoading: false,
  telegramMode: "none",
  telegramBusy: false,
  offlineQueue: []
};

const $ = (selector, root = document) => root.querySelector(selector);
const escapeHtml = value => String(value ?? "").replace(/[&<>"']/g, char => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
})[char]);
const uuid = () => crypto.randomUUID();
const isoNow = () => new Date().toISOString();
const localDateTime = () => {
  const date = new Date();
  date.setMinutes(date.getMinutes() - date.getTimezoneOffset());
  return date.toISOString().slice(0, 16);
};
const formatDate = value => value ? new Intl.DateTimeFormat("ru-RU", {
  day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit"
}).format(new Date(value)) : "—";
const formatDay = value => value ? new Intl.DateTimeFormat("ru-RU", {
  day: "numeric", month: "short"
}).format(new Date(value)) : "—";
const number = value => value === null || value === undefined || value === "" ? "—" : String(value).replace(".", ",");
const todayGreeting = () => {
  const hour = new Date().getHours();
  return hour < 6 ? "Доброй ночи" : hour < 12 ? "Доброе утро" : hour < 18 ? "Добрый день" : "Добрый вечер";
};
const sortNewest = (a, b, field) => new Date(b[field]) - new Date(a[field]);

function randomSecret() {
  const bytes = crypto.getRandomValues(new Uint8Array(48));
  return Array.from(bytes, byte => byte.toString(16).padStart(2, "0")).join("");
}

function createInstallationIdentity() {
  return { installation_id: uuid(), installation_secret: randomSecret() };
}

function saveInstallationIdentity(identity) {
  localStorage.setItem(STORAGE.installationId, identity.installation_id);
  localStorage.setItem(STORAGE.installationSecret, identity.installation_secret);
}

function getInstallation() {
  let installationId = localStorage.getItem(STORAGE.installationId);
  let installationSecret = localStorage.getItem(STORAGE.installationSecret);
  if (!installationId || !installationSecret) {
    const identity = createInstallationIdentity();
    saveInstallationIdentity(identity);
    installationId = identity.installation_id;
    installationSecret = identity.installation_secret;
  }
  return { installation_id: installationId, installation_secret: installationSecret };
}

async function rawRequest(path, options = {}) {
  const headers = new Headers(options.headers || {});
  if (options.body && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  const response = await fetch(API_BASE + path, { ...options, headers });
  if (response.status === 204) return null;
  const text = await response.text();
  let payload = null;
  try { payload = text ? JSON.parse(text) : null; } catch { payload = text; }
  if (!response.ok) {
    const message = payload?.detail || payload?.message || `HTTP ${response.status}`;
    throw new Error(typeof message === "string" ? message : JSON.stringify(message));
  }
  return payload;
}

function saveSession(session) {
  state.session = session;
  localStorage.setItem(STORAGE.session, JSON.stringify(session));
}
function localKey(kind) { return `hj.web.${kind}.${state.session?.account_id || "unbound"}`; }
function persistLocalData() {
  if (!state.session?.account_id) return;
  try {
    localStorage.setItem(localKey("cache"), JSON.stringify({
      sequence: state.sequence, measurements: state.measurements,
      medications: state.medications, medicationEntries: state.medicationEntries
    }));
    localStorage.setItem(localKey("queue"), JSON.stringify(state.offlineQueue));
  } catch { state.error = "Не удалось сохранить локальную копию. Освободите место в браузере."; }
}
function restoreLocalData() {
  if (!state.session?.account_id) return;
  try {
    const data = JSON.parse(localStorage.getItem(localKey("cache")) || "null");
    if (data) {
      state.sequence = Number(data.sequence || 0);
      state.measurements = data.measurements || [];
      state.medications = data.medications || [];
      state.medicationEntries = data.medicationEntries || [];
    }
    state.offlineQueue = JSON.parse(localStorage.getItem(localKey("queue")) || "[]");
  } catch { state.error = "Локальный кэш не удалось прочитать. Данные не удалены."; }
}
function isNetworkError(error) {
  return !navigator.onLine || error instanceof TypeError ||
    /Failed to fetch|NetworkError|Load failed/i.test(error?.message || "");
}
function enqueueOffline(item) {
  const idx = state.offlineQueue.findIndex(x => x.entity_type === item.entity_type && x.entity_id === item.entity_id);
  if (idx >= 0 && state.offlineQueue[idx].operation === "push" && item.operation !== "delete") {
    state.offlineQueue[idx].payload = { ...state.offlineQueue[idx].payload, ...item.payload };
  } else if (idx >= 0 && state.offlineQueue[idx].operation === "push" && item.operation === "delete") {
    state.offlineQueue.splice(idx, 1);
  } else if (idx >= 0) state.offlineQueue[idx] = { ...state.offlineQueue[idx], ...item };
  else state.offlineQueue.push(item);
  persistLocalData();
}

async function refreshSession() {
  const session = state.session || JSON.parse(localStorage.getItem(STORAGE.session) || "null");
  if (!session?.refresh_token) return false;
  try {
    const refreshed = await rawRequest("auth/refresh", {
      method: "POST",
      body: JSON.stringify({ refresh_token: session.refresh_token })
    });
    saveSession(refreshed);
    return true;
  } catch {
    return false;
  }
}

async function api(path, options = {}, retry = true) {
  const headers = new Headers(options.headers || {});
  if (state.session?.access_token) headers.set("Authorization", `Bearer ${state.session.access_token}`);
  try {
    return await rawRequest(path, { ...options, headers });
  } catch (error) {
    if (retry && /HTTP 401/.test(error.message)) {
      if (await refreshSession()) return api(path, options, false);
      await bootstrap();
      return api(path, options, false);
    }
    throw error;
  }
}

async function bootstrap() {
  const saved = JSON.parse(localStorage.getItem(STORAGE.session) || "null");
  if (saved) {
    state.session = saved;
    if (await refreshSession()) return;
  }
  if (saved) return;
  const installation = getInstallation();
  const session = await rawRequest("accounts/anonymous", {
    method: "POST",
    body: JSON.stringify({ ...installation, device_name: `Web · ${navigator.userAgent.includes("Mobile") ? "Mobile" : "Desktop"}` })
  });
  saveSession(session);
}

function applyChange(change) {
  const collections = {
    measurement: state.measurements,
    medication: state.medications,
    medication_entry: state.medicationEntries
  };
  const collection = collections[change.entity_type];
  if (!collection) return;
  const index = collection.findIndex(item => item.id === change.entity_id);
  if (change.operation === "delete" || !change.data || change.data.deleted_at) {
    if (index >= 0) collection.splice(index, 1);
    return;
  }
  const item = { ...change.data, id: change.entity_id };
  if (index >= 0) collection[index] = item;
  else collection.push(item);
}

async function syncAll() {
  if (state.syncing) return;
  state.syncing = true;
  state.error = "";
  render();
  try {
    await flushOfflineQueue();
    let cursor = state.sequence;
    let more = true;
    while (more) {
      const page = await api(`sync/pull?after_sequence=${cursor}&limit=200`);
      for (const change of page.changes || []) applyChange(change);
      persistLocalData();
      cursor = page.next_sequence ?? cursor;
      more = Boolean(page.has_more);
      state.sequence = cursor;
    }
    await api("sync/ack", { method: "POST", body: JSON.stringify({ sequence: cursor }) });
    persistLocalData();
    state.notice = state.offlineQueue.length ? `Ожидают отправки: ${state.offlineQueue.length}` : "Данные синхронизированы";
  } catch (error) {
    persistLocalData();
    state.error = isNetworkError(error) ? "Нет соединения. Локальные изменения сохранены и будут отправлены после восстановления связи." : `Не удалось синхронизировать данные: ${error.message}`;
  } finally {
    state.syncing = false;
    render();
  }
}

async function pushMutation(entityType, entityId, payload, operation = "upsert", baseRevision = null) {
  const mutation = { operation_id: uuid(), entity_type: entityType, entity_id: entityId,
    operation, base_revision: baseRevision, payload };
  if (!navigator.onLine) {
    applyLocalMutation(mutation);
    enqueueOffline({ ...mutation, operation: "push" });
    return;
  }
  try {
  const result = await api("sync/push", {
    method: "POST",
    body: JSON.stringify({
      mutations: [{
        operation_id: mutation.operation_id,
        entity_type: entityType,
        entity_id: entityId,
        operation,
        base_revision: baseRevision,
        payload
      }]
    })
  });
  const status = result?.results?.[0]?.status;
  if (status === "conflict") throw new Error("Обнаружен конфликт данных. Запись не перезаписана; обновите данные и повторите действие.");
  if (!["accepted", "duplicate"].includes(status)) throw new Error(`Сервер не принял запись (${status || "unknown"})`);
  await syncAll();
  } catch (error) {
    if (!isNetworkError(error)) throw error;
    applyLocalMutation(mutation);
    enqueueOffline({ ...mutation, operation: "push" });
    state.notice = "Нет сети. Запись сохранена на устройстве.";
  }
}
function applyLocalMutation(m) {
  const list = m.entity_type === "measurement" ? state.measurements : m.entity_type === "medication" ? state.medications : state.medicationEntries;
  const i = list.findIndex(x => x.id === m.entity_id);
  if (m.operation === "delete") { if (i >= 0) list.splice(i,1); }
  else {
    const item = { ...m.payload, id: m.entity_id, revision: m.base_revision || 0 };
    if (i >= 0) list[i] = item; else list.unshift(item);
  }
  persistLocalData();
}
async function flushOfflineQueue() {
  if (!navigator.onLine) return;
  for (const m of [...state.offlineQueue]) {
    if (m.operation === "push") {
      const r = await api("sync/push", { method: "POST", body: JSON.stringify({mutations:[{
        operation_id:m.operation_id, entity_type:m.entity_type, entity_id:m.entity_id,
        operation:m.base_revision === null ? "upsert" : m.operation, base_revision:m.base_revision, payload:m.payload
      }]}) });
      const status = r?.results?.[0]?.status;
      if (status === "conflict") throw new Error("Конфликт синхронизации: локальная версия сохранена.");
      if (!["accepted","duplicate"].includes(status)) throw new Error("Сервер не принял локальную запись.");
    } else {
      const path = m.entity_type === "measurement" ? `measurements/${m.entity_id}`
        : m.entity_type === "medication_entry" ? `medication-entries/${m.entity_id}`
        : `medications/${m.entity_id}`;
      const revisionQuery = m.entity_type === "medication" ? "" : `?expected_revision=${m.base_revision}`;
      await api(`${path}${revisionQuery}`, {
        method: m.operation === "delete" ? "DELETE" : "PATCH",
        ...(m.operation === "patch" ? {body:JSON.stringify(m.payload)} : {})
      });
    }
    state.offlineQueue = state.offlineQueue.filter(x => x.operation_id !== m.operation_id);
    persistLocalData();
  }
}
function queuePatch(type,id,payload,revision,operation="patch") {
  enqueueOffline({operation_id:uuid(),entity_type:type,entity_id:id,operation,base_revision:revision,payload});
}

function navItem(id, label, icon) {
  return `<button class="nav-item ${state.page === id ? "active" : ""}" data-page="${id}">
    <span class="nav-icon">${icon}</span><span>${label}</span>
  </button>`;
}

function shell(content) {
  return `
    <div class="app-shell" data-theme="${state.theme}">
      <aside class="sidebar">
        <div class="brand"><div class="brand-mark">H</div><div><strong>HealthJournal</strong><small>Личный дневник здоровья</small></div></div>
        <div class="nav-caption">ДНЕВНИК</div>
        <nav class="side-nav">
          ${navItem("home", "Обзор", "⌂")}
          ${navItem("pressure", "Давление", "♥")}
          ${navItem("glucose", "Глюкоза", "◉")}
          ${navItem("medications", "Медикаменты", "✚")}
          ${navItem("reports", "Отчёты", "▤")}
        </nav>
        <div class="sidebar-bottom"><button class="theme-button account-nav-button" data-page="account"><span>◎</span>Аккаунт</button>
          <div class="sync-card"><span class="status-dot ${state.syncing ? "busy" : "ok"}"></span><div><strong>${state.syncing ? "Синхронизация…" : "Облачная синхронизация"}</strong><small>${navigator.onLine ? "Онлайн" : "Офлайн"} · ${state.offlineQueue.length} в очереди</small></div></div>
          <button class="theme-button" data-action="theme"><span>${state.theme === "dark" ? "◉" : "◐"}</span>${state.theme === "dark" ? "Зелёная" : "Тёмно-золотая"}</button>
        </div>
      </aside>
      <main class="main-area">
        <header class="topbar">
          <div class="mobile-brand"><div class="brand-mark">H</div><strong>HealthJournal</strong></div>
          <div class="topbar-meta"><div class="version-meta"><span>Сайт v${SITE_VERSION}</span><span>Приложение v${APP_VERSION}</span></div><span class="live-dot"></span><span>${state.syncing ? "Синхронизация" : state.offlineQueue.length ? `${state.offlineQueue.length} ожидают отправки` : navigator.onLine ? "Данные обновлены" : "Офлайн"}</span><button class="theme-button mobile-theme" title="Переключить цветовую тему" data-action="theme"><span>${state.theme === "dark" ? "◉" : "◐"}</span>${state.theme === "dark" ? "Зелёная" : "Тёмно-золотая"}</button><button class="account-top-button" data-page="account"><span aria-hidden="true">◎</span><span>Аккаунт</span></button><button class="icon-button" title="Синхронизировать" data-action="sync">↻</button></div>
        </header>
        <section class="page-content">
          ${state.error ? `<div class="alert error">${escapeHtml(state.error)}<button data-action="dismiss">×</button></div>` : ""}
          ${state.notice ? `<div class="alert success">${escapeHtml(state.notice)}<button data-action="dismiss">×</button></div>` : ""}
          ${content}
          <footer class="footer-note">HealthJournal · Личный дневник, не заменяет консультацию врача</footer>
        </section>
      </main>
      <nav class="mobile-nav">
        ${navItem("home", "Обзор", "⌂")}
        ${navItem("pressure", "Давление", "♥")}
        ${navItem("glucose", "Глюкоза", "◉")}
        ${navItem("medications", "Лекарства", "✚")}
        ${navItem("reports", "Отчёты", "▤")}
        ${navItem("account", "Аккаунт", "◎")}
      </nav>
    </div>`;
}

function pageHeading(eyebrow, title, description, action = "") {
  return `<div class="page-heading"><div><div class="eyebrow">${eyebrow}</div><h1>${title}</h1><p>${description}</p></div>${action}</div>`;
}

function emptyState(icon, title, description) {
  return `<div class="empty-state"><div class="empty-icon">${icon}</div><strong>${title}</strong><p>${description}</p></div>`;
}

function metricCard(label, value, unit, icon, tone, hint) {
  return `<article class="metric-card"><div class="metric-top"><span>${label}</span><span class="metric-icon ${tone}">${icon}</span></div><div class="metric-value">${value}<small>${unit}</small></div><div class="metric-hint">${hint}</div></article>`;
}

function measurementLabel(item) {
  if (item.kind === "pressure") return `<strong>${number(item.systolic)}/${number(item.diastolic)}</strong><span>мм рт. ст.${item.pulse ? ` · пульс ${item.pulse}` : ""}</span>`;
  return `<strong>${number(item.value)}</strong><span>${item.unit === "mg_dl" ? "мг/дл" : "ммоль/л"}</span>`;
}

function recentRow(item) {
  const pressure = item.kind === "pressure";
  return `<div class="record-row"><div class="record-symbol ${pressure ? "pressure" : "glucose"}">${pressure ? "♥" : "◉"}</div><div class="record-main"><strong>${pressure ? "Артериальное давление" : "Глюкоза"}</strong><small>${formatDate(item.measured_at)}</small></div><div class="record-value">${measurementLabel(item)}</div></div>`;
}

function homePage() {
  const pressure = state.measurements.filter(item => item.kind === "pressure").sort((a,b)=>sortNewest(a,b,"measured_at"))[0];
  const glucose = state.measurements.filter(item => item.kind === "glucose").sort((a,b)=>sortNewest(a,b,"measured_at"))[0];
  const recent = [...state.measurements].sort((a,b)=>sortNewest(a,b,"measured_at")).slice(0,5);
  const medsToday = state.medicationEntries.filter(item => new Date(item.taken_at).toDateString() === new Date().toDateString()).length;
  return `
    ${pageHeading("ВАШЕ ЗДОРОВЬЕ", todayGreeting(), "Ваши показатели и записи в одном месте.", '<button class="button primary" data-page="pressure">＋ Добавить запись</button>')}
    <div class="welcome-banner"><div class="welcome-copy"><span class="banner-kicker">HEALTHJOURNAL</span><h2>Внимание к себе —<br>это хорошая привычка.</h2><p>Фиксируйте показатели, следите за динамикой и храните историю.</p></div><div class="banner-action"><button class="button primary install-button" data-action="install-app">Скачать HealthJournal</button></div></div>
    <div class="section-title"><div><h2>Последние показатели</h2><p>Самые свежие записи в дневнике</p></div></div>
    <div class="metrics-grid">
      ${metricCard("Артериальное давление", pressure ? `${number(pressure.systolic)}<i>/</i>${number(pressure.diastolic)}` : "—", pressure ? "мм рт. ст." : "пока нет записей", "♥", "mint", pressure ? formatDate(pressure.measured_at) : "Добавьте первое измерение")}
      ${metricCard("Уровень глюкозы", glucose ? number(glucose.value) : "—", glucose ? (glucose.unit === "mg_dl" ? "мг/дл" : "ммоль/л") : "пока нет записей", "◉", "violet", glucose ? formatDate(glucose.measured_at) : "Добавьте первое измерение")}
      ${metricCard("Приём медикаментов", String(medsToday), "сегодня", "✚", "amber", "Записей о приёме за сегодня")}
    </div>
    <div class="section-title section-gap"><div><h2>Недавняя активность</h2><p>История измерений</p></div><button class="text-button" data-page="reports">Вся история →</button></div>
    <section class="panel record-list">${recent.length ? recent.map(recentRow).join("") : emptyState("⌁","Записей пока нет","Добавьте первое измерение — здесь появится ваша история.")}</section>
    <div class="privacy-note"><span>⌑</span><div><strong>Профиль этого браузера</strong><p>Пока веб-клиент и Android используют разные анонимные профили. Общая история появится после подключения привязки аккаунта. Приложение не ставит диагнозы и не заменяет врача.</p></div></div>
  `;
}

function measurementCard(item) {
  const pressure = item.kind === "pressure";
  return `<article class="history-card"><div class="history-top"><div class="record-symbol ${pressure ? "pressure" : "glucose"}">${pressure ? "♥" : "◉"}</div><span class="history-date">${formatDate(item.measured_at)}</span></div><div class="history-reading">${measurementLabel(item)}</div>${item.comment ? `<p class="history-comment">${escapeHtml(item.comment)}</p>` : ""}<div class="record-actions"><button class="text-button" data-action="edit-measurement" data-id="${item.id}">Изменить</button><button class="text-button danger-text" data-action="delete-measurement" data-id="${item.id}">Удалить</button></div></article>`;
}

function pressurePage() {
  const items = state.measurements.filter(item=>item.kind==="pressure").sort((a,b)=>sortNewest(a,b,"measured_at"));
  return `
    ${pageHeading("ДНЕВНИК ИЗМЕРЕНИЙ","Артериальное давление","Записывайте давление и пульс, чтобы наблюдать историю.")}
    <section class="panel form-panel"><div class="panel-heading"><div><h2>Новое измерение</h2><p>Все поля, кроме комментария, обязательны</p></div><span class="form-badge mint">♥ Давление</span></div>
      <form id="pressure-form" class="entry-form">
        <label>Систолическое давление <span>мм рт. ст.</span><input name="systolic" type="number" min="40" max="300" required placeholder="120"></label>
        <label>Диастолическое давление <span>мм рт. ст.</span><input name="diastolic" type="number" min="20" max="200" required placeholder="80"></label>
        <label>Пульс <span>уд/мин · необязательно</span><input name="pulse" type="number" min="20" max="250" placeholder="70"></label>
        <label>Дата и время<input name="measured_at" type="datetime-local" value="${localDateTime()}" required></label>
        <label class="wide">Комментарий <span>необязательно</span><textarea name="comment" rows="2" placeholder="Самочувствие, обстоятельства измерения…"></textarea></label>
        <div class="form-actions"><span class="muted">Запись сохранится в вашем облачном дневнике.</span><button class="button primary" type="submit">Сохранить измерение</button></div>
      </form>
    </section>
    <div class="section-title section-gap"><div><h2>История давления</h2><p>${items.length} ${plural(items.length,"запись","записи","записей")}</p></div></div>
    <div class="history-grid">${items.length ? items.map(measurementCard).join("") : emptyState("♥","Пока нет измерений","Добавьте первое измерение с помощью формы выше.")}</div>
  `;
}

function glucosePage() {
  const items = state.measurements.filter(item=>item.kind==="glucose").sort((a,b)=>sortNewest(a,b,"measured_at"));
  return `
    ${pageHeading("ДНЕВНИК ИЗМЕРЕНИЙ","Глюкоза крови","Фиксируйте значение, единицы и контекст измерения.")}
    <section class="panel form-panel"><div class="panel-heading"><div><h2>Новое измерение</h2><p>Выберите единицы, используемые вашим прибором</p></div><span class="form-badge violet">◉ Глюкоза</span></div>
      <form id="glucose-form" class="entry-form">
        <label>Значение<input name="value" type="number" min="0.1" max="2000" step="0.1" required placeholder="5,4"></label>
        <label>Единицы измерения<select name="unit"><option value="mmol_l">ммоль/л</option><option value="mg_dl">мг/дл</option></select></label>
        <label>Контекст измерения<select name="measurement_context"><option value="">Не указано</option><option value="fasting">Натощак</option><option value="before_meal">До еды</option><option value="after_meal">После еды</option><option value="two_hours_after_meal">Через 2 часа после еды</option><option value="before_sleep">Перед сном</option><option value="other">Другое</option></select></label>
        <label>Дата и время<input name="measured_at" type="datetime-local" value="${localDateTime()}" required></label>
        <label class="wide">Комментарий <span>необязательно</span><textarea name="comment" rows="2" placeholder="Например, что ел или как себя чувствовал…"></textarea></label>
        <div class="form-actions"><span class="muted">История доступна только в вашем аккаунте.</span><button class="button primary" type="submit">Сохранить измерение</button></div>
      </form>
    </section>
    <div class="section-title section-gap"><div><h2>История глюкозы</h2><p>${items.length} ${plural(items.length,"запись","записи","записей")}</p></div></div>
    <div class="history-grid">${items.length ? items.map(measurementCard).join("") : emptyState("◉","Пока нет измерений","Добавьте первое значение с помощью формы выше.")}</div>
  `;
}

function plural(count, one, few, many) {
  const n = Math.abs(count) % 100, last = n % 10;
  if (n > 10 && n < 20) return many;
  if (last > 1 && last < 5) return few;
  if (last === 1) return one;
  return many;
}

function medicationsPage() {
  const meds = state.medications.slice().sort((a,b)=>a.name.localeCompare(b.name,"ru"));
  const entries = state.medicationEntries.slice().sort((a,b)=>sortNewest(a,b,"taken_at")).slice(0,20);
  return `
    ${pageHeading("СПИСОК И ПРИЁМ","Медикаменты","Ведите список препаратов и отдельно фиксируйте каждый приём.")}
    <div class="two-panels">
      <section class="panel form-panel"><div class="panel-heading"><div><h2>Добавить препарат</h2><p>Создайте запись в своём списке</p></div><span class="form-badge amber">✚ Список</span></div>
        <form id="medication-form" class="stack-form">
          <label>Название препарата<input name="name" maxlength="200" required placeholder="Название"></label>
          <label>Форма <span>необязательно</span><input name="form" placeholder="Таблетки, раствор…"></label>
          <label>Единица дозы <span>необязательно</span><input name="default_dose_unit" placeholder="мг, мл, ед."></label>
          <label>Комментарий <span>необязательно</span><textarea name="notes" rows="2" placeholder="Заметка о препарате"></textarea></label>
          <button class="button primary" type="submit">Добавить в список</button>
        </form>
      </section>
      <section class="panel form-panel"><div class="panel-heading"><div><h2>Записать приём</h2><p>Фиксируйте факт приёма и дозу</p></div><span class="form-badge mint">✓ Приём</span></div>
        ${meds.length ? `<form id="intake-form" class="stack-form">
          <label>Препарат<select name="medication_id" required>${meds.map(m=>`<option value="${escapeHtml(m.id)}">${escapeHtml(m.name)}</option>`).join("")}</select></label>
          <label>Доза <span>необязательно</span><input name="dose" type="number" min="0.001" step="0.001" placeholder="Например, 1 или 10"></label>
          <label>Единица дозы <span>необязательно</span><input name="dose_unit" placeholder="мг, мл, ед."></label>
          <label>Дата и время<input name="taken_at" type="datetime-local" value="${localDateTime()}" required></label>
          <label>Комментарий <span>необязательно</span><textarea name="comment" rows="2" placeholder="Дополнительная информация"></textarea></label>
          <button class="button primary" type="submit">Сохранить приём</button>
        </form>` : emptyState("✚","Сначала добавьте препарат","После этого здесь появится форма записи о приёме.")}
      </section>
    </div>
    <div class="section-title section-gap"><div><h2>Мой список</h2><p>${meds.length} ${plural(meds.length,"препарат","препарата","препаратов")}</p></div></div>
    <section class="panel record-list">${meds.length ? meds.map(m=>`<div class="record-row"><div class="record-symbol medication">✚</div><div class="record-main"><strong>${escapeHtml(m.name)}</strong><small>${escapeHtml([m.form,m.default_dose_unit].filter(Boolean).join(" · ") || "Без дополнительных сведений")}</small></div><div class="record-actions"><button class="text-button" data-action="edit-medication" data-id="${m.id}">Изменить</button><button class="text-button danger-text" data-action="delete-medication" data-id="${m.id}">Архивировать</button></div></div>`).join("") : emptyState("✚","Список пока пуст","Добавьте препарат в форме выше.")}</section>
    <div class="section-title section-gap"><div><h2>История приёма</h2><p>Последние записи</p></div></div>
    <section class="panel record-list">${entries.length ? entries.map(e=>`<div class="record-row"><div class="record-symbol medication">✓</div><div class="record-main"><strong>${escapeHtml(e.medication_name_snapshot || "Препарат")}</strong><small>${formatDate(e.taken_at)}${e.comment ? " · "+escapeHtml(e.comment) : ""}</small></div><div class="record-value"><strong>${e.dose ? number(e.dose) : "—"}</strong><span>${escapeHtml(e.dose_unit || "")}</span></div><div class="record-actions"><button class="text-button" data-action="edit-entry" data-id="${e.id}">Изменить</button><button class="text-button danger-text" data-action="delete-entry" data-id="${e.id}">Удалить</button></div></div>`).join("") : emptyState("✓","Приём ещё не записан","Сохранённые приёмы появятся здесь.")}</section>
  `;
}

function xmlEscape(value) {
  return String(value ?? "")
    .replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F]/g, "")
    .replace(/[&<>"']/g, char => ({
      "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&apos;"
    })[char]);
}

function exportExcelReport() {
  const since = state.period === 0 ? 0 : Date.now() - state.period * 86400000;
  const measurements = state.measurements
    .filter(item => new Date(item.measured_at).getTime() >= since)
    .sort((a,b) => new Date(b.measured_at) - new Date(a.measured_at));

  const samaraParts = value => {
    const parts = new Intl.DateTimeFormat("en-GB", {
      timeZone: "Europe/Samara", year: "numeric", month: "2-digit", day: "2-digit",
      hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23"
    }).formatToParts(new Date(value));
    return Object.fromEntries(parts.map(part => [part.type, part.value]));
  };
  const dateTime = value => {
    const p = samaraParts(value);
    return { date: p.day + "-" + p.month + "-" + p.year, time: p.hour + ":" + p.minute + ":" + p.second };
  };
  const legacyMeta = comment => {
    const lines = String(comment || "").split(/\r?\n/);
    let period = "", insulin = "";
    const remaining = [];
    for (const line of lines) {
      const periodMatch = line.match(/^Период:\s*(.*)$/i);
      const insulinMatch = line.match(/^Инсулин:\s*([\d.,]+)\s*ед\.?$/i);
      if (periodMatch) period = periodMatch[1].trim();
      else if (insulinMatch) insulin = insulinMatch[1].replace(",", ".");
      else if (line.trim() && !/^Тип измерения Telegram-бота:/i.test(line.trim())) remaining.push(line.trim());
    }
    return { period, insulin, comment: remaining.join("\n") };
  };
  const pressureRows = measurements.filter(item => item.kind === "pressure").map(item => {
    const dt = dateTime(item.measured_at), meta = legacyMeta(item.comment);
    return [dt.date, dt.time, meta.period, item.systolic, item.diastolic, item.pulse ?? "", meta.comment];
  });
  const glucoseRows = measurements.filter(item => item.kind === "glucose").map(item => {
    const dt = dateTime(item.measured_at), meta = legacyMeta(item.comment);
    return [dt.date, dt.time, meta.period, Number(item.value), meta.comment, meta.insulin ? Number(meta.insulin) : ""];
  });

  const encoder = new TextEncoder();
  const crc32 = bytes => {
    let crc = -1;
    for (const byte of bytes) {
      crc ^= byte;
      for (let bit = 0; bit < 8; bit++) crc = (crc >>> 1) ^ (crc & 1 ? 0xedb88320 : 0);
    }
    return (crc ^ -1) >>> 0;
  };
  const u16 = value => [value & 255, (value >>> 8) & 255];
  const u32 = value => [value & 255, (value >>> 8) & 255, (value >>> 16) & 255, (value >>> 24) & 255];
  const joinBytes = chunks => {
    const size = chunks.reduce((sum, chunk) => sum + chunk.length, 0);
    const result = new Uint8Array(size);
    let offset = 0;
    for (const chunk of chunks) { result.set(chunk, offset); offset += chunk.length; }
    return result;
  };
  const zipStore = files => {
    const local = [], central = [];
    let offset = 0;
    for (const [name, content] of files) {
      const filename = encoder.encode(name), data = encoder.encode(content), crc = crc32(data);
      const header = new Uint8Array([
        ...u32(0x04034b50), ...u16(20), ...u16(0x0800), ...u16(0),
        ...u16(0), ...u16(0), ...u32(crc), ...u32(data.length), ...u32(data.length),
        ...u16(filename.length), ...u16(0)
      ]);
      local.push(header, filename, data);
      const directory = new Uint8Array([
        ...u32(0x02014b50), ...u16(20), ...u16(20), ...u16(0x0800), ...u16(0),
        ...u16(0), ...u16(0), ...u32(crc), ...u32(data.length), ...u32(data.length),
        ...u16(filename.length), ...u16(0), ...u16(0), ...u16(0), ...u16(0), ...u32(0), ...u32(offset)
      ]);
      central.push(directory, filename);
      offset += header.length + filename.length + data.length;
    }
    const centralBytes = joinBytes(central);
    const end = new Uint8Array([
      ...u32(0x06054b50), ...u16(0), ...u16(0), ...u16(files.length), ...u16(files.length),
      ...u32(centralBytes.length), ...u32(offset), ...u16(0)
    ]);
    return joinBytes([...local, centralBytes, end]);
  };
  const cellXml = (value, ref, style = "") => {
    const styleAttr = style ? ' s="' + style + '"' : "";
    if (typeof value === "number" && Number.isFinite(value)) return '<c r="' + ref + '"' + styleAttr + '><v>' + value + '</v></c>';
    return '<c r="' + ref + '" t="inlineStr"' + styleAttr + '><is><t xml:space="preserve">' + xmlEscape(value ?? "") + '</t></is></c>';
  };
  const columnName = index => {
    let value = index + 1, name = "";
    while (value > 0) { const rem = (value - 1) % 26; name = String.fromCharCode(65 + rem) + name; value = Math.floor((value - 1) / 26); }
    return name;
  };
  const worksheet = (headers, rows, widths) => {
    const allRows = [headers, ...rows];
    const cols = widths.map((width, index) => '<col min="' + (index + 1) + '" max="' + (index + 1) + '" width="' + width + '" customWidth="1"/>').join("");
    const sheetRows = allRows.map((row, rowIndex) => '<row r="' + (rowIndex + 1) + '"' + (rowIndex === 0 ? ' ht="20" customHeight="1"' : "") + '>' +
      row.map((value, colIndex) => cellXml(value, columnName(colIndex) + (rowIndex + 1), rowIndex === 0 ? "1" : "")).join("") + '</row>').join("");
    return '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' +
      '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><cols>' + cols + '</cols><sheetData>' + sheetRows + '</sheetData></worksheet>';
  };
  const files = [
    ["[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/><Override PartName="/xl/worksheets/sheet2.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>'],
    ["_rels/.rels", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>'],
    ["xl/workbook.xml", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Давление" sheetId="1" r:id="rId1"/><sheet name="Глюкоза" sheetId="2" r:id="rId2"/></sheets></workbook>'],
    ["xl/_rels/workbook.xml.rels", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/><Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet2.xml"/><Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>'],
    ["xl/styles.xml", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts><fills count="1"><fill><patternFill patternType="none"/></fill></fills><borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders><cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs><cellXfs count="2"><xf xfId="0"/><xf xfId="0" fontId="1" applyFont="1" applyAlignment="1"><alignment horizontal="center" vertical="center"/></xf></cellXfs></styleSheet>'],
    ["xl/worksheets/sheet1.xml", worksheet(["Дата","Время","Период","Верхнее","Нижнее","Пульс","Комментарий"], pressureRows, [12,10,8,10,10,8,40])],
    ["xl/worksheets/sheet2.xml", worksheet(["Дата","Время","Период","Глюкоза","Комментарий","Доза инсулина"], glucoseRows, [12,10,8,10,40,15])]
  ];
  const blob = new Blob([zipStore(files)], {type:"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"});
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a"); link.href = url;
  link.download = "healthjournal-report-" + new Date().toISOString().slice(0,10) + ".xlsx";
  document.body.append(link); link.click(); link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
  state.notice = "Excel-отчёт подготовлен в формате Telegram-бота: отдельные листы давления и глюкозы."; render();
}
function reportsPage() {
  const since = state.period === 0 ? 0 : Date.now() - state.period * 86400000;
  const items = state.measurements.filter(item=>new Date(item.measured_at).getTime() >= since).sort((a,b)=>sortNewest(a,b,"measured_at"));
  const pressures = items.filter(item=>item.kind==="pressure");
  const glucoses = items.filter(item=>item.kind==="glucose");
  const glucoseUnit = glucoses[0]?.unit;
  const comparableGlucoses = glucoseUnit ? glucoses.filter(item=>item.unit===glucoseUnit) : [];
  const avg = (values, key) => values.length ? number((values.reduce((sum,item)=>sum+Number(item[key]),0)/values.length).toFixed(1)) : "—";
  const bars = (values, key) => {
    const recent = values.slice().sort((a,b)=>new Date(a.measured_at)-new Date(b.measured_at)).slice(-14);
    if (!recent.length) return emptyState("⌁","Нет данных за период","Добавьте измерения, чтобы увидеть динамику.");
    const nums = recent.map(item=>Number(item[key]));
    const min = Math.min(...nums), max = Math.max(...nums), range = Math.max(1,max-min);
    return `<div class="chart-bars">${recent.map((item,index)=>`<div class="bar-wrap" title="${formatDate(item.measured_at)} · ${number(item[key])}"><div class="bar h-${Math.max(20,Math.min(100,Math.round((24+((nums[index]-min)/range)*76)/10)*10))}"></div><small>${formatDay(item.measured_at)}</small></div>`).join("")}</div>`;
  };
  return `
    ${pageHeading("АНАЛИТИКА","Отчёты и динамика","Сводка записей за выбранный период.", '<button class="button primary export-button" data-action="export-excel">⇩ Скачать Excel</button>')}
    <div class="period-switch">
      <button data-period="7" class="${state.period===7?"selected":""}">7 дней</button>
      <button data-period="30" class="${state.period===30?"selected":""}">30 дней</button>
      <button data-period="90" class="${state.period===90?"selected":""}">90 дней</button>
      <button data-period="0" class="${state.period===0?"selected":""}">Вся история</button>
    </div>
    <div class="metrics-grid compact">
      ${metricCard("Измерения давления",String(pressures.length),"записей","♥","mint","За выбранный период")}
      ${metricCard("Среднее систолическое",avg(pressures,"systolic"),"мм рт. ст.","↗","mint","Только арифметическая сводка")}
      ${metricCard("Измерения глюкозы",String(glucoses.length),"записей","◉","violet","За выбранный период")}
      ${metricCard("Средняя глюкоза",avg(comparableGlucoses,"value"),glucoseUnit==="mg_dl"?"мг/дл":"ммоль/л","⌁",glucoseUnit ? `Из ${comparableGlucoses.length} записей в одинаковых единицах` : "Нет измерений")}
    </div>
    <div class="charts-grid">
      <section class="panel chart-panel"><div class="panel-heading"><div><h2>Систолическое давление</h2><p>Значения по датам, без медицинской оценки</p></div><span class="form-badge mint">♥</span></div>${bars(pressures,"systolic")}</section>
      <section class="panel chart-panel"><div class="panel-heading"><div><h2>Глюкоза</h2><p>Значения по датам, без медицинской оценки</p></div><span class="form-badge violet">◉</span></div>${bars(comparableGlucoses,"value")}</section>
    </div>
    <p class="muted report-disclaimer">Средние значения являются простой математической сводкой и не являются медицинским заключением.</p>
  `;
}


async function loadAccountSettings() {
  const results = await Promise.all([api("identities"), api("identities/telegram/config")]);
  state.linkedIdentities = results[0].items || [];
  state.telegramConfig = results[1];
  if (state.linkedIdentities.some(item => item.provider === "telegram") && navigator.onLine) {
    try {
      const imported = await api("identities/telegram/import", {method:"POST"});
      if (imported.status === "imported" && imported.imported > 0) {
        state.notice = `Из Telegram-бота восстановлено записей: ${imported.imported}.`;
        await syncAll();
      } else if (imported.status === "imported") {
        state.notice = imported.skipped > 0
          ? `Архив Telegram проверен: новых записей нет, пропущено или уже импортировано: ${imported.skipped}.`
          : "Архив Telegram проверен: новых записей для этого аккаунта не найдено.";
      } else if (imported.status === "not_configured" || imported.status === "unavailable") {
        state.notice = "Telegram привязан. Подключение к архиву измерений бота пока не настроено на сервере.";
      }
    } catch (error) {
      state.notice = "Telegram привязан. Историю бота пока не удалось загрузить: " + error.message;
    }
  }
}

function accountPage() {
  const settingsReady = state.accountSettingsLoaded;
  const telegramIdentity = state.linkedIdentities.find(item => item.provider === "telegram");
  const linked = Boolean(telegramIdentity);
  const telegramUsername = telegramIdentity?.provider_username
    ? "@" + String(telegramIdentity.provider_username).replace(/^@/, "") : null;
  const modeTitle = state.telegramMode === "recover" ? "Войдите в свой аккаунт на этом устройстве" : "Подтвердите свой Telegram";
  const modeDescription = state.telegramMode === "recover"
    ? "Подтвердите тот же Telegram, который уже привязан к вашему дневнику. На этом устройстве откроется существующий аккаунт; данные текущего локального аккаунта автоматически объединяться не будут."
    : "Будет привязан именно тот Telegram, который вы подтвердите. Если он уже связан с другим аккаунтом, данные не будут объединены автоматически.";
  const statusTitle = !settingsReady ? "Проверяем привязку Telegram…"
    : linked ? (telegramUsername ? "Привязан аккаунт Telegram " + escapeHtml(telegramUsername) : "Telegram привязан")
    : "Telegram не привязан";
  const statusDescription = !settingsReady
    ? "Загружаем настройки и проверяем способ восстановления."
    : linked
      ? (telegramUsername ? "Этот аккаунт можно восстановить через " + escapeHtml(telegramUsername) + "." : "Этот аккаунт можно восстановить с помощью привязанного Telegram.")
      : "Без способа восстановления потеря данных браузера или телефона может означать потерю доступа.";
  return pageHeading("БЕЗОПАСНОСТЬ И ДОСТУП", "Ваш аккаунт", "Управляйте способом восстановления доступа к дневнику.")
    + '<section class="panel account-panel"><div class="panel-heading"><div><h2>Профиль HealthJournal</h2><p>Идентификатор вашего облачного аккаунта</p></div><span class="form-badge mint">◎ Аккаунт</span></div>'
    + '<div class="account-id"><span>Account ID</span><code>' + escapeHtml(state.session && state.session.account_id || "—") + '</code></div>'
    + '<div class="account-status ' + (linked ? "is-linked" : "") + '"><span class="status-dot ' + (settingsReady ? (linked ? "ok" : "busy") : "busy") + '"></span><div><strong>' + statusTitle + '</strong><p>' + statusDescription + '</p></div></div>'
    + (settingsReady ? '<div class="account-actions">'
    + '<button class="button ' + (state.telegramMode === "recover" ? "primary" : "secondary") + '" data-action="telegram-mode" data-mode="recover">' + (linked ? "Открыть аккаунт на этом устройстве" : "Войти на этом устройстве через Telegram") + '</button>'
    + (!linked ? '<button class="button ' + (state.telegramMode === "link" ? "primary" : "secondary") + '" data-action="telegram-mode" data-mode="link">Привязать Telegram к текущему аккаунту</button>' : '') + '</div>' : '')
    + (settingsReady && (state.telegramMode === "recover" || (!linked && state.telegramMode === "link")) ? '<div class="telegram-widget-panel"><div class="eyebrow">' + (state.telegramMode === "link" ? "ПРИВЯЗКА" : "ВОССТАНОВЛЕНИЕ") + '</div><h3>' + modeTitle + '</h3><p>' + modeDescription + '</p><div id="telegram-login-widget"><span class="muted">Проверяем настройки Telegram…</span></div>'
    + (state.telegramBusy ? '<p class="muted">Обрабатываем подтверждение…</p>' : "") + '</div>' : '')
    + (settingsReady && (!state.telegramConfig || !state.telegramConfig.enabled) ? '<div class="alert">Вход через Telegram пока не настроен на сервере. Нужны токен и username отдельного Telegram-бота HealthJournal.</div>' : "")
    + '</section><p class="muted account-footnote">Не очищайте данные браузера или приложения, пока не настроен способ восстановления. Telegram не является обязательной регистрацией.</p>';
}

async function mountTelegramWidget() {
  const container = document.querySelector("#telegram-login-widget");
  if (!container) return;
  if (!state.telegramConfig) {
    container.textContent = "Загружаем настройки Telegram…";
    return;
  }
  if (!state.telegramConfig.enabled) {
    container.textContent = "Виджет станет доступен после настройки Telegram-бота.";
    return;
  }
  container.innerHTML = "";
  window.onTelegramAuth = async function(user) {
    if (state.telegramBusy) return;
    state.telegramBusy = true;
    state.error = "";
    render();
    const payload = {
      id: user.id,
      first_name: user.first_name,
      last_name: user.last_name || null,
      username: user.username || null,
      photo_url: user.photo_url || null,
      auth_date: user.auth_date,
      hash: user.hash
    };
    try {
      if (state.telegramMode === "recover") {
        if (!navigator.onLine) throw new Error("Для восстановления аккаунта нужно подключение к интернету.");
        if (state.offlineQueue.length) throw new Error("Сначала синхронизируйте ожидающие изменения текущего аккаунта. Они не будут удалены или перенесены автоматически.");
        if (state.syncing) throw new Error("Дождитесь завершения текущей синхронизации.");
        const installation = createInstallationIdentity();
        const recovered = await rawRequest("identities/telegram/recover", {
          method: "POST",
          body: JSON.stringify(Object.assign({}, payload, installation, {
            device_name: "Web · " + (navigator.userAgent.includes("Mobile") ? "Mobile" : "Desktop")
          }))
        });
        saveInstallationIdentity(installation);
        saveSession(recovered);
        state.sequence = 0;
        state.measurements = [];
        state.medications = [];
        state.medicationEntries = [];
        state.offlineQueue = [];
        persistLocalData();
        state.linkedIdentities = [{provider:"telegram", provider_username: payload.username || null}];
        state.telegramMode = "none";
        state.notice = recovered.history_import?.status === "imported" && recovered.history_import.imported > 0
          ? `Аккаунт восстановлен. Из Telegram-бота загружено записей: ${recovered.history_import.imported}.`
          : "Аккаунт восстановлен. Загружаем его дневник.";
        await syncAll();
      } else {
        const result = await api("identities/telegram/link", {
          method: "POST",
          body: JSON.stringify(payload)
        });
        state.notice = result.history_import?.status === "imported" && result.history_import.imported > 0
          ? `Telegram привязан. Из бота загружено записей: ${result.history_import.imported}.`
          : result.history_import?.status === "imported"
            ? (result.history_import.skipped > 0
              ? `Telegram привязан. Новых записей нет; пропущено или уже импортировано: ${result.history_import.skipped}.`
              : "Telegram привязан. В архиве не найдено записей для этого аккаунта.")
            : result.history_import?.status === "not_configured" || result.history_import?.status === "unavailable"
              ? "Telegram привязан, но подключение к архиву измерений бота ещё не настроено на сервере."
              : result.status === "already_linked" ? "Этот Telegram уже привязан к аккаунту." : "Telegram успешно привязан.";
        state.linkedIdentities = [{provider:"telegram", provider_username: payload.username || null}];
        state.telegramMode = "none";
        if (result.history_import?.imported > 0) await syncAll();
      }
    } catch (error) {
      const identityAlreadyUsed = /This Telegram account is linked to another HealthJournal account/i.test(error.message);
      if (identityAlreadyUsed && state.telegramMode === "link") {
        try {
          if (!navigator.onLine) throw new Error("Для входа в существующий аккаунт нужно подключение к интернету.");
          if (state.offlineQueue.length) throw new Error("На этом устройстве есть несинхронизированные записи. Сначала синхронизируйте их; они не будут автоматически перенесены в другой аккаунт.");
          if (state.syncing) throw new Error("Дождитесь завершения текущей синхронизации.");
          const installation = createInstallationIdentity();
          const recovered = await rawRequest("identities/telegram/recover", {
            method: "POST",
            body: JSON.stringify(Object.assign({}, payload, installation, {
              device_name: "Web · " + (navigator.userAgent.includes("Mobile") ? "Mobile" : "Desktop")
            }))
          });
          saveInstallationIdentity(installation);
          saveSession(recovered);
          state.sequence = 0;
          state.measurements = [];
          state.medications = [];
          state.medicationEntries = [];
          state.offlineQueue = [];
          persistLocalData();
          state.linkedIdentities = [{provider:"telegram", provider_username: payload.username || null}];
          state.telegramMode = "none";
          state.notice = "Telegram уже был привязан. Выполнен вход в существующий аккаунт; загружаем дневник.";
          await syncAll();
        } catch (recoveryError) {
          state.error = recoveryError.message || "Не удалось войти в существующий аккаунт через Telegram.";
        }
      } else {
        state.error = error.message || "Не удалось подтвердить Telegram.";
      }
    } finally {
      state.telegramBusy = false;
      render();
    }
  };
  const script = document.createElement("script");
  script.src = "https://telegram.org/js/telegram-widget.js?22";
  script.async = true;
  script.dataset.telegramLogin = state.telegramConfig.bot_username;
  script.dataset.size = "large";
  script.dataset.userpic = "false";
  script.dataset.onauth = "onTelegramAuth(user)";
  container.append(script);
}

function render() {
  document.documentElement.dataset.theme = state.theme;
  const pages = {
    home: homePage,
    pressure: pressurePage,
    glucose: glucosePage,
    medications: medicationsPage,
    reports: reportsPage,
    account: accountPage
  };
  $("#app").innerHTML = shell(pages[state.page]());
  if (state.page === "account") {
    if (!state.accountSettingsLoaded && !state.accountSettingsLoading) {
      state.accountSettingsLoading = true;
      loadAccountSettings()
        .catch(error => { state.error = "Не удалось загрузить настройки аккаунта: " + error.message; })
        .finally(() => {
          state.accountSettingsLoading = false;
          state.accountSettingsLoaded = true;
          if (state.page === "account") render();
        });
    }
    mountTelegramWidget();
  }
}

function setBusy(form, busy) {
  const button = form.querySelector('button[type="submit"]');
  if (button) { button.disabled = busy; button.dataset.originalText ||= button.textContent; button.textContent = busy ? "Сохраняем…" : button.dataset.originalText; }
}

async function handleSubmit(event) {
  const form = event.target;
  if (!(form instanceof HTMLFormElement)) return;
  event.preventDefault();
  setBusy(form, true);
  state.error = "";
  try {
    const data = Object.fromEntries(new FormData(form).entries());
    if (form.id === "pressure-form") {
      const systolic = Number(data.systolic), diastolic = Number(data.diastolic);
      if (systolic <= diastolic) throw new Error("Систолическое давление должно быть выше диастолического.");
      await pushMutation("measurement", uuid(), {
        kind: "pressure", measured_at: new Date(data.measured_at).toISOString(),
        systolic, diastolic, pulse: data.pulse ? Number(data.pulse) : null,
        comment: data.comment.trim() || null
      });
      state.notice = "Измерение давления сохранено";
    } else if (form.id === "glucose-form") {
      const value = Number(data.value);
      if (!(value > 0)) throw new Error("Введите корректное значение глюкозы.");
      await pushMutation("measurement", uuid(), {
        kind: "glucose", measured_at: new Date(data.measured_at).toISOString(),
        value, unit: data.unit, measurement_context: data.measurement_context || null,
        comment: data.comment.trim() || null
      });
      state.notice = "Измерение глюкозы сохранено";
    } else if (form.id === "medication-form") {
      const name = data.name.trim();
      if (!name) throw new Error("Введите название препарата.");
      await pushMutation("medication", uuid(), {
        name, form: data.form.trim() || null,
        default_dose_unit: data.default_dose_unit.trim() || null,
        notes: data.notes.trim() || null
      });
      state.notice = "Препарат добавлен в список";
    } else if (form.id === "intake-form") {
      if (!data.medication_id) throw new Error("Сначала добавьте препарат.");
      await pushMutation("medication_entry", uuid(), {
        medication_id: data.medication_id,
        dose: data.dose ? Number(data.dose) : null,
        dose_unit: data.dose_unit.trim() || null,
        taken_at: new Date(data.taken_at).toISOString(),
        comment: data.comment.trim() || null
      });
      state.notice = "Приём препарата записан";
    }
    render();
  } catch (error) {
    state.error = error.message || "Не удалось сохранить запись";
    render();
  } finally {
    const current = document.getElementById(form.id);
    if (current) setBusy(current, false);
  }
}

$("#app").addEventListener("click", async event => {
  const pageButton = event.target.closest("[data-page]");
  if (pageButton) {
    state.page = pageButton.dataset.page;
    state.error = ""; state.notice = "";
    render();
    return;
  }
  const periodButton = event.target.closest("[data-period]");
  if (periodButton) {
    state.period = Number(periodButton.dataset.period);
    render();
    return;
  }
  const actionButton = event.target.closest("[data-action]");
  const action = actionButton?.dataset.action;
  if (action === "install-app") {
    const installed = window.matchMedia("(display-mode: standalone)").matches || navigator.standalone === true;
    if (installed) {
      state.notice = "HealthJournal уже установлен на этом устройстве.";
      render();
    } else if (deferredInstallPrompt) {
      const promptEvent = deferredInstallPrompt;
      deferredInstallPrompt = null;
      await promptEvent.prompt();
      const choice = await promptEvent.userChoice;
      state.notice = choice?.outcome === "accepted"
        ? "Установка HealthJournal началась."
        : "Установка отменена. Её можно запустить позже этой кнопкой.";
      render();
    } else {
      const ua = navigator.userAgent || "";
      state.notice = /iPhone|iPad|iPod/i.test(ua)
        ? "Для установки на iPhone: откройте HealthJournal в Safari, нажмите «Поделиться» и выберите «На экран Домой»."
        : /Android/i.test(ua)
          ? "Для установки: откройте меню браузера ⋮ и выберите «Установить приложение» или «Добавить на главный экран»."
          : "Для установки откройте меню браузера или значок установки в адресной строке и выберите «Установить HealthJournal», если такой пункт доступен.";
      render();
    }
  } else if (action === "telegram-mode") {
    state.telegramMode = actionButton.dataset.mode === "recover" ? "recover" : "link";
    render();
  } else if (action === "theme") {
    state.theme = state.theme === "dark" ? "green" : "dark";
    localStorage.setItem(STORAGE.theme, state.theme);
    render();
  } else if (action === "sync") {
    await syncAll();
  } else if (action?.startsWith("delete-")) {
    const type = action === "delete-measurement" ? "measurement" : action === "delete-entry" ? "medication_entry" : "medication";
    const list = type === "measurement" ? state.measurements : type === "medication_entry" ? state.medicationEntries : state.medications;
    const item = list.find(x => x.id === actionButton.dataset.id);
    if (item && confirm("Удалить эту запись?")) {
      try {
        if (Number(item.revision || 0) === 0) {
          state.offlineQueue = state.offlineQueue.filter(x=>x.entity_id!==item.id);
        } else if (type === "medication") {
          if (navigator.onLine) await api(`medications/${item.id}`, {method:"DELETE"});
          else queuePatch(type,item.id,{},1,"delete");
        } else if (Number(item.revision || 0) === 0) {
          state.offlineQueue = state.offlineQueue.filter(x=>x.entity_id!==item.id);
        } else if (navigator.onLine) {
          const path = type === "measurement" ? `measurements/${item.id}` : `medication-entries/${item.id}`;
          await api(`${path}?expected_revision=${item.revision}`,{method:"DELETE"});
        } else queuePatch(type,item.id,{},item.revision,"delete");
        list.splice(list.indexOf(item),1); persistLocalData(); state.notice = "Запись удалена";
      } catch(error) { if (isNetworkError(error)) { list.splice(list.indexOf(item),1); queuePatch(type,item.id,{},item.revision,"delete"); state.notice="Удаление сохранено офлайн"; } else state.error=error.message; }
      render();
    }
  } else if (action?.startsWith("edit-")) {
    const type = action === "edit-measurement" ? "measurement" : action === "edit-entry" ? "medication_entry" : "medication";
    const list = type === "measurement" ? state.measurements : type === "medication_entry" ? state.medicationEntries : state.medications;
    const item = list.find(x=>x.id===actionButton.dataset.id);
    if (item) {
      let payload={};
      try {
        const ask=(label,value)=>prompt(label,value ?? "");
        if(type==="measurement") {
          const date=ask("Дата и время (ISO 8601)",item.measured_at); if(date===null)return;
          payload.measured_at=new Date(date).toISOString();
          const comment=ask("Комментарий",item.comment || ""); if(comment===null)return; payload.comment=comment || null;
          if(item.kind==="pressure") {
            const sys=ask("Систолическое давление",item.systolic); if(sys===null)return;
            const dia=ask("Диастолическое давление",item.diastolic); if(dia===null)return;
            const pulse=ask("Пульс (пусто — без значения)",item.pulse ?? ""); if(pulse===null)return;
            payload.systolic=Number(sys);payload.diastolic=Number(dia);payload.pulse=pulse?Number(pulse):null;
            if(payload.systolic<=payload.diastolic)throw new Error("Систолическое давление должно быть выше диастолического.");
          } else {
            const value=ask("Глюкоза",item.value); if(value===null)return;
            payload.value=Number(value); payload.unit=item.unit; payload.measurement_context=item.measurement_context || null;
          }
        } else if(type==="medication_entry") {
          const taken=ask("Дата и время (ISO 8601)",item.taken_at); if(taken===null)return;
          const dose=ask("Доза",item.dose ?? ""); if(dose===null)return;
          const unit=ask("Единица дозы",item.dose_unit || ""); if(unit===null)return;
          const comment=ask("Комментарий",item.comment || ""); if(comment===null)return;
          payload.taken_at=new Date(taken).toISOString();payload.dose=dose?Number(dose):null;
          payload.dose_unit=unit || null;payload.comment=comment || null;
        } else {
          const name=ask("Название препарата",item.name); if(name===null)return;
          const form=ask("Форма",item.form || ""); if(form===null)return;
          const unit=ask("Единица дозы",item.default_dose_unit || ""); if(unit===null)return;
          const notes=ask("Комментарий",item.notes || ""); if(notes===null)return;
          payload.name=name.trim();payload.form=form || null;payload.default_dose_unit=unit || null;payload.notes=notes || null;
        }
        const revision=Number(item.revision || 1);
        if(navigator.onLine && revision > 0) {
          const path=type==="measurement"?`measurements/${item.id}`:type==="medication_entry"?`medication-entries/${item.id}`:`medications/${item.id}`;
          const query=type==="medication"?"":`?expected_revision=${revision}`;
          await api(`${path}${query}`,{method:"PATCH",body:JSON.stringify(payload)});
        } else queuePatch(type,item.id,payload,revision);
        Object.assign(item,payload,{revision:revision+(navigator.onLine && revision > 0 ? 1 : 0)});persistLocalData();state.notice="Изменения сохранены";
      } catch(error) { if(isNetworkError(error)){queuePatch(type,item.id,payload,Number(item.revision||1));Object.assign(item,payload);persistLocalData();state.notice="Изменения сохранены офлайн";}else state.error=error.message; }
      render();
    }
  } else if (action === "export-excel") {
    exportExcelReport();
  } else if (action === "dismiss") {
    state.error = ""; state.notice = ""; render();
  }
});
window.addEventListener("beforeinstallprompt", event => {
  event.preventDefault();
  deferredInstallPrompt = event;
});
window.addEventListener("appinstalled", () => {
  deferredInstallPrompt = null;
  state.notice = "HealthJournal установлен на этом устройстве.";
  render();
});
$("#app").addEventListener("submit", handleSubmit);
window.addEventListener("online", () => syncAll());
window.addEventListener("offline", () => { state.notice = "Нет сети. Изменения будут сохранены локально."; render(); });

async function start() {
  render();
  try {
    if (!window.crypto?.randomUUID || !window.crypto?.getRandomValues) throw new Error("Для безопасного подключения нужен современный браузер и защищённое HTTPS-соединение.");
    await bootstrap();
    restoreLocalData();
    render();
    if (navigator.onLine) await syncAll();
    else state.notice = "Офлайн-режим: отображаются сохранённые записи.";
    if ("serviceWorker" in navigator && location.protocol === "https:") {
      navigator.serviceWorker.register("/sw.js").catch(() => {});
    }
  } catch (error) {
    state.error = `Не удалось подключиться к HealthJournal API: ${error.message}. Проверьте доступность сервера и HTTPS.`;
    render();
  }
}
start();

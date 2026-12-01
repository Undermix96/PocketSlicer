// PocketSlicer prototype UI (P2, presets and overrides P4, viewers P5). Talks only to the REST API (D2); every visible
// text comes from i18n/<lang>.json (D18). No build step; the viewers use vendored three.js through an import map (D29)
// and are loaded on demand, so the page still slices without them.
"use strict";

const LANGS = ["en", "it"];
const POLL_MS = 1000;
const POLL_RETRIES = 30;
let pollFailures = 0;
let t = {};
let lang = "en";
let config = null;
let currentJob = null;
let jobPrepared = false; // the engine converted the models: settings can change without upload (D27)
let configPending = false; // settings changed while the job was busy
let configTimer = 0;
let jobConfigKey = ""; // the settings the current job was arranged with (JSON)
let viewers = null; // the viewer/ui.js module; null until loaded or when unavailable
let viewersLoading = null;
const CONFIG_DEBOUNCE_MS = 700;

const $ = (id) => document.getElementById(id);

function pickLanguage() {
  for (const l of navigator.languages || [navigator.language || "en"]) {
    const base = String(l).toLowerCase().slice(0, 2);
    if (LANGS.includes(base)) return base;
  }
  return "en";
}

function tr(key, vars = {}) {
  let text = t[key] ?? t["unknown_error"] ?? key;
  // A function replacement: "$&" or "$'" inside a value (engine text, D26) must stay literal.
  for (const [k, v] of Object.entries(vars)) text = text.replace(`{${k}}`, () => String(v));
  return text;
}

async function loadTranslations() {
  lang = pickLanguage();
  document.documentElement.lang = lang;
  const res = await fetch(`i18n/${lang}.json`);
  t = await res.json();
  for (const el of document.querySelectorAll("[data-i18n]")) el.textContent = tr(el.dataset.i18n);
  for (const el of document.querySelectorAll("[data-i18n-label]")) {
    el.setAttribute("aria-label", tr(el.dataset.i18nLabel));
  }
}

async function api(path, options = {}) {
  let res;
  try {
    res = await fetch(path, options);
  } catch {
    return { ok: false, error: "server_unreachable" };
  }
  let body = null;
  try {
    body = await res.json();
  } catch {
    body = null;
  }
  if (!res.ok) return { ok: false, error: body?.error ?? "unknown_error", parameter: body?.parameter };
  return { ok: true, body };
}

function showError(el, code, vars = {}) {
  el.textContent = tr(`error_${code}`, vars);
  el.hidden = false;
}

function formatDuration(seconds) {
  if (seconds == null) return tr("not_available");
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  const fmt = (n, unit) => new Intl.NumberFormat(lang, { style: "unit", unit, unitDisplay: "short" }).format(n);
  return h > 0 ? `${fmt(h, "hour")} ${fmt(m, "minute")}` : fmt(Math.max(m, seconds > 0 ? 1 : 0), "minute");
}

function formatNumber(value, unit, digits) {
  if (value == null) return tr("not_available");
  return new Intl.NumberFormat(lang, { style: "unit", unit, maximumFractionDigits: digits }).format(value);
}

function renderWarnings() {
  const box = $("warnings");
  const codes = config?.warnings ?? [];
  box.replaceChildren();
  if (codes.length === 0) {
    box.hidden = true;
    return;
  }
  const title = document.createElement("p");
  title.textContent = tr("warnings_title");
  const list = document.createElement("ul");
  for (const code of codes) {
    const li = document.createElement("li");
    li.textContent = tr(`warning_${code}`);
    list.append(li);
  }
  box.append(title, list);
  box.hidden = false;
}

// --- Presets (D22) and parameter overrides (D23) ---------------------------------------------

const PRESET_TYPES = ["printer", "filament", "print"];
let params = [];
let presetValues = {};
let valuesRequest = 0;

async function loadPresets() {
  const res = await api("/api/profiles");
  let missing = !res.ok;
  for (const type of PRESET_TYPES) {
    const select = $(`preset-${type}`);
    select.replaceChildren();
    const presets = res.ok ? res.body[type] ?? [] : [];
    if (presets.length === 0) missing = true;
    for (const preset of presets) {
      const opt = document.createElement("option");
      opt.value = preset.id;
      opt.textContent = preset.name;
      select.append(opt);
    }
    select.disabled = presets.length === 0;
  }
  if (missing) {
    $("presets-help").textContent = tr(res.ok ? "no_presets" : `error_${res.error}`);
    $("presets-help").className = "error";
    $("slice").disabled = true;
    return;
  }
  await loadValues();
}

function selectedPresets() {
  return Object.fromEntries(PRESET_TYPES.map((type) => [type, $(`preset-${type}`).value]));
}

// Display value of a preset value: first item of a per-extruder list, number without "%".
function displayValue(param, raw) {
  let value = String(raw ?? "");
  if (param.list) value = value.split(",")[0].trim();
  if (param.input === "percent") value = value.replace(/%$/, "");
  return value;
}

function fieldValue(param) {
  const el = $(`param-${param.key}`);
  return param.input === "checkbox" ? (el.checked ? "1" : "0") : el.value.trim();
}

function isChanged(param) {
  const now = fieldValue(param);
  const before = displayValue(param, presetValues[param.key]);
  if (param.input === "number" || param.input === "percent") {
    return now === "" || Number(now) !== Number(before);
  }
  return now !== before;
}

// The override sent to the backend, in PrusaSlicer's written form (strings only, D24).
function overrideValue(param) {
  const value = fieldValue(param);
  if (param.input === "percent") return `${value}%`;
  if (param.list) {
    const items = String(presetValues[param.key]).split(",").map((s) => s.trim());
    items[0] = value; // P4 edits the first extruder only (R14)
    return items.join(",");
  }
  return value;
}

function markChanged(param) {
  const mark = $(`param-${param.key}-changed`);
  if (mark) mark.hidden = !isChanged(param);
  $(`param-${param.key}`).removeAttribute("aria-invalid");
}

function buildField(param) {
  const wrap = document.createElement("div");
  wrap.className = "field";
  const id = `param-${param.key}`;
  const changed = document.createElement("span");
  changed.id = `${id}-changed`;
  changed.className = "changed";
  changed.textContent = ` (${tr("param_changed")})`;
  changed.hidden = true;
  let input;
  if (param.input === "checkbox") {
    const label = document.createElement("label");
    label.className = "check";
    input = document.createElement("input");
    input.type = "checkbox";
    label.append(input, document.createTextNode(tr(`param_${param.key}`)), changed);
    wrap.append(label);
  } else {
    const label = document.createElement("label");
    label.htmlFor = id;
    label.append(document.createTextNode(tr(`param_${param.key}`)), changed);
    if (param.input === "select") {
      input = document.createElement("select");
      for (const value of param.options) {
        const opt = document.createElement("option");
        opt.value = value;
        opt.textContent = tr(`${param.key}_${value}`);
        input.append(opt);
      }
    } else {
      input = document.createElement("input");
      input.type = "number";
      input.inputMode = "decimal";
      for (const attr of ["min", "max", "step"]) {
        if (param[attr] !== undefined) input.setAttribute(attr, param[attr]);
      }
    }
    wrap.append(label, input);
  }
  input.id = id;
  input.addEventListener("input", () => markChanged(param));
  input.addEventListener("change", () => {
    markChanged(param);
    scheduleConfig();
  });
  return wrap;
}

function fillFields() {
  for (const param of params) {
    const el = $(`param-${param.key}`);
    const field = el.closest(".field");
    const present = presetValues[param.key] !== undefined;
    field.hidden = !present; // a key the presets do not have cannot be overridden
    if (!present) continue;
    const value = displayValue(param, presetValues[param.key]);
    if (param.input === "checkbox") {
      el.checked = value === "1";
    } else {
      if (param.input === "select" && ![...el.options].some((o) => o.value === value)) {
        const opt = document.createElement("option");
        opt.value = value;
        opt.textContent = value;
        el.append(opt);
      }
      el.value = value;
    }
    markChanged(param);
  }
}

// Slicing needs the values of the presets now selected: overrides are computed from them, and a
// list parameter keeps their other items (independent review 2026-11-30).
let valuesReady = false;
let busy = false;

function updateSlice() {
  $("slice").disabled = busy || !valuesReady;
}

async function loadValues() {
  const request = ++valuesRequest;
  valuesReady = false;
  updateSlice();
  $("params").disabled = true;
  $("params-state").textContent = tr("params_loading");
  const query = new URLSearchParams(selectedPresets());
  const res = await api(`/api/profiles/values?${query}`);
  if (request !== valuesRequest) return; // a newer selection is loading
  if (!res.ok) {
    $("params-state").textContent = tr(`error_${res.error}`);
    return;
  }
  presetValues = res.body.values;
  fillFields();
  $("params-state").textContent = "";
  $("params").disabled = false;
  valuesReady = true;
  updateSlice();
  scheduleConfig();
}

async function loadParams() {
  const res = await fetch("params.json");
  params = (await res.json()).parameters;
  $("param-fields").replaceChildren(...params.map(buildField));
}

function collectOverrides() {
  const overrides = {};
  for (const param of params) {
    if (presetValues[param.key] === undefined || !isChanged(param)) continue;
    overrides[param.key] = overrideValue(param);
  }
  return overrides;
}

function setBusy(value) {
  busy = value;
  updateSlice();
  $("slice").textContent = tr(busy ? "prepare_button_busy" : "prepare_button");
}

async function submitJob(event) {
  event.preventDefault();
  if (busy || !valuesReady) return; // e.g. Enter in a field while preset values load
  const formError = $("form-error");
  formError.hidden = true;
  const files = $("files").files;
  if (!files || files.length === 0) {
    showError(formError, "no_files");
    return;
  }
  const data = new FormData();
  for (const [type, id] of Object.entries(selectedPresets())) data.append(type, id);
  data.append("overrides", JSON.stringify(collectOverrides()));
  const submittedKey = currentConfigKey();
  for (const f of files) data.append("files", f, f.name);
  setBusy(true);
  const res = await api("/api/jobs", { method: "POST", body: data });
  if (!res.ok) {
    setBusy(false);
    const field = res.parameter ? $(`param-${res.parameter}`) : null;
    const label = field ? tr(`param_${res.parameter}`) : res.parameter ?? "";
    showError(formError, res.error, { parameter: label });
    if (field) {
      field.setAttribute("aria-invalid", "true");
      field.focus();
    }
    return;
  }
  currentJob = res.body.id;
  jobConfigKey = submittedKey;
  jobPrepared = false;
  configPending = false;
  clearViewers();
  $("plate-block").hidden = true;
  $("job").hidden = false;
  $("stats").hidden = true;
  $("actions").hidden = true;
  $("send-state").textContent = "";
  // Nothing from the previous job stays visible while the new one is queued.
  $("job-state").className = "state";
  $("job-state").textContent = tr("state_preparing");
  $("job-detail").hidden = true;
  poll();
}

// Each timer carries the job it polls, so a timer left from an older job never starts a second
// polling chain for the current one.
async function poll(jobId = currentJob) {
  if (!jobId || jobId !== currentJob) return; // the job was dropped or replaced
  const res = await api(`/api/jobs/${jobId}`);
  if (jobId !== currentJob) return; // a newer job or new files meanwhile
  if (!res.ok && res.error === "server_unreachable" && pollFailures < POLL_RETRIES) {
    // Network hiccup: keep polling for a while before giving up.
    pollFailures += 1;
    setTimeout(() => poll(jobId), POLL_MS * 2);
    return;
  }
  pollFailures = 0;
  if (!res.ok) {
    setBusy(false);
    $("job-state").textContent = tr(`error_${res.error}`);
    $("job-detail").hidden = true; // a detail belongs to a job state, not to this error
    return;
  }
  const job = res.body;
  const stateEl = $("job-state");
  stateEl.className = "state";
  const detailEl = $("job-detail");
  // The engine's own reason, untranslated (D26), shown under the translated error.
  detailEl.hidden = !job.error_detail;
  detailEl.textContent = job.error_detail ? tr("engine_detail", { detail: job.error_detail }) : "";
  if (job.state === "preparing" || job.state === "queued" || job.state === "slicing") {
    stateEl.textContent = tr(`state_${job.state}`);
    $("slice-plate").disabled = true;
    setTimeout(() => poll(jobId), POLL_MS);
    return;
  }
  setBusy(false);
  // A job seen ready once keeps its converted models: later errors are slicing errors that new
  // settings can fix; a job that fails before it is ever ready needs a new upload.
  if (job.state === "ready") jobPrepared = true;
  if (configPending) {
    configPending = false;
    if (currentConfigKey() !== jobConfigKey) {
      // Settings changed while the job was busy: arrange again with them now.
      sendConfig();
      return;
    }
  }
  if (job.state === "ready") {
    if (viewers) viewers.clearGcode();
    if (job.plate_error) {
      if (viewers) viewers.clearPlate();
      $("plate-block").hidden = true;
      stateEl.classList.add("error");
      stateEl.textContent = tr(`error_${job.plate_error}`);
      return;
    }
    stateEl.textContent = tr("state_ready");
    $("slice-plate").disabled = false;
    $("plate-block").hidden = false;
    await showViewer(() => viewers.showPlateView(job.id, presetValues.bed_shape, tr));
    return;
  }
  if (job.state === "error") {
    stateEl.classList.add("error");
    stateEl.textContent = `${tr("state_error")} ${tr(`error_${job.error}`)}`;
    return;
  }
  stateEl.classList.add("ok");
  stateEl.textContent = tr("state_done", { name: job.gcode_name });
  const s = job.stats ?? {};
  $("stat-time").textContent = formatDuration(s.print_time_s);
  $("stat-g").textContent = formatNumber(s.filament_g, "gram", 1);
  $("stat-m").textContent = formatNumber(s.filament_mm == null ? null : s.filament_mm / 1000, "meter", 2);
  $("stats").hidden = false;
  const download = $("download");
  download.href = `/api/jobs/${job.id}/gcode`;
  download.setAttribute("download", job.gcode_name);
  const canSend = Boolean(config?.printer_configured);
  for (const id of ["upload", "upload-print"]) $(id).disabled = !canSend;
  $("send-state").className = "";
  $("send-state").textContent = canSend ? "" : tr("error_printer_not_configured");
  $("actions").hidden = false;
  const formatZ = (z) => formatNumber(z, "millimeter", 2);
  await showViewer(() => viewers.showGcodeView(job.id, presetValues.bed_shape, tr, formatZ));
}

// --- Viewers (P5) and settings changes after the upload (D27) ---------------------------------

// One load for every caller, also for calls made while the module is still loading.
function loadViewers() {
  viewersLoading ??= import("./viewer/ui.js")
    .then((mod) => (mod.viewersAvailable() ? mod : null))
    .catch(() => null) // no module support or no import maps: the page still slices
    .then((mod) => {
      viewers = mod;
      return mod;
    });
  return viewersLoading;
}

function clearViewers() {
  if (!viewers) return;
  viewers.clearPlate();
  viewers.clearGcode();
}

async function showViewer(show) {
  const available = await loadViewers();
  // Without viewers the page still works: the plate block keeps its Slice button.
  $("viewer-unavailable").hidden = Boolean(available);
  $("plate-help").hidden = !available;
  if (!available) {
    $("plate-view").hidden = true; // showPlateView shows it once a plate is drawn
    return;
  }
  try {
    if (!(await show())) throw new Error("not shown");
  } catch {
    $("job-detail").hidden = false;
    $("job-detail").textContent = tr("viewer_failed");
  }
}

async function slicePlate() {
  if (!currentJob) return;
  if (currentConfigKey() !== jobConfigKey) {
    // A setting changed and its new arrangement has not been sent yet: send it first, so the
    // slice never uses older settings than the ones on screen.
    clearTimeout(configTimer);
    sendConfig();
    return;
  }
  $("slice-plate").disabled = true;
  const res = await api(`/api/jobs/${currentJob}/slice`, { method: "POST" });
  if (!res.ok) {
    $("job-state").textContent = tr(`error_${res.error}`);
    return;
  }
  setBusy(true);
  $("stats").hidden = true;
  $("actions").hidden = true;
  $("job-state").className = "state";
  $("job-state").textContent = tr("state_queued");
  poll();
}

function currentConfigKey() {
  return JSON.stringify({ ...selectedPresets(), overrides: collectOverrides() });
}

// A setting changed: once the user pauses, the uploaded job is arranged again with it.
// Only a real change counts: a browser fires `change` again on blur with the same value, and
// re-arranging would drop a finished slice.
function scheduleConfig() {
  if (!currentJob || !jobPrepared || !valuesReady || currentConfigKey() === jobConfigKey) return;
  clearTimeout(configTimer);
  configTimer = setTimeout(sendConfig, CONFIG_DEBOUNCE_MS);
}

async function sendConfig() {
  if (!currentJob || !valuesReady) return;
  const key = currentConfigKey();
  if (key === jobConfigKey) return; // nothing changed since the last arrangement
  $("slice-plate").disabled = true; // the plate shown is about to change
  const body = JSON.parse(key);
  const res = await api(`/api/jobs/${currentJob}/config`, {
    method: "PUT",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(body),
  });
  const formError = $("form-error");
  if (!res.ok) {
    if (res.error === "job_busy") {
      configPending = true; // poll() sends it when the job is idle again
      return;
    }
    $("slice-plate").disabled = false; // refused: the plate shown is still the current one
    const field = res.parameter ? $(`param-${res.parameter}`) : null;
    const label = field ? tr(`param_${res.parameter}`) : res.parameter ?? "";
    showError(formError, res.error, { parameter: label });
    if (field) field.setAttribute("aria-invalid", "true");
    return;
  }
  formError.hidden = true;
  jobConfigKey = key;
  if (viewers) viewers.clearGcode();
  $("stats").hidden = true;
  $("actions").hidden = true;
  $("send-state").textContent = "";
  $("job-detail").hidden = true;
  $("job-state").className = "state";
  $("job-state").textContent = tr("settings_updating");
  setBusy(true);
  poll();
}

async function send(startPrint) {
  if (!currentJob) return;
  if (startPrint && !window.confirm(tr("confirm_print"))) return;
  const state = $("send-state");
  state.className = "";
  state.textContent = tr("sending");
  for (const id of ["upload", "upload-print"]) $(id).disabled = true;
  const res = await api(`/api/jobs/${currentJob}/send`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ print: startPrint }),
  });
  for (const id of ["upload", "upload-print"]) $(id).disabled = false;
  if (!res.ok) {
    state.className = "error";
    state.textContent = tr(`error_${res.error}`);
    return;
  }
  state.className = "ok";
  state.textContent = tr(res.body.print_started ? "sent_and_printing" : startPrint ? "sent_print_not_started" : "sent");
}

async function init() {
  await loadTranslations();
  const res = await api("/api/config");
  config = res.ok ? res.body : { warnings: ["server_unreachable"], printer_configured: false };
  if (res.ok) {
    $("version").textContent = tr("version", { version: config.version });
    $("source-link").href = config.source_url;
    $("files-help").textContent = tr("files_help", { max_files: config.max_files, max_mb: config.max_upload_mb });
  }
  renderWarnings();
  await loadParams();
  await loadPresets();
  for (const type of PRESET_TYPES) $(`preset-${type}`).addEventListener("change", loadValues);
  $("params-reset").addEventListener("click", () => {
    fillFields();
    scheduleConfig(); // back to the preset values: the uploaded plate follows them too
  });
  $("job-form").addEventListener("submit", submitJob);
  $("slice-plate").addEventListener("click", slicePlate);
  $("files").addEventListener("change", () => {
    // New files need a new upload: the old job, its plate and its actions go away.
    currentJob = null;
    jobPrepared = false;
    configPending = false;
    clearTimeout(configTimer);
    clearViewers();
    $("job").hidden = true;
    setBusy(false);
  });
  $("upload").addEventListener("click", () => send(false));
  $("upload-print").addEventListener("click", () => send(true));
}

init();

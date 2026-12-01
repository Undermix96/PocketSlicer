// PocketSlicer prototype UI (P2, presets and overrides P4). Talks only to the REST API (D2); every visible text comes from
// i18n/<lang>.json (D18). No build step, no dependencies.
"use strict";

const LANGS = ["en", "it"];
const POLL_MS = 1000;
const POLL_RETRIES = 30;
let pollFailures = 0;
let t = {};
let lang = "en";
let config = null;
let currentJob = null;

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
  input.addEventListener("change", () => markChanged(param));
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
  $("slice").textContent = tr(busy ? "slice_button_busy" : "slice_button");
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

async function poll() {
  const res = await api(`/api/jobs/${currentJob}`);
  if (!res.ok && res.error === "server_unreachable" && pollFailures < POLL_RETRIES) {
    // Network hiccup: keep polling for a while before giving up.
    pollFailures += 1;
    setTimeout(poll, POLL_MS * 2);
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
    setTimeout(poll, POLL_MS);
    return;
  }
  if (job.state === "ready" && !job.plate_error) {
    // D27: the plate is arranged; this page slices it straight away (the viewer comes in P5).
    const started = await api(`/api/jobs/${job.id}/slice`, { method: "POST" });
    if (started.ok) {
      stateEl.textContent = tr("state_queued");
      setTimeout(poll, POLL_MS);
      return;
    }
    setBusy(false);
    stateEl.classList.add("error");
    stateEl.textContent = tr(`error_${started.error}`);
    return;
  }
  setBusy(false);
  if (job.state === "ready") {
    stateEl.classList.add("error");
    stateEl.textContent = tr(`error_${job.plate_error}`);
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
}

async function send(startPrint) {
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
  $("params-reset").addEventListener("click", fillFields);
  $("job-form").addEventListener("submit", submitJob);
  $("upload").addEventListener("click", () => send(false));
  $("upload-print").addEventListener("click", () => send(true));
}

init();

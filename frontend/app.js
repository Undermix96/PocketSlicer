// PocketSlicer prototype UI (P2). Talks only to the REST API (D2); every visible text comes from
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
  for (const [k, v] of Object.entries(vars)) text = text.replace(`{${k}}`, v);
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
  if (!res.ok) return { ok: false, error: body?.error ?? "unknown_error" };
  return { ok: true, body };
}

function showError(el, code) {
  el.textContent = tr(`error_${code}`);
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

async function loadProfiles() {
  const select = $("profile");
  select.replaceChildren();
  const res = await api("/api/profiles");
  const names = res.ok ? res.body.profiles : [];
  if (names.length === 0) {
    const opt = document.createElement("option");
    opt.value = "";
    opt.textContent = tr(res.ok ? "no_profiles" : "error_profiles_dir_unreadable");
    select.append(opt);
    select.disabled = true;
    $("slice").disabled = true;
    return;
  }
  for (const name of names) {
    const opt = document.createElement("option");
    opt.value = name;
    opt.textContent = name;
    select.append(opt);
  }
}

function setBusy(busy) {
  $("slice").disabled = busy;
  $("slice").textContent = tr(busy ? "slice_button_busy" : "slice_button");
}

async function submitJob(event) {
  event.preventDefault();
  const formError = $("form-error");
  formError.hidden = true;
  const files = $("files").files;
  if (!files || files.length === 0) {
    showError(formError, "no_files");
    return;
  }
  const data = new FormData();
  data.append("profile", $("profile").value);
  for (const f of files) data.append("files", f, f.name);
  setBusy(true);
  const res = await api("/api/jobs", { method: "POST", body: data });
  if (!res.ok) {
    setBusy(false);
    showError(formError, res.error);
    return;
  }
  currentJob = res.body.id;
  $("job").hidden = false;
  $("stats").hidden = true;
  $("actions").hidden = true;
  $("send-state").textContent = "";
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
    return;
  }
  const job = res.body;
  const stateEl = $("job-state");
  stateEl.className = "state";
  if (job.state === "queued" || job.state === "slicing") {
    stateEl.textContent = tr(`state_${job.state}`);
    setTimeout(poll, POLL_MS);
    return;
  }
  setBusy(false);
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
  await loadProfiles();
  $("job-form").addEventListener("submit", submitJob);
  $("upload").addEventListener("click", () => send(false));
  $("upload-print").addEventListener("click", () => send(true));
}

init();

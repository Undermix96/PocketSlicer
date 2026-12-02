// Typed client of the REST API (D2). Errors are the backend's stable codes (D18) plus
// `server_unreachable` when no answer came. URLs are relative, so a proxy subpath works (D45).

export interface AppConfig {
  version: string;
  source_url: string;
  printer_configured: boolean;
  max_upload_mb: number;
  max_files: number;
  retention_hours: number;
  warnings: string[];
}

export type PresetType = "printer" | "filament" | "print";
export const PRESET_TYPES: readonly PresetType[] = ["printer", "filament", "print"];
export type PresetChoice = Record<PresetType, string>;
export type Profiles = Record<PresetType, { id: string; name: string }[]>;

export type JobState = "preparing" | "ready" | "queued" | "slicing" | "done" | "error";

export interface Stats {
  print_time_s: number | null;
  filament_mm: number | null;
  filament_g: number | null;
  filament_cm3: number | null;
}

export interface JobView {
  id: string;
  state: JobState;
  /** the models are converted: settings can change without a new upload */
  prepared: boolean;
  error: string | null;
  error_detail: string | null;
  plate_error: string | null;
  presets: Record<string, string>;
  overrides: Record<string, string>;
  models: string[];
  gcode_name: string;
  created_at: string;
  finished_at: string | null;
  stats: Stats | null;
}

export interface Settings extends PresetChoice {
  overrides: Record<string, string>;
}

export type Result<T> =
  | { ok: true; body: T }
  | { ok: false; error: string; parameter?: string; retryAfter?: number };

/** The login state the server reports (D52). */
export interface SessionState {
  state: "ok" | "login" | "blocked";
  /** why the app is blocked: warning codes of the missing or wrong variables */
  problems?: string[];
}

/**
 * Asked when a call needs a session (D52): resolves once the user has logged in again, so the
 * call is repeated and nothing the user was doing is lost.
 */
export interface AuthGate {
  /** Changes with every new session: a 401 to a call sent before it is only stale. */
  generation(): number;
  /** The session ended during a call sent under `sentUnder`; resolves once it may be sent again. */
  required(sentUnder: number): Promise<void>;
}

export interface Api {
  config(): Promise<Result<AppConfig>>;
  profiles(): Promise<Result<Profiles>>;
  values(choice: PresetChoice): Promise<Result<{ values: Record<string, string> }>>;
  createJob(
    settings: Settings,
    files: File[],
    onProgress?: (fraction: number) => void,
  ): Promise<Result<{ id: string }>>;
  job(id: string): Promise<Result<JobView>>;
  configure(id: string, settings: Settings): Promise<Result<JobView>>;
  slice(id: string): Promise<Result<JobView>>;
  send(id: string, print: boolean): Promise<Result<{ ok: boolean; print_started: boolean }>>;
  session(): Promise<Result<SessionState>>;
  login(username: string, password: string): Promise<Result<SessionState>>;
  logout(): Promise<Result<SessionState>>;
}

export const jobUrl = (id: string, what: "plate" | "preview" | "gcode"): string =>
  `api/jobs/${encodeURIComponent(id)}/${what}`;

function parse<T>(status: number, text: string, retryAfter?: string | null): Result<T> {
  let body: unknown = null;
  try {
    body = JSON.parse(text);
  } catch {
    body = null;
  }
  if (status >= 200 && status < 300 && body !== null) return { ok: true, body: body as T };
  const error = (body as { error?: unknown } | null)?.error;
  const parameter = (body as { parameter?: unknown } | null)?.parameter;
  const seconds = Number(retryAfter);
  return {
    ok: false,
    error: typeof error === "string" ? error : "unknown_error",
    parameter: typeof parameter === "string" ? parameter : undefined,
    retryAfter: retryAfter && Number.isFinite(seconds) && seconds > 0 ? seconds : undefined,
  };
}

/** A refused call because the session ended: the user logs in, then it is sent again. */
async function withSession<T>(
  gate: AuthGate | undefined,
  send: () => Promise<Result<T>>,
): Promise<Result<T>> {
  for (;;) {
    const sentUnder = gate?.generation() ?? 0;
    const result = await send();
    if (result.ok || result.error !== "auth_required" || !gate) return result;
    await gate.required(sentUnder);
  }
}

async function request<T>(
  fetcher: typeof fetch,
  path: string,
  init?: RequestInit,
): Promise<Result<T>> {
  try {
    const res = await fetcher(path, init);
    return parse<T>(res.status, await res.text(), res.headers.get("retry-after"));
  } catch {
    return { ok: false, error: "server_unreachable" };
  }
}

/** Upload with progress, which fetch cannot report. */
function upload(form: FormData, onProgress?: (fraction: number) => void) {
  return new Promise<Result<{ id: string }>>((resolve) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", "api/jobs");
    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable && event.total > 0) onProgress?.(event.loaded / event.total);
    };
    xhr.onload = () => resolve(parse<{ id: string }>(xhr.status, xhr.responseText));
    const failed = () => resolve({ ok: false, error: "server_unreachable" });
    xhr.onerror = failed;
    xhr.onabort = failed;
    xhr.ontimeout = failed;
    xhr.send(form);
  });
}

const json = (method: string, body: unknown): RequestInit => ({
  method,
  headers: { "content-type": "application/json" },
  body: JSON.stringify(body),
});

export function createApi(
  fetcher: typeof fetch = (...args) => fetch(...args),
  gate?: AuthGate,
): Api {
  const call = <T>(path: string, init?: RequestInit) =>
    withSession(gate, () => request<T>(fetcher, path, init));
  const get = <T>(path: string) => call<T>(path, { cache: "no-store" });
  const jobPath = (id: string) => `api/jobs/${encodeURIComponent(id)}`;
  return {
    config: () => get("api/config"),
    profiles: () => get("api/profiles"),
    values: (choice) =>
      get(`api/profiles/values?${new URLSearchParams(pickPresets(choice)).toString()}`),
    createJob(settings, files, onProgress) {
      const form = new FormData();
      for (const [type, id] of Object.entries(pickPresets(settings))) form.append(type, id);
      form.append("overrides", JSON.stringify(settings.overrides));
      for (const file of files) form.append("files", file, file.name);
      return withSession(gate, () => upload(form, onProgress));
    },
    job: (id) => get(jobPath(id)),
    configure: (id, settings) => call(`${jobPath(id)}/config`, json("PUT", settings)),
    slice: (id) => call(`${jobPath(id)}/slice`, { method: "POST" }),
    send: (id, print) => call(`${jobPath(id)}/send`, json("POST", { print })),
    // The session endpoints never wait for a login: they are how the login happens.
    session: () => request(fetcher, "api/session", { cache: "no-store" }),
    login: (username, password) =>
      request(fetcher, "api/session", json("POST", { username, password })),
    logout: () => request(fetcher, "api/session", { method: "DELETE" }),
  };
}

export function pickPresets(choice: PresetChoice): PresetChoice {
  return { printer: choice.printer, filament: choice.filament, print: choice.print };
}

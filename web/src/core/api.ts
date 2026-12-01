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

export type Result<T> = { ok: true; body: T } | { ok: false; error: string; parameter?: string };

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
}

export const jobUrl = (id: string, what: "plate" | "preview" | "gcode"): string =>
  `api/jobs/${encodeURIComponent(id)}/${what}`;

function parse<T>(status: number, text: string): Result<T> {
  let body: unknown = null;
  try {
    body = JSON.parse(text);
  } catch {
    body = null;
  }
  if (status >= 200 && status < 300 && body !== null) return { ok: true, body: body as T };
  const error = (body as { error?: unknown } | null)?.error;
  const parameter = (body as { parameter?: unknown } | null)?.parameter;
  return {
    ok: false,
    error: typeof error === "string" ? error : "unknown_error",
    parameter: typeof parameter === "string" ? parameter : undefined,
  };
}

async function request<T>(
  fetcher: typeof fetch,
  path: string,
  init?: RequestInit,
): Promise<Result<T>> {
  try {
    const res = await fetcher(path, init);
    return parse<T>(res.status, await res.text());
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

export function createApi(fetcher: typeof fetch = (...args) => fetch(...args)): Api {
  const get = <T>(path: string) => request<T>(fetcher, path, { cache: "no-store" });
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
      return upload(form, onProgress);
    },
    job: (id) => get(jobPath(id)),
    configure: (id, settings) => request(fetcher, `${jobPath(id)}/config`, json("PUT", settings)),
    slice: (id) => request(fetcher, `${jobPath(id)}/slice`, { method: "POST" }),
    send: (id, print) => request(fetcher, `${jobPath(id)}/send`, json("POST", { print })),
  };
}

export function pickPresets(choice: PresetChoice): PresetChoice {
  return { printer: choice.printer, filament: choice.filament, print: choice.print };
}

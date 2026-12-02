// The two-step job (D27): upload, the server arranges the plate, then slice; a changed setting
// arranges again. Polling, the debounced new settings, resume after a reload (D48) and sending.
import { signal } from "@preact/signals";
import type { Api, JobView, PresetChoice, Settings } from "./api.ts";
import { PRESET_TYPES, pickPresets } from "./api.ts";

export const POLL_MS = 1000;
export const POLL_RETRIES = 30;
export const CONFIG_DEBOUNCE_MS = 700;
export const RETRY_MS = 3000;
// Failures that pass by themselves: the change is sent again.
const TRANSIENT = new Set(["server_unreachable", "unknown_error", "queue_full", "storage_error"]);
export const STORAGE_KEY = "pocketslicer.job";

export interface RequestError {
  code: string;
  parameter?: string;
}

export interface SendState {
  status: "idle" | "sending" | "sent" | "printing" | "not_started" | "failed";
  error?: string;
}

export interface JobStatus {
  job: JobView | null;
  /** upload fraction while the files are being sent, else null */
  uploading: number | null;
  /** the settings on screen are not yet the ones of the job */
  stale: boolean;
  /** a request is in flight that will change the job */
  working: boolean;
  /** the last refused request */
  error: RequestError | null;
  /** grows with each arrangement and slice, to reload the viewers */
  revision: number;
  /** grows with each new arrangement of the plate: reloads the plate viewer only */
  arrangement: number;
  send: SendState;
}

const EMPTY: JobStatus = {
  job: null,
  uploading: null,
  stale: false,
  working: false,
  error: null,
  revision: 0,
  arrangement: 0,
  send: { status: "idle" },
};

export interface Storage {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
  removeItem(key: string): void;
}

export interface Timers {
  set(callback: () => void, ms: number): unknown;
  clear(handle: unknown): void;
}

const browserTimers: Timers = {
  set: (callback, ms) => setTimeout(callback, ms),
  clear: (handle) => clearTimeout(handle as ReturnType<typeof setTimeout>),
};

export function settingsKey(settings: Settings): string {
  const overrides = Object.entries(settings.overrides).sort(([a], [b]) => (a < b ? -1 : 1));
  return JSON.stringify([settings.printer, settings.filament, settings.print, overrides]);
}

const BUSY = new Set(["preparing", "queued", "slicing"]);

export class JobController {
  readonly status = signal<JobStatus>(EMPTY);
  private readonly api: Api;
  private readonly storage: Storage | null;
  private readonly timers: Timers;
  /** grows whenever the current job is dropped: older answers are ignored */
  private epoch = 0;
  private pollTimer: unknown;
  private configTimer: unknown;
  private failures = 0;
  private wanted: Settings | null = null;
  /** the settings the job was last arranged with */
  private arranged = "";
  private configuring = false;
  private slicing = false;
  /** Slice was tapped while settings were still being sent: slice once the plate is ready. */
  private sliceWhenReady = false;
  private uploadToken = 0;

  constructor(api: Api, storage: Storage | null = null, timers: Timers = browserTimers) {
    this.api = api;
    this.storage = storage;
    this.timers = timers;
  }

  private patch(change: Partial<JobStatus>): void {
    this.status.value = { ...this.status.value, ...change };
  }

  /** Drops the current job (new files, or it is gone on the server). */
  discard(): void {
    this.reset();
    this.remember(null);
  }

  private reset(): void {
    this.epoch += 1;
    this.timers.clear(this.pollTimer);
    this.timers.clear(this.configTimer);
    this.failures = 0;
    this.arranged = "";
    this.configuring = false;
    this.slicing = false;
    this.sliceWhenReady = false;
    this.status.value = EMPTY;
  }

  private remember(entry: { id: string; presets: PresetChoice } | null): void {
    try {
      if (entry) this.storage?.setItem(STORAGE_KEY, JSON.stringify(entry));
      else this.storage?.removeItem(STORAGE_KEY);
    } catch {
      // Private browsing may refuse storage: the job just is not resumed.
    }
  }

  /** The job id and preset ids kept for a resume, if any. */
  remembered(): { id: string; presets: PresetChoice } | null {
    try {
      const entry = JSON.parse(this.storage?.getItem(STORAGE_KEY) ?? "null");
      const presets = entry?.presets;
      if (typeof entry?.id !== "string" || typeof presets?.printer !== "string") return null;
      if (typeof presets.filament !== "string" || typeof presets.print !== "string") return null;
      return { id: entry.id, presets: pickPresets(presets) };
    } catch {
      return null;
    }
  }

  async upload(settings: Settings, files: File[]): Promise<boolean> {
    // The current job stays until the new one exists: a refused upload loses nothing.
    const token = ++this.uploadToken;
    this.wanted = settings; // changes made while the files are sent replace it
    this.patch({ uploading: 0, error: null });
    const res = await this.api.createJob(settings, files, (fraction) => {
      if (token === this.uploadToken) this.patch({ uploading: fraction });
    });
    if (token !== this.uploadToken) return false;
    if (!res.ok) {
      this.patch({ uploading: null, error: { code: res.error, parameter: res.parameter } });
      return false;
    }
    this.discard();
    const epoch = this.epoch;
    this.arranged = settingsKey(settings);
    this.remember({ id: res.body.id, presets: pickPresets(settings) });
    this.patch({
      uploading: null,
      stale: this.wanted !== null && settingsKey(this.wanted) !== this.arranged,
      job: {
        id: res.body.id,
        state: "preparing",
        prepared: false,
        error: null,
        error_detail: null,
        plate_error: null,
        presets: {},
        overrides: settings.overrides,
        models: files.map((f) => f.name),
        gcode_name: "",
        created_at: "",
        finished_at: null,
        stats: null,
      },
    });
    await this.poll(res.body.id, epoch);
    return true;
  }

  /**
   * Takes up a job from before a reload. Returns the overrides it was arranged with, or null when
   * it no longer exists.
   */
  async resume(
    id: string,
    choice: PresetChoice,
    names?: Record<string, string>,
  ): Promise<Record<string, string> | null> {
    this.reset();
    const epoch = this.epoch;
    const res = await this.api.job(id);
    if (epoch !== this.epoch) return null;
    if (!res.ok) {
      // Keep the entry when the server is only unreachable: the next load tries again.
      this.remember(res.error === "job_not_found" ? null : { id, presets: choice });
      return null;
    }
    const job = res.body;
    const settings = { ...choice, overrides: job.overrides };
    this.wanted = settings;
    // Presets sent but not applied (or the other way round) before the reload: arrange again
    // with the ones on screen.
    const other = names && PRESET_TYPES.some((type) => job.presets[type] !== names[type]);
    this.arranged = other ? "" : settingsKey(settings);
    this.patch({ stale: Boolean(other) });
    this.remember({ id, presets: choice });
    this.accept(job, epoch);
    return job.overrides;
  }

  /** The job is gone on the server (retention, restart): forget it and say so. */
  private gone(code: string): void {
    this.discard();
    this.patch({ error: { code } });
  }

  private async poll(id: string, epoch: number): Promise<void> {
    this.timers.clear(this.pollTimer);
    const res = await this.api.job(id);
    if (epoch !== this.epoch) return;
    if (!res.ok) {
      if (res.error === "job_not_found") {
        this.gone(res.error);
        return;
      }
      // Keep asking: a job being sliced must not stay stuck after a network gap.
      this.failures += 1;
      const lost = this.failures > POLL_RETRIES;
      if (lost) this.patch({ error: { code: res.error } });
      this.pollTimer = this.timers.set(
        () => void this.poll(id, epoch),
        lost ? RETRY_MS * 2 : POLL_MS * 2,
      );
      return;
    }
    if (this.failures > POLL_RETRIES) this.patch({ error: null });
    this.failures = 0;
    this.accept(res.body, epoch);
  }

  private accept(job: JobView, epoch: number): void {
    const previous = this.status.value.job;
    const busy = BUSY.has(job.state);
    const changed = previous?.state !== job.state;
    const finished = (job.state === "ready" || job.state === "done") && changed;
    // A new plate: the first view of a job, or the end of a (re)arrangement.
    const arranged =
      job.prepared &&
      job.state !== "preparing" &&
      (this.status.value.arrangement === 0 || previous?.state === "preparing");
    // The slice went through after all: its request error is over.
    if (job.state === "queued" || job.state === "slicing" || (job.state === "done" && changed)) {
      if (this.status.value.error) this.patch({ error: null });
    }
    const next = {
      job,
      working: busy,
      revision: this.status.value.revision + (finished ? 1 : 0),
      arrangement: this.status.value.arrangement + (arranged ? 1 : 0),
    };
    // A poll that finds nothing new changes nothing: the screens are not redrawn every second.
    const current = this.status.value;
    const same =
      previous !== null &&
      next.working === current.working &&
      next.revision === current.revision &&
      next.arrangement === current.arrangement &&
      JSON.stringify(previous) === JSON.stringify(job);
    if (!same) this.patch(next);
    if (busy) {
      this.pollTimer = this.timers.set(() => void this.poll(job.id, epoch), POLL_MS);
      return;
    }
    // Settings changed while the job was busy: arrange again with them now.
    if (this.status.value.stale && !this.status.value.error) {
      this.schedule(0);
      return;
    }
    if (this.sliceWhenReady) {
      this.sliceWhenReady = false;
      // The plate is ready with the settings that were on screen at the tap.
      if (job.state === "ready" && !job.plate_error) void this.slice();
    }
  }

  /** The settings now on screen. Sent to the job once the user pauses. */
  setSettings(settings: Settings): void {
    this.wanted = settings;
    const { job } = this.status.value;
    if (!job) {
      if (this.status.value.error) this.patch({ error: null });
      return;
    }
    // Only a real change counts: re-arranging would drop a finished slice.
    const stale = settingsKey(settings) !== this.arranged;
    this.patch({ stale, error: null });
    if (stale) this.schedule(CONFIG_DEBOUNCE_MS);
    else this.timers.clear(this.configTimer);
  }

  private schedule(ms: number): void {
    this.timers.clear(this.configTimer);
    this.configTimer = this.timers.set(() => void this.sendSettings(), ms);
  }

  private async sendSettings(): Promise<void> {
    const { job, stale } = this.status.value;
    const settings = this.wanted;
    if (!job?.prepared || !settings || !stale || this.configuring || this.slicing) return;
    if (BUSY.has(job.state)) return; // accept() sends them when the job is idle again
    const epoch = this.epoch;
    const key = settingsKey(settings);
    this.configuring = true;
    this.remember({ id: job.id, presets: pickPresets(settings) });
    this.patch({ working: true, error: null });
    const res = await this.api.configure(job.id, settings);
    if (epoch !== this.epoch) return;
    this.configuring = false;
    const changedSince = this.wanted !== null && settingsKey(this.wanted) !== key;
    if (!res.ok) {
      if (res.error === "job_busy") {
        await this.poll(job.id, epoch);
        return;
      }
      if (res.error === "job_not_found") {
        this.gone(res.error);
        return;
      }
      this.sliceWhenReady = false;
      const transient = TRANSIENT.has(res.error);
      // With no answer the server may have applied them: nothing counts as arranged any more.
      if (res.error === "server_unreachable" || res.error === "unknown_error") this.arranged = "";
      this.patch({
        working: false,
        stale: this.wanted !== null && settingsKey(this.wanted) !== this.arranged,
        error: changedSince ? null : { code: res.error, parameter: res.parameter },
      });
      if (changedSince) this.schedule(CONFIG_DEBOUNCE_MS);
      else if (transient) this.schedule(RETRY_MS);
      return;
    }
    this.arranged = key;
    this.patch({
      job: res.body,
      stale: this.wanted !== null && settingsKey(this.wanted) !== key,
      error: null,
      send: { status: "idle" },
    });
    await this.poll(job.id, epoch);
  }

  /** The user changed their mind (an invalid value, a dialog, other presets): no automatic slice. */
  cancelPendingSlice(): void {
    this.sliceWhenReady = false;
  }

  /** True when "Slice" can be tapped. */
  canSlice(): boolean {
    const { job, working, stale, error, uploading } = this.status.value;
    if (!job || working || uploading !== null) return false;
    // A refused change stays refused until a setting changes: never slice the older one.
    if (stale) return job.prepared && !error;
    // After a failed slice (timeout, crash) the plate is arranged again to try once more.
    if (job.state === "error") return job.prepared;
    return job.state === "ready" && !job.plate_error;
  }

  async slice(): Promise<void> {
    if (!this.canSlice()) return;
    const { job } = this.status.value;
    if (!job) return;
    if (job.state === "error" && !this.status.value.stale) {
      this.arranged = "";
      this.patch({ stale: true });
    }
    if (this.status.value.stale) {
      // Never slice with older settings than the ones on screen: arrange with them first, and
      // slice as soon as that is done (one tap).
      this.sliceWhenReady = true;
      this.timers.clear(this.configTimer);
      await this.sendSettings();
      return;
    }
    const epoch = this.epoch;
    this.slicing = true;
    this.patch({ working: true, error: null, send: { status: "idle" } });
    const res = await this.api.slice(job.id);
    if (epoch !== this.epoch) return;
    this.slicing = false;
    if (!res.ok) {
      if (res.error === "job_not_found") {
        this.gone(res.error);
        return;
      }
      this.patch({ working: false, error: { code: res.error } });
      if (this.status.value.stale) {
        this.schedule(CONFIG_DEBOUNCE_MS);
        return;
      }
      // The server may have accepted it: only the job knows.
      await this.poll(job.id, epoch);
      return;
    }
    this.accept(res.body, epoch);
  }

  async send(print: boolean): Promise<void> {
    const { job, send, stale, working } = this.status.value;
    // Never send (or print) a G-code that does not have the settings on screen.
    if (job?.state !== "done" || stale || working || send.status === "sending") return;
    const epoch = this.epoch;
    const revision = this.status.value.revision;
    this.patch({ send: { status: "sending" } });
    const res = await this.api.send(job.id, print);
    if (epoch !== this.epoch || revision !== this.status.value.revision) return;
    if (!res.ok) {
      if (res.error === "job_not_found") this.gone(res.error);
      else this.patch({ send: { status: "failed", error: res.error } });
      return;
    }
    const status = res.body.print_started ? "printing" : print ? "not_started" : "sent";
    this.patch({ send: { status } });
  }

  /** Stops the timers (tests and page teardown). */
  dispose(): void {
    this.epoch += 1;
    this.timers.clear(this.pollTimer);
    this.timers.clear(this.configTimer);
  }
}

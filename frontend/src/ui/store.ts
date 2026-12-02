// The state of the app: presets, the editor of the changes, the job and the open screen.
import { computed, effect, signal } from "@preact/signals";
import {
  type Api,
  type AppConfig,
  PRESET_TYPES,
  type PresetChoice,
  type PresetType,
  type Profiles,
  type Settings,
} from "../core/api.ts";
import type { Mode, TabId } from "../core/catalog.ts";
import {
  answer,
  changePresets,
  createEditor,
  type Editor,
  edit,
  hasErrors,
  reset,
} from "../core/editor.ts";
import type { JobController } from "../core/job.ts";
import type { SessionController } from "../core/session.ts";

export type Screen = "prepare" | "preview" | "settings";
export type SheetTab = "presets" | "quick" | "objects";

export interface SettingsView {
  tab: TabId;
  mode: Mode;
  /** page id in Advanced mode */
  page: string;
  search: string;
  onlyChanged: boolean;
}

export type Loading = "loading" | "ready" | "error";

const NO_CHOICE: PresetChoice = { printer: "", filament: "", print: "" };

export function screenFromHash(hash: string): Screen {
  return hash === "#settings" ? "settings" : hash === "#preview" ? "preview" : "prepare";
}

export class Store {
  readonly api: Api;
  readonly job: JobController;
  /** the login of the single user (D52); absent in tests that need none */
  readonly session: SessionController | null;

  readonly config = signal<AppConfig | null>(null);
  readonly profiles = signal<Profiles | null>(null);
  readonly choice = signal<PresetChoice>(NO_CHOICE);
  readonly editor = signal<Editor>(createEditor({}));
  /** the last refused request; a computed, so a row only redraws when this changes */
  readonly requestError = computed(() => this.job.status.value.error);
  readonly loading = signal<Loading>("loading");
  readonly loadError = signal<string | null>(null);
  /** the models of the last upload, kept to retry a refused one */
  readonly files = signal<File[]>([]);
  readonly fileError = signal<string | null>(null);

  readonly screen = signal<Screen>("prepare");
  readonly openTile = signal<string | null>(null);
  readonly sheetTab = signal<SheetTab>("quick");
  readonly settingsView = signal<SettingsView>({
    tab: "print",
    mode: "simple",
    page: "",
    search: "",
    onlyChanged: false,
  });
  readonly confirmPrint = signal(false);
  /** the failure card the user closed */
  readonly dismissed = signal("");

  private request = 0;
  /** what "Retry" repeats: the first load, or the values of a preset the user picked */
  private failedAt: "init" | "values" = "init";
  private lastState = "";
  private stop: (() => void) | null = null;

  constructor(api: Api, job: JobController, session: SessionController | null = null) {
    this.api = api;
    this.job = job;
    this.session = session;
  }

  /** Switches screens when a slice finishes or is dropped. */
  watch(): void {
    this.stop = effect(() => {
      const state = this.job.status.value.job?.state ?? "";
      const previous = this.lastState;
      this.lastState = state;
      const stale = this.job.status.value.stale;
      if (state === "done" && (previous === "queued" || previous === "slicing") && !stale) {
        if (this.screen.peek() === "prepare") this.go("preview");
      }
    });
  }

  dispose(): void {
    this.stop?.();
    this.job.dispose();
  }

  go(screen: Screen): void {
    this.openTile.value = null;
    this.screen.value = screen;
    if (typeof location !== "undefined" && screenFromHash(location.hash) !== screen) {
      // Each entry this app pushed carries its depth, so "back to the plate" can leave all of
      // them at once (Settings opened from the preview is two entries deep).
      const depth = Number(history.state?.pocketslicer) || 0;
      if (screen === "prepare") {
        // Opened directly on #settings there is no entry of ours to go back to.
        if (depth > 0) history.go(-depth);
        else history.replaceState(null, "", location.pathname + location.search);
      } else {
        let level = depth;
        if (level === 0 && location.hash !== "") {
          // The page was opened on a link to #preview or #settings: put the plate under it, so
          // that "back to the plate" has a plate to land on.
          const here = location.hash;
          history.replaceState(null, "", location.pathname + location.search);
          history.pushState({ pocketslicer: 1 }, "", here);
          level = 1;
        }
        history.pushState({ pocketslicer: level + 1 }, "", `#${screen}`);
      }
    }
  }

  async init(): Promise<void> {
    this.failedAt = "init";
    this.loading.value = "loading";
    this.loadError.value = null;
    const [config, profiles] = await Promise.all([this.api.config(), this.api.profiles()]);
    this.config.value = config.ok ? config.body : null;
    if (!config.ok) return this.fail(config.error);
    if (!profiles.ok) return this.fail(profiles.error);
    this.profiles.value = profiles.body;
    const known = (type: PresetType, id: string) => profiles.body[type].some((p) => p.id === id);
    const remembered = this.job.remembered();
    const resumable = remembered && PRESET_TYPES.every((t) => known(t, remembered.presets[t]));
    const choice = Object.fromEntries(
      PRESET_TYPES.map((type) => [
        type,
        resumable ? remembered.presets[type] : (profiles.body[type][0]?.id ?? ""),
      ]),
    ) as unknown as PresetChoice;
    this.choice.value = choice;
    if (PRESET_TYPES.some((type) => !choice[type])) return this.fail("no_presets");
    const request = ++this.request;
    const values = await this.api.values(choice);
    if (request !== this.request) return;
    if (!values.ok) return this.fail(values.error);
    let overrides: Record<string, string> = {};
    if (resumable) {
      const names = Object.fromEntries(
        PRESET_TYPES.map((type) => [
          type,
          profiles.body[type].find((p) => p.id === choice[type])?.name ?? "",
        ]),
      );
      const resumed = await this.job.resume(remembered.id, choice, names);
      if (request !== this.request) return;
      overrides = resumed ?? {};
    }
    this.editor.value = createEditor(values.body.values, overrides);
    this.loading.value = "ready";
    this.sync(); // settings the presets no longer have are dropped from the job too
    if (this.job.status.value.job?.state === "done" && this.screen.value === "prepare") {
      this.go("preview");
    }
  }

  private fail(error: string): void {
    this.loadError.value = error;
    this.loading.value = "error";
  }

  async selectPreset(type: PresetType, id: string): Promise<void> {
    this.acted();
    this.choice.value = { ...this.choice.value, [type]: id };
    await this.loadChoice();
  }

  /** The "Retry" of a load card: the failed step again, with what the user chose. */
  async retry(): Promise<void> {
    if (this.failedAt === "values" && this.profiles.value) await this.loadChoice();
    else await this.init();
  }

  private async loadChoice(): Promise<void> {
    // A slice waiting for the settings must not start while they are being replaced.
    this.job.cancelPendingSlice();
    this.failedAt = "values";
    this.loading.value = "loading";
    this.loadError.value = null;
    const request = ++this.request;
    const choice = this.choice.value;
    const values = await this.api.values(choice);
    if (request !== this.request) return; // a newer selection is loading
    if (!values.ok) return this.fail(values.error);
    this.editor.value = changePresets(this.editor.value, values.body.values);
    this.loading.value = "ready";
    this.sync();
  }

  /** A new action: the cards the user closed or that no longer apply go. */
  private acted(): void {
    this.dismissed.value = "";
    this.fileError.value = null;
  }

  change(key: string, text: string): void {
    if (this.loading.value !== "ready") return;
    this.acted();
    this.editor.value = edit(this.editor.value, key, text);
    this.sync();
  }

  answer(yes: boolean): void {
    this.acted();
    this.editor.value = answer(this.editor.value, yes);
    this.sync();
  }

  reset(key?: string): void {
    this.acted();
    this.editor.value = reset(this.editor.value, key);
    this.sync();
  }

  jobSettings(): Settings {
    return { ...this.choice.value, overrides: this.editor.value.overrides };
  }

  /** The job follows the changes once no confirmation is open. */
  private sync(): void {
    // One tap on Slice never outruns what the user is doing now: a typed value that is not valid
    // yet (D47), an open confirmation or presets being replaced.
    if (
      this.loading.value !== "ready" ||
      this.editor.value.pending ||
      hasErrors(this.editor.value)
    ) {
      this.job.cancelPendingSlice();
    }
    if (this.loading.value !== "ready" || this.editor.value.pending) return;
    this.job.setSettings(this.jobSettings());
  }

  /** True when models can be chosen and uploaded. */
  canUpload(): boolean {
    const editor = this.editor.value;
    return this.loading.value === "ready" && !editor.pending && !hasErrors(editor);
  }

  /** Checks the files as the server will, then uploads them: a new job replaces the old one. */
  async upload(files: File[]): Promise<void> {
    if (files.length === 0 || !this.canUpload()) return;
    const config = this.config.value;
    this.acted();
    this.files.value = files;
    const size = files.reduce((sum, f) => sum + f.size, 0);
    const refused = files.some((f) => !/\.(stl|3mf)$/i.test(f.name))
      ? "unsupported_file_type"
      : config && files.length > config.max_files
        ? "too_many_files"
        : config && size > config.max_upload_mb * 1024 * 1024
          ? "upload_too_large"
          : null;
    if (refused) {
      this.fileError.value = refused;
      return;
    }
    this.openTile.value = null;
    this.go("prepare");
    await this.job.upload(this.jobSettings(), files);
  }

  /** The G-code on the server no longer matches the screen: changed or invalid settings. */
  outdated(): boolean {
    return this.job.status.value.stale || hasErrors(this.editor.value);
  }

  canSlice(): boolean {
    return this.canUpload() && this.job.canSlice();
  }

  async slice(): Promise<void> {
    if (!this.canSlice()) return;
    this.acted();
    this.openTile.value = null;
    if (this.screen.value === "settings") this.go("prepare");
    await this.job.slice();
  }
}

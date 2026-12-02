// Parts shared by the screens: presets, objects, model picking, notices, result cards.
import type { ComponentChildren } from "preact";
import { useRef } from "preact/hooks";
import { PRESET_TYPES } from "../core/api.ts";
import { changeCount } from "../core/editor.ts";
import { code, t } from "../i18n/index.ts";
import { useStore } from "./context.ts";
import { Icon } from "./icons.tsx";

/** A button opening the file chooser. Choosing models starts a new job. */
export function ModelPicker({ label, primary }: { label: string; primary?: boolean }) {
  const store = useStore();
  const input = useRef<HTMLInputElement>(null);
  return (
    <>
      <button
        type="button"
        class={primary ? "button primary" : "button"}
        disabled={!store.canUpload()}
        onClick={() => input.current?.click()}
      >
        {label}
      </button>
      <input
        ref={input}
        class="file-input"
        data-testid="files"
        type="file"
        accept=".stl,.3mf"
        multiple
        hidden
        onChange={(e) => {
          const target = e.target as HTMLInputElement;
          const files = [...(target.files ?? [])];
          target.value = ""; // the same file can be chosen again
          void store.upload(files);
        }}
      />
    </>
  );
}

export function Presets() {
  const store = useStore();
  const profiles = store.profiles.value;
  const choice = store.choice.value;
  return (
    <section class="panel presets" aria-labelledby="presets-title">
      <h2 id="presets-title">{t("presets_title")}</h2>
      {PRESET_TYPES.map((type) => (
        <label key={type} class="preset">
          <span>{t(`preset_${type}`)}</span>
          <select
            value={choice[type]}
            data-testid={`preset-${type}`}
            disabled={!profiles?.[type].length}
            onChange={(e) => void store.selectPreset(type, (e.target as HTMLSelectElement).value)}
          >
            {profiles?.[type].map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>
        </label>
      ))}
      <LoadState />
    </section>
  );
}

/** Loading or failed presets, with the way out. */
export function LoadState() {
  const store = useStore();
  const state = store.loading.value;
  if (state === "ready") return null;
  if (state === "loading") return <p role="status">{t("presets_loading")}</p>;
  const error = store.loadError.value ?? "unknown_error";
  return (
    <div class="card error" role="alert">
      <Icon name="warning" />
      <div>
        <p>{error === "no_presets" ? t("no_presets") : code("error", error)}</p>
        <button type="button" class="button" onClick={() => void store.retry()}>
          {t("retry")}
        </button>
      </div>
    </div>
  );
}

export function Objects() {
  const store = useStore();
  const job = store.job.status.value.job;
  const config = store.config.value;
  return (
    <section class="panel objects" aria-labelledby="objects-title">
      <div class="panel-head">
        <h2 id="objects-title">{t("objects_title")}</h2>
        {job && <ModelPicker label={t("replace_models")} />}
      </div>
      {job ? (
        <ul class="object-list">
          {job.models.map((name) => (
            <li key={name}>{name}</li>
          ))}
        </ul>
      ) : (
        <>
          <p class="muted">{t("objects_none")}</p>
          <ModelPicker label={t("choose_models")} />
        </>
      )}
      {config && (
        <p class="muted small">
          {t("files_help", { max_files: config.max_files, max_mb: config.max_upload_mb })}
        </p>
      )}
    </section>
  );
}

export function Warnings() {
  const store = useStore();
  const codes = store.config.value?.warnings ?? [];
  if (codes.length === 0) return null;
  return (
    <section
      class="warnings card warn"
      data-testid="warnings"
      aria-label={t("warnings_title")}
      // biome-ignore lint/a11y/noNoninteractiveTabindex: a scrollable box must be reachable by keyboard
      tabIndex={0}
    >
      <Icon name="warning" />
      <div>
        <p>
          <strong>{t("warnings_title")}</strong>
        </p>
        <ul>
          {codes.map((c) => (
            <li key={c}>{code("warning", c)}</li>
          ))}
        </ul>
      </div>
    </section>
  );
}

export function Notices() {
  const store = useStore();
  const config = store.config.value;
  return (
    <footer class="notices">
      {store.session && (
        <p>
          <button
            type="button"
            class="link"
            data-testid="logout"
            onClick={() => void store.session?.logout()}
          >
            {t("logout")}
          </button>
        </p>
      )}
      <p>{t("lan_only_notice")}</p>
      <p>{t("footer_engine")}</p>
      <p>
        <a href={config?.source_url ?? "https://github.com/Undermix96/PocketSlicer"}>
          {t("source_link")}
        </a>
        {config && <span> · {t("version", { version: config.version })}</span>}
      </p>
    </footer>
  );
}

export function Card(props: {
  title: string;
  kind: "error" | "ok" | "warn";
  children: ComponentChildren;
}) {
  return (
    <div class={`card ${props.kind}`} role={props.kind === "error" ? "alert" : "status"}>
      <Icon name={props.kind === "ok" ? "check" : "warning"} />
      <div>
        <p>
          <strong>{props.title}</strong>
        </p>
        {props.children}
      </div>
    </div>
  );
}

/** Why the plate or the slice failed, with the engine's own reason (D26). */
export function JobProblem() {
  const store = useStore();
  const status = store.job.status.value;
  const { job, error } = status;
  const fileError = store.fileError.value;
  let key = "";
  let title = "";
  let text = "";
  let detail: string | null = null;
  if (fileError) {
    key = `file ${fileError}`;
    title = t("request_failed_title");
    text = code("error", fileError);
  } else if (error) {
    key = `request ${error.code} ${error.parameter ?? ""}`;
    title = error.parameter ? t("setting_refused") : t("request_failed_title");
    text = code("error", error.code, error.parameter);
  } else if (job?.state === "error" && !status.stale) {
    key = `slice ${job.id} ${status.revision} ${job.error}`;
    title = t(job.error === "model_invalid" ? "model_failed_title" : "slice_failed_title");
    text = code("error", job.error ?? "unknown_error");
    detail = job.error_detail;
  } else if (job?.state === "ready" && job.plate_error) {
    key = `plate ${job.id} ${status.arrangement}`;
    title = t("plate_refused_title");
    text = code("error", job.plate_error);
  }
  if (!key || store.dismissed.value === key) return null;
  return (
    <Card kind="error" title={title}>
      <p>{text}</p>
      {detail && <p class="muted">{t("engine_detail", { detail })}</p>}
      <div class="card-actions">
        {store.screen.value !== "settings" &&
          (error?.parameter ||
            (job?.state === "error" && job.error !== "model_invalid") ||
            job?.plate_error) && (
            <button type="button" class="button" onClick={() => store.go("settings")}>
              {t("open_settings")}
            </button>
          )}
        <button
          type="button"
          class="button"
          onClick={() => {
            store.dismissed.value = key;
          }}
        >
          {t("close")}
        </button>
      </div>
    </Card>
  );
}

export function changedLabel(count: number): string {
  return count === 0
    ? t("no_changes")
    : count === 1
      ? t("changed_count_one")
      : t("changed_count", { count });
}

export function useChangeCount(): number {
  return changeCount(useStore().editor.value);
}

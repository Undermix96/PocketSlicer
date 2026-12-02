// The main screen: the plate with the quick settings (D38). Desktop: three columns; mobile: the
// plate on top and a bottom sheet with Presets / Quick settings / Objects (D40).
import { useState } from "preact/hooks";
import { jobUrl } from "../core/api.ts";
import { configOf, hasErrors } from "../core/editor.ts";
import { duration, grams, percent } from "../core/format.ts";
import { lang, t } from "../i18n/index.ts";
import {
  changedLabel,
  JobProblem,
  ModelPicker,
  Notices,
  Objects,
  Presets,
  useChangeCount,
  Warnings,
} from "./common.tsx";
import { desktop, useStore } from "./context.ts";
import { QuickPanel, QuickTiles } from "./quick.tsx";
import type { SheetTab } from "./store.ts";
import { PlateView, type ViewerStatus } from "./viewers.tsx";

export function PlateArea() {
  const store = useStore();
  const status = store.job.status.value;
  const { job, uploading, arrangement } = status;
  const [viewer, setViewer] = useState<ViewerStatus>("loading");
  const config = store.config.value;
  const bed = configOf(store.editor.value).raw("bed_shape");
  const shown = job && arrangement > 0 && !job.plate_error && job.state !== "preparing";
  const busy = job?.state === "preparing" || (status.stale && status.working);

  return (
    <div class="plate" data-testid="plate">
      {job && arrangement > 0 && !job.plate_error && (
        <PlateView
          url={`${jobUrl(job.id, "plate")}?a=${arrangement}`}
          bedShape={bed}
          label={t("plate_title")}
          onStatus={setViewer}
        />
      )}
      {!job && uploading === null && (
        <div class="plate-empty">
          <p class="plate-title">{t("empty_title")}</p>
          <ModelPicker label={t("choose_models")} primary />
          {desktop.value && <p class="muted">{t("drop_models")}</p>}
          {config && (
            <p class="muted small">
              {t("files_help", { max_files: config.max_files, max_mb: config.max_upload_mb })}
            </p>
          )}
        </div>
      )}
      {uploading !== null && (
        <div class="plate-overlay" role="status">
          <p>{t("uploading", { percent: percent(lang.value, uploading) })}</p>
          <progress max={1} value={uploading} aria-label={t("plate_title")} />
        </div>
      )}
      {busy && (
        <div class="plate-overlay" role="status">
          <p>{t("arranging")}</p>
          <progress aria-label={t("arranging")} />
        </div>
      )}
      {job && shown && (
        <p class="plate-chip">
          {job.models.length === 1
            ? t("plate_summary_one")
            : t("plate_summary_many", { count: job.models.length })}
        </p>
      )}
      {shown && viewer === "loading" && <p class="plate-note">{t("plate_loading")}</p>}
      {shown && viewer === "no-webgl" && <p class="plate-note">{t("viewer_unavailable")}</p>}
      {shown && viewer === "failed" && <p class="plate-note">{t("viewer_failed")}</p>}
    </div>
  );
}

/** Slice, its progress and its outcome. */
export function Actions() {
  const store = useStore();
  const status = store.job.status.value;
  const { job } = status;
  const count = useChangeCount();
  const editor = store.editor.value;
  const invalid = hasErrors(editor) ? Object.keys(editor.drafts).length : 0;
  const slicing = job?.state === "queued" || job?.state === "slicing";
  const done = job?.state === "done" && !store.outdated();

  if (slicing) {
    return (
      <div class="actions" data-testid="actions">
        <p class="state" role="status">
          {t(job.state === "queued" ? "queued" : "slicing")}
        </p>
        <progress aria-label={t("slicing")} />
        <p class="muted small">{t("slicing_note")}</p>
      </div>
    );
  }
  const summary = done
    ? [
        t("sliced"),
        duration(lang.value, job.stats?.print_time_s),
        grams(lang.value, job.stats?.filament_g),
      ]
        .filter(Boolean)
        .join(" · ")
    : `${changedLabel(count)} · ${t("not_sliced")}`;
  return (
    <div class="actions" data-testid="actions">
      <JobProblem />
      {invalid > 0 && (
        <p class="error-text" role="alert">
          {t("fix_errors", { count: invalid })}
        </p>
      )}
      <p class="muted" data-testid="summary" role="status">
        {summary}
      </p>
      {done ? (
        <button type="button" class="button primary" onClick={() => store.go("preview")}>
          {t("open_preview")}
        </button>
      ) : !job && !desktop.value ? (
        <ModelPicker label={t("choose_models")} primary />
      ) : (
        <button
          type="button"
          class="button primary"
          data-testid="slice"
          disabled={!store.canSlice()}
          onClick={() => void store.slice()}
        >
          {t("slice")}
        </button>
      )}
    </div>
  );
}

export function QuickSettings() {
  const store = useStore();
  const count = useChangeCount();
  const open = store.openTile.value;
  // On mobile the open tile replaces the tiles; on desktop it appears under them.
  if (!desktop.value && open) return <QuickPanel closeLabel="done" />;
  return (
    <>
      <section class="panel quick" aria-labelledby="quick-title">
        <div class="panel-head">
          <h2 id="quick-title">{t("quick_title")}</h2>
          {count > 0 && (
            <button type="button" class="link" onClick={() => store.reset()}>
              {t("reset_presets")}
            </button>
          )}
        </div>
        {!desktop.value && count > 0 && <p class="accent small">{changedLabel(count)}</p>}
        <QuickTiles />
      </section>
      {desktop.value && <QuickPanel closeLabel="close" />}
    </>
  );
}

const TABS: SheetTab[] = ["presets", "quick", "objects"];

function Sheet() {
  const store = useStore();
  const tab = store.sheetTab.value;
  const models = store.job.status.value.job?.models.length ?? 0;
  const name: Record<SheetTab, string> = {
    presets: t("presets_title"),
    quick: t("quick_title"),
    objects: models ? `${t("objects_title")} · ${models}` : t("objects_title"),
  };
  const move = (event: KeyboardEvent) => {
    const step = event.key === "ArrowRight" ? 1 : event.key === "ArrowLeft" ? -1 : 0;
    if (!step) return;
    const next = TABS[(TABS.indexOf(tab) + step + TABS.length) % TABS.length];
    store.sheetTab.value = next;
    document.getElementById(`sheet-tab-${next}`)?.focus();
  };
  return (
    <section class="sheet" aria-label={t("sheet_label")}>
      <div class="segmented sheet-tabs" role="tablist" onKeyDown={move}>
        {TABS.map((id) => (
          <button
            key={id}
            id={`sheet-tab-${id}`}
            type="button"
            role="tab"
            aria-selected={tab === id}
            aria-controls="sheet-body"
            tabIndex={tab === id ? 0 : -1}
            onClick={() => {
              store.sheetTab.value = id;
              store.openTile.value = null;
            }}
          >
            {name[id]}
          </button>
        ))}
      </div>
      <div class="sheet-body" id="sheet-body" role="tabpanel" aria-labelledby={`sheet-tab-${tab}`}>
        {tab === "presets" && (
          <>
            <Presets />
            <Notices />
          </>
        )}
        {tab === "quick" && (
          <>
            {store.loading.value !== "ready" && <Presets />}
            <QuickSettings />
          </>
        )}
        {tab === "objects" && <Objects />}
      </div>
      <Actions />
    </section>
  );
}

export function Prepare() {
  if (!desktop.value) {
    return (
      <main class="prepare mobile">
        <Warnings />
        <PlateArea />
        <Sheet />
      </main>
    );
  }
  return (
    <main class="prepare columns">
      <div class="column left">
        <Presets />
        <Objects />
        <Notices />
      </div>
      <div class="column centre">
        <Warnings />
        <PlateArea />
      </div>
      <div class="column right">
        <QuickSettings />
        <div class="panel bottom">
          <Actions />
        </div>
      </div>
    </main>
  );
}

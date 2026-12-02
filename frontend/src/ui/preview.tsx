// The sliced job: layer viewer with its slider and legend, the estimate, the changes of this job
// and sending to the printer (confirmed before a print).
import { useState } from "preact/hooks";
import { type JobView, jobUrl, PRESET_TYPES } from "../core/api.ts";
import { configOf } from "../core/editor.ts";
import { duration, grams, metersFromMm, millimetres } from "../core/format.ts";
import { code, has, lang, settingName, t } from "../i18n/index.ts";
import { Card, JobProblem, Warnings } from "./common.tsx";
import { desktop, useStore } from "./context.ts";
import { Icon } from "./icons.tsx";
import { readable } from "./readable.ts";
import { type LayerInfo, LayerView, type ViewerStatus } from "./viewers.tsx";

function Legend({ info }: { info: LayerInfo | null }) {
  if (!info) return null;
  return (
    <ul class="legend" aria-label={t("legend_title")}>
      {info.legend.map((entry) => (
        <li key={entry.name}>
          <span class="swatch" style={{ background: entry.color }} aria-hidden="true" />
          {has(`type_${entry.slug}`) && entry.slug !== "other"
            ? t(`type_${entry.slug}`)
            : entry.name}
        </li>
      ))}
    </ul>
  );
}

function Estimate({ job, layers }: { job: JobView; layers: number | null }) {
  const stats = job.stats;
  const na = t("not_available");
  const filament = [
    grams(lang.value, stats?.filament_g),
    metersFromMm(lang.value, stats?.filament_mm),
  ]
    .filter(Boolean)
    .join(" · ");
  return (
    <section class="panel estimate" data-testid="estimate">
      <p class="muted">{t("print_time")}</p>
      <p class="big">{duration(lang.value, stats?.print_time_s) ?? na}</p>
      <dl>
        <dt>{t("stat_filament")}</dt>
        <dd>{filament || na}</dd>
        <dt>{t("stat_layers")}</dt>
        <dd>{layers ?? na}</dd>
        <dt>{t("stat_file")}</dt>
        <dd class="file-name">{job.gcode_name}</dd>
      </dl>
    </section>
  );
}

function JobChanges() {
  const editor = useStore().editor.value;
  const config = configOf(editor);
  const keys = Object.keys(editor.overrides);
  if (keys.length === 0) return null;
  return (
    <section class="panel changes">
      <h2>{t("changed_in_job")}</h2>
      <ul>
        {keys.map((key) => (
          <li key={key}>
            <span>{settingName(key)}</span>
            <span class="accent">
              {readable(key, editor.preset[key])} → {readable(key, config.raw(key))}
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}

function PresetSummary() {
  const store = useStore();
  const profiles = store.profiles.value;
  const choice = store.choice.value;
  return (
    <section class="panel summary">
      <h2>{t("presets_title")}</h2>
      <dl>
        {PRESET_TYPES.map((type) => (
          <div key={type}>
            <dt>{t(`preset_${type}`)}</dt>
            <dd>{profiles?.[type].find((p) => p.id === choice[type])?.name}</dd>
          </div>
        ))}
      </dl>
      <button type="button" class="link" onClick={() => store.go("prepare")}>
        {t("change_in_prepare")}
      </button>
    </section>
  );
}

export function SendPanel({ job }: { job: JobView }) {
  const store = useStore();
  const send = store.job.status.value.send;
  const [last, setLast] = useState<"upload" | "print">("upload");
  const configured = store.config.value?.printer_configured === true;
  const sending = send.status === "sending" || store.outdated();
  const print = () => {
    setLast("print");
    store.confirmPrint.value = true;
  };
  const upload = () => {
    setLast("upload");
    void store.job.send(false);
  };
  return (
    <div class="actions send" data-testid="send">
      {!configured && <p class="muted small">{code("error", "printer_not_configured")}</p>}
      {send.status === "failed" && (
        <Card kind="error" title={t("upload_failed_title")}>
          <p>{code("error", send.error ?? "unknown_error")}</p>
          <p class="muted">{t("gcode_kept")}</p>
          <button type="button" class="button" onClick={last === "print" ? print : upload}>
            {t("retry")}
          </button>
        </Card>
      )}
      {sending && <p role="status">{t("sending")}</p>}
      {send.status === "sent" && (
        <Card kind="ok" title={t("sent")}>
          {null}
        </Card>
      )}
      {send.status === "printing" && (
        <Card kind="ok" title={t("sent_printing")}>
          {null}
        </Card>
      )}
      {send.status === "not_started" && (
        <Card kind="warn" title={t("sent_not_started")}>
          {null}
        </Card>
      )}
      <button
        type="button"
        class="button primary"
        data-testid="upload-print"
        disabled={!configured || sending}
        onClick={print}
      >
        {t("upload_print")}
      </button>
      <div class="send-row">
        <button
          type="button"
          class="button"
          data-testid="upload"
          disabled={!configured || sending}
          onClick={upload}
        >
          <Icon name="upload" />
          {t("upload_only")}
        </button>
        <a
          class="button"
          data-testid="download"
          href={jobUrl(job.id, "gcode")}
          download={job.gcode_name}
        >
          {t("download_gcode")}
        </a>
      </div>
    </div>
  );
}

export function Preview() {
  const store = useStore();
  const status = store.job.status.value;
  const job = status.job;
  const [info, setInfo] = useState<LayerInfo | null>(null);
  const [layer, setLayer] = useState<number | null>(null);
  const [viewer, setViewer] = useState<ViewerStatus>("loading");
  const bed = configOf(store.editor.value).raw("bed_shape");

  if (job?.state !== "done" || store.outdated()) {
    return (
      <main class="preview empty">
        <JobProblem />
        <p>{t("preview_empty")}</p>
        <button type="button" class="button" onClick={() => store.go("prepare")}>
          {t("back_to_plate")}
        </button>
      </main>
    );
  }

  const total = info?.layerCount ?? 0;
  const current = Math.min(layer ?? total, total);
  const z = info && current > 0 ? info.layerZ[current - 1] : 0;
  const step = (n: number) => setLayer(Math.min(total, Math.max(1, current + n)));

  const view = (
    <div class="layers" data-testid="layers">
      <LayerView
        url={`${jobUrl(job.id, "preview")}?s=${status.revision}`}
        bedShape={bed}
        label={t("preview_title")}
        layer={layer}
        onStatus={setViewer}
        onLoaded={(loaded) => {
          setInfo(loaded);
          setLayer(null);
        }}
      />
      {viewer === "loading" && <p class="plate-note">{t("layers_loading")}</p>}
      {viewer === "no-webgl" && <p class="plate-note">{t("viewer_unavailable")}</p>}
      {viewer === "failed" && <p class="plate-note">{t("viewer_failed")}</p>}
      {viewer === "ready" && total > 0 && (
        <div class="layer-control">
          <button
            type="button"
            class="button icon-only"
            aria-label={t("layer_up")}
            onClick={() => step(1)}
          >
            <Icon name="up" />
          </button>
          <input
            type="range"
            class="layer-slider"
            data-testid="layer"
            min={1}
            max={total}
            value={current}
            aria-label={t("layer_slider")}
            aria-valuetext={t("layer_label", {
              n: current,
              total,
              z: millimetres(lang.value, z),
            })}
            onInput={(e) => setLayer(Number((e.target as HTMLInputElement).value))}
          />
          <button
            type="button"
            class="button icon-only"
            aria-label={t("layer_down")}
            onClick={() => step(-1)}
          >
            <Icon name="down" />
          </button>
        </div>
      )}
      {viewer === "ready" && total > 0 && (
        <p class="layer-label" data-testid="layer-label">
          {current}/{total} · Z {millimetres(lang.value, z)}
        </p>
      )}
    </div>
  );

  if (!desktop.value) {
    return (
      <main class="preview mobile">
        <Warnings />
        {view}
        <section class="sheet">
          <div class="sheet-body">
            <Estimate job={job} layers={info?.layerCount ?? null} />
            <details>
              <summary>{t("legend_title")}</summary>
              <Legend info={info} />
            </details>
            <JobChanges />
          </div>
          <SendPanel job={job} />
        </section>
      </main>
    );
  }
  return (
    <main class="preview columns">
      <div class="column left">
        <PresetSummary />
        <section class="panel">
          <h2>{t("legend_title")}</h2>
          <Legend info={info} />
        </section>
      </div>
      <div class="column centre">
        <Warnings />
        {view}
      </div>
      <div class="column right">
        <Estimate job={job} layers={info?.layerCount ?? null} />
        <JobChanges />
        <div class="panel bottom">
          <SendPanel job={job} />
        </div>
      </div>
    </main>
  );
}

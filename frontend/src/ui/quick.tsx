// The six quick settings (D35, D38): tiles, and the panel of the open tile.
import { configOf, isChanged } from "../core/editor.ts";
import { t } from "../i18n/index.ts";
import { useStore } from "./context.ts";
import { SettingRow } from "./fields.tsx";
import { Icon } from "./icons.tsx";

export const QUICK: { id: string; keys: string[] }[] = [
  { id: "layer_height", keys: ["layer_height", "first_layer_height"] },
  { id: "infill", keys: ["fill_density", "fill_pattern"] },
  { id: "walls", keys: ["perimeters", "top_solid_layers", "bottom_solid_layers"] },
  {
    id: "supports",
    keys: ["support_material", "support_material_buildplate_only", "support_material_style"],
  },
  { id: "brim", keys: ["brim_type", "brim_width"] },
  {
    id: "temperatures",
    keys: [
      "first_layer_temperature",
      "temperature",
      "first_layer_bed_temperature",
      "bed_temperature",
    ],
  },
];

function useTileValue(): (id: string) => string {
  const editor = useStore().editor.value;
  const config = configOf(editor);
  // Numbers are written with a dot in every language (D50), as in the fields and the .ini.
  const number = (key: string, digits = 2) => {
    const value = config.num(key);
    return Number.isFinite(value)
      ? new Intl.NumberFormat("en-US", {
          maximumFractionDigits: digits,
          useGrouping: false,
        }).format(value)
      : "—";
  };
  return (id) => {
    switch (id) {
      case "layer_height":
        return config.has("layer_height") ? `${number("layer_height")} mm` : "—";
      case "infill":
        return config.has("fill_density") ? `${number("fill_density", 1)}%` : "—";
      case "walls":
        return number("perimeters", 0);
      case "supports":
        if (!config.has("support_material")) return "—";
        return t(config.on("support_material") ? "on" : "off");
      case "brim": {
        const type = config.first("brim_type");
        if (!config.has("brim_type")) return "—";
        if (type === "no_brim") return t("brim_none");
        const width = config.has("brim_width") ? `${number("brim_width", 1)} mm` : "";
        return t(`brim_${type}`, { width }).trim();
      }
      default:
        return `${number("temperature", 0)}/${number("bed_temperature", 0)}`;
    }
  };
}

export function QuickTiles() {
  const store = useStore();
  const editor = store.editor.value;
  const value = useTileValue();
  const open = store.openTile.value;
  return (
    <div class="tiles">
      {QUICK.map((tile) => {
        const changed = tile.keys.some((k) => isChanged(editor, k));
        return (
          <button
            key={tile.id}
            type="button"
            class={`tile${changed ? " changed" : ""}${open === tile.id ? " open" : ""}`}
            data-testid={`tile-${tile.id}`}
            aria-expanded={open === tile.id}
            onClick={() => {
              store.openTile.value = open === tile.id ? null : tile.id;
            }}
          >
            <span class="tile-name">
              {t(`quick_${tile.id}`)}
              {changed && (
                <>
                  <span class="dot" aria-hidden="true">
                    {" •"}
                  </span>
                  <span class="visually-hidden">, {t("quick_changed")}</span>
                </>
              )}
            </span>
            <span class="tile-value">{value(tile.id)}</span>
          </button>
        );
      })}
    </div>
  );
}

export function QuickPanel({ closeLabel }: { closeLabel: "close" | "done" }) {
  const store = useStore();
  const tile = QUICK.find((q) => q.id === store.openTile.value);
  if (!tile) return null;
  const note = tile.id === "supports" && store.editor.value.auto.includes("support_material_auto");
  const close = () => {
    store.openTile.value = null;
  };
  return (
    <section class="quick-panel" aria-labelledby="quick-panel-title">
      <div class="panel-head">
        <h3 id="quick-panel-title">{t(`quick_${tile.id}`)}</h3>
        <button
          type="button"
          class={closeLabel === "done" ? "button small" : "button icon-only"}
          aria-label={t(closeLabel)}
          onClick={close}
        >
          {closeLabel === "done" ? t("done") : <Icon name="close" />}
        </button>
      </div>
      {note && (
        <p class="note" role="status">
          <Icon name="info" />
          {t("auto_support_note")}
        </p>
      )}
      {tile.keys.map((key) => (
        <SettingRow key={key} name={key} compact />
      ))}
    </section>
  );
}

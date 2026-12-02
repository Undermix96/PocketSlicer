// Values as people read them: choice names, On/Off, units. Never raw keys (D40).
import { setting } from "../core/catalog.ts";
import { toField } from "../core/values.ts";
import { has, t } from "../i18n/index.ts";

export function unitText(key: string): string {
  const unit = setting(key)?.unit;
  return unit ? t(`unit.${unit}`) : "";
}

export function choiceText(key: string, value: string): string {
  const id = `enum.${key}.${value}`;
  return has(id) ? t(id) : value;
}

export function readable(key: string, raw: string | undefined): string {
  if (raw === undefined) return t("not_in_presets");
  const spec = setting(key);
  if (!spec) return raw;
  const text = toField(spec, raw);
  if (text === "nil") return t("not_set");
  if (text === "") return t("empty_value");
  if (spec.type === "bool" || spec.type === "bools") return t(text === "1" ? "on" : "off");
  if (spec.type === "enum" || spec.type === "enums") return choiceText(key, text);
  const line = text.replace(/\s*\n\s*/g, " ⏎ ");
  const short = line.length > 40 ? `${line.slice(0, 39)}…` : line;
  const percent = spec.type === "percent" || spec.type === "percents";
  if (percent) return `${short} %`;
  const unit = spec.unit && /^(mm|mm_s|deg|deg_c|layers|g|s|percent)$/.test(spec.unit);
  return unit && !short.endsWith("%") ? `${short} ${unitText(key)}` : short;
}

// Preset values and overrides: from the `.ini` text to what a field shows and back, and the
// checks on typed values (D47: shown as errors, never corrected). The checks mirror the backend
// (src/pocketslicer/domain/options.py, D24, D30), which stays the authority.
//
// Only the first extruder is edited (R14): for list types a field shows item 0 and an override
// keeps the other items as the preset has them.
import type { Setting } from "./catalog.ts";

const COMMA_LISTS = new Set([
  "bools",
  "ints",
  "floats",
  "percents",
  "enums",
  "points",
  "floats_or_percents",
]);

// Do not break: ASCII digits only, as the backend (a Unicode digit is read as 0 by the engine).
const NUMBER = /^[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?$/;
const INTEGER = /^[+-]?[0-9]+$/;
const POINT =
  /^[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?x[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?$/;
const INT_MIN = -(2 ** 31);
const INT_MAX = 2 ** 31 - 1;
const MAX_VALUE_LENGTH = 65536;

// Characters the backend refuses in a value (`is_single_line`): control characters but TAB, the
// Unicode line separators and lone surrogates.
// biome-ignore lint/suspicious/noControlCharactersInRegex: they are what is looked for
const FORBIDDEN = /[\u0000-\u0008\u000a-\u001f\u007f\u0085\u2028\u2029]|\p{Surrogate}/u;

// Percent settings per extruder or per filament where a typed "%" is an error (brief §3).
const NO_PERCENT_SIGN = new Set([
  "retract_before_wipe",
  "filament_retract_before_wipe",
  "filament_shrinkage_compensation_xy",
  "filament_shrinkage_compensation_z",
  "filament_purge_multiplier",
]);

const THUMBNAIL = "[0-9]+x[0-9]+(?:/(?:PNG|JPG|QOI))?";
const THUMBNAILS = new RegExp(`^\\s*(?:${THUMBNAIL}(?:\\s*,\\s*${THUMBNAIL})*)?\\s*$`, "i");

// PrusaSlicer's reserved G-code comments (GCodeProcessor::Reserved_Tags, 2.9.7).
const RESERVED_TAGS = [
  "TYPE:",
  "WIPE_START",
  "WIPE_END",
  "HEIGHT:",
  "WIDTH:",
  "LAYER_CHANGE",
  "COLOR_CHANGE",
  "PAUSE_PRINT",
  "CUSTOM_GCODE",
  "_GP_FIRST_LINE_M73_PLACEHOLDER",
  "_GP_LAST_LINE_M73_PLACEHOLDER",
  "_GP_ESTIMATED_PRINTING_TIME_PLACEHOLDER",
];

/** Custom G-code lines that would confuse the preview and the time estimate: a warning only. */
export function reservedLines(spec: Setting, field: string): string[] {
  if (spec.multiline !== "gcode") return [];
  return field
    .split("\n")
    .map((line) => line.trim())
    .filter((line) => RESERVED_TAGS.some((tag) => line.startsWith(`;${tag}`)))
    .slice(0, 5);
}

/** PrusaSlicer's parse_custom_parameters: empty, or a JSON object of plain values. */
function customParametersOk(text: string): boolean {
  if (text === "") return true;
  try {
    const value: unknown = JSON.parse(text);
    if (typeof value !== "object" || value === null || Array.isArray(value)) return false;
    return Object.values(value).every((v) => v === null || typeof v !== "object");
  } catch {
    return false;
  }
}

/** Values the engine silently rewrites, refused by the backend (D30). */
const REWRITTEN: Record<string, number> = {
  perimeter_acceleration: 25,
  infill_acceleration: 50,
  skirt_height: -1,
};

export type ValueError =
  | { code: "required" }
  | { code: "not_a_number" }
  | { code: "not_an_integer" }
  | { code: "out_of_range"; min?: number; max?: number }
  | { code: "no_percent" }
  | { code: "refused" }
  | { code: "invalid_choice" }
  | { code: "invalid_point" }
  | { code: "one_line" }
  | { code: "invalid_characters" }
  | { code: "invalid_thumbnails" }
  | { code: "invalid_custom_parameters" }
  | { code: "too_long" };

/** PrusaSlicer's escape_string_cstyle (Config.cpp, 2.9.7). */
export function escapeString(text: string): string {
  return text.replace(/[\\\r\n]/g, (c) => (c === "\\" ? "\\\\" : c === "\n" ? "\\n" : "\\r"));
}

export function unescapeString(text: string): string {
  return text.replace(/\\([\s\S])/g, (_, c: string) => (c === "n" ? "\n" : c === "r" ? "\r" : c));
}

/** PrusaSlicer's unescape_strings_cstyle: `;`-separated, optionally quoted items. */
export function splitStrings(text: string): string[] {
  const out: string[] = [];
  if (text === "") return out;
  let i = 0;
  const blank = () => {
    while (text[i] === " " || text[i] === "\t") i += 1;
  };
  for (;;) {
    blank();
    if (i >= text.length) return out;
    let item = "";
    if (text[i] === '"') {
      for (i += 1; i < text.length && text[i] !== '"'; i += 1) {
        let c = text[i];
        if (c === "\\" && i + 1 < text.length) {
          i += 1;
          c = text[i] === "n" ? "\n" : text[i] === "r" ? "\r" : text[i];
        }
        item += c;
      }
      i += 1;
    } else {
      for (; i < text.length && text[i] !== ";"; i += 1) item += text[i];
    }
    out.push(item);
    blank();
    if (i >= text.length) return out;
    if (text[i] !== ";") return out;
    i += 1;
    if (i >= text.length) {
      out.push("");
      return out;
    }
  }
}

/** PrusaSlicer's escape_strings_cstyle. */
export function joinStrings(items: string[]): string {
  return items
    .map((item) => {
      const quote = (items.length === 1 && item === "") || /[ ;\t\\"\r\n]/.test(item);
      if (!quote) return item;
      const body = item.replace(/[\\"\r\n]/g, (c) =>
        c === "\n" ? "\\n" : c === "\r" ? "\\r" : `\\${c}`,
      );
      return `"${body}"`;
    })
    .join(";");
}

/** The comma-separated items of a numeric list value. */
export function listItems(raw: string): string[] {
  return raw.split(",").map((s) => s.trim());
}

/** What the field of a setting shows for an `.ini` value. */
export function toField(spec: Setting, raw: string): string {
  if (spec.raw) return raw;
  if (spec.type === "strings") return splitStrings(raw)[0] ?? "";
  if (spec.type === "string") return unescapeString(raw);
  const item = COMMA_LISTS.has(spec.type) ? (listItems(raw)[0] ?? "") : raw;
  if ((spec.type === "percent" || spec.type === "percents") && item !== "nil") {
    return item.replace(/%$/, "");
  }
  return item;
}

function isNumeric(spec: Setting): boolean {
  return /^(int|float|percent)/.test(spec.type);
}

/** Field text -> the form PrusaSlicer writes for one item. A decimal comma is accepted. */
function toItem(spec: Setting, field: string): string {
  if (!isNumeric(spec)) return field;
  // "1,000" could mean one or one thousand: left as typed, so it is refused (D47).
  const typed = field.trim();
  const text = /^[+-]?[1-9][0-9]*,[0-9]{3}%?$/.test(typed)
    ? typed
    : typed.replace(/^([+-]?[0-9]*),([0-9]+%?)$/, "$1.$2");
  if (text === "nil") return text;
  if ((spec.type === "percent" || spec.type === "percents") && !text.endsWith("%")) {
    return text === "" ? text : `${text}%`;
  }
  return text;
}

/** The `.ini` value for a field, keeping the preset's other list items. */
export function toIni(spec: Setting, field: string, presetRaw: string): string {
  if (spec.raw) return field;
  if (spec.type === "strings") {
    const items = splitStrings(presetRaw);
    items[0] = field;
    return joinStrings(items);
  }
  if (spec.type === "string") return escapeString(field);
  const item = toItem(spec, field);
  if (!COMMA_LISTS.has(spec.type)) return item;
  const items = listItems(presetRaw);
  items[0] = item;
  return items.join(",");
}

function rangeError(spec: Setting, value: number): ValueError | null {
  if (
    !Number.isFinite(value) ||
    (spec.min !== undefined && value < spec.min) ||
    (spec.max !== undefined && value > spec.max)
  ) {
    return { code: "out_of_range", min: spec.min, max: spec.max };
  }
  return null;
}

/** The error of a typed field value, or null when the backend will accept it. */
export function checkField(
  key: string,
  spec: Setting,
  field: string,
  presetRaw = "",
): ValueError | null {
  // The server limits and checks the value as it is sent, escaped and joined.
  const sent = toIni(spec, field, presetRaw);
  if (field.length > MAX_VALUE_LENGTH || sent.length > MAX_VALUE_LENGTH) {
    return { code: "too_long" };
  }
  if (spec.raw || spec.type === "string" || spec.type === "strings") {
    if (!spec.multiline && /[\r\n]/.test(field)) return { code: "one_line" };
    if (FORBIDDEN.test(sent)) return { code: "invalid_characters" };
    if (key === "thumbnails" && !THUMBNAILS.test(field)) return { code: "invalid_thumbnails" };
    if (key.startsWith("custom_parameters_") && !customParametersOk(field)) {
      return { code: "invalid_custom_parameters" };
    }
    return null;
  }
  if (NO_PERCENT_SIGN.has(key) && field.includes("%")) return { code: "no_percent" };
  const item = toItem(spec, field);
  if (item === "nil" && spec.nullable) return null;
  if (item === "") return { code: "required" };
  switch (spec.type) {
    case "bool":
    case "bools":
      return item === "0" || item === "1" ? null : { code: "invalid_choice" };
    case "enum":
    case "enums":
      return spec.enum?.includes(item) ? null : { code: "invalid_choice" };
    case "point":
    case "points":
      return POINT.test(item) ? null : { code: "invalid_point" };
    case "int":
    case "ints": {
      if (!NUMBER.test(item)) return { code: "not_a_number" };
      if (!INTEGER.test(item)) return { code: "not_an_integer" };
      const value = Number(item);
      if (REWRITTEN[key] === value) return { code: "refused" };
      // With no minimum in the source, the desktop program's floor is 0 (brief §3).
      const limited = { ...spec, min: spec.min ?? 0 };
      if (value < INT_MIN || value > INT_MAX) {
        return { code: "out_of_range", min: limited.min, max: spec.max };
      }
      return rangeError(limited, value);
    }
    default: {
      const percent = item.endsWith("%");
      const number = percent ? item.slice(0, -1) : item;
      if (percent && (spec.type === "float" || spec.type === "floats")) {
        return { code: "no_percent" };
      }
      // Offered in mm only: the engine refuses a percentage that does not fit (D33, brief §3).
      if (percent && key === "first_layer_height") return { code: "no_percent" };
      if (!NUMBER.test(number)) return { code: "not_a_number" };
      const value = Number(number);
      if (!percent && REWRITTEN[key] === value) return { code: "refused" };
      return rangeError(spec, value);
    }
  }
}

/** True when two `.ini` values mean the same for the field (0.2 and 0.20 do). */
export function sameValue(spec: Setting, a: string, b: string): boolean {
  if (a === b) return true;
  if (spec.raw) return false;
  const x = toField(spec, a);
  const y = toField(spec, b);
  if (x === y) return true;
  if (!isNumeric(spec)) return false;
  const part = (s: string) => ({ n: Number(s.replace(/%$/, "")), p: s.endsWith("%"), s });
  const p = part(x);
  const q = part(y);
  return p.s !== "" && q.s !== "" && p.n === q.n && p.p === q.p;
}

/** `sameValue` for every item: true when an override would change nothing at all. */
export function sameRaw(spec: Setting, a: string, b: string): boolean {
  if (a === b) return true;
  if (spec.raw || spec.type === "string") return false;
  if (spec.type === "strings") {
    const x = splitStrings(a);
    const y = splitStrings(b);
    return x.length === y.length && x.every((item, i) => item === y[i]);
  }
  if (!COMMA_LISTS.has(spec.type)) return sameValue(spec, a, b);
  const x = listItems(a);
  const y = listItems(b);
  return x.length === y.length && x.every((item, i) => sameValue(spec, item, y[i]));
}

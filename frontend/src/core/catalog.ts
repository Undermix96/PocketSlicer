// The generated settings catalogue (D46) with its types.
import data from "../generated/catalog.json" with { type: "json" };

export type TabId = "print" | "filament" | "printer";
export type Mode = "simple" | "advanced";

export type SettingType =
  | "bool"
  | "bools"
  | "int"
  | "ints"
  | "float"
  | "floats"
  | "percent"
  | "percents"
  | "float_or_percent"
  | "floats_or_percents"
  | "enum"
  | "enums"
  | "string"
  | "strings"
  | "point"
  | "points";

export interface Setting {
  type: SettingType;
  mode: Mode;
  unit?: string;
  min?: number;
  max?: number;
  nullable?: boolean;
  enum?: string[];
  /** multi-line text stored with escapes in the `.ini` (D49) */
  multiline?: "gcode" | "text";
  /** edited as the raw `.ini` text (D49) */
  raw?: boolean;
}

export interface Group {
  id: string;
  keys: string[];
}
export interface Page {
  id: string;
  groups: Group[];
}
export interface Tab {
  id: TabId;
  pages: Page[];
}

export const TABS = data.tabs as unknown as Tab[];
export const SETTINGS = data.settings as unknown as Record<string, Setting>;

export function setting(key: string): Setting | undefined {
  return Object.hasOwn(SETTINGS, key) ? SETTINGS[key] : undefined;
}

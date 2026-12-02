// All visible text (D18): hand-written en.json/it.json plus the generated setting names (D46).
// The language follows the browser; English is the default.
import { signal } from "@preact/signals";
import settingsEn from "../generated/settings.en.json" with { type: "json" };
import en from "./en.json" with { type: "json" };

export type Lang = "en" | "it";

// English is always there (the fallback); Italian is its own chunk, fetched only when the
// browser asks for it, so an English user does not download it.
const TEXTS: Record<Lang, Record<string, string>> = {
  en: { ...settingsEn, ...en },
  it: {},
};

export const lang = signal<Lang>("en");

/** Switches the language, fetching its texts first. English stays when they cannot be fetched. */
export async function setLanguage(next: Lang): Promise<void> {
  if (next === "it" && Object.keys(TEXTS.it).length === 0) {
    try {
      const [settings, texts] = await Promise.all([
        import("../generated/settings.it.json"),
        import("./it.json"),
      ]);
      TEXTS.it = { ...settings.default, ...texts.default };
    } catch {
      return;
    }
  }
  lang.value = next;
}

export function pickLanguage(languages: readonly string[]): Lang {
  for (const l of languages) {
    const base = l.toLowerCase().slice(0, 2);
    if (base === "en" || base === "it") return base;
  }
  return "en";
}

export function has(key: string): boolean {
  return Object.hasOwn(TEXTS.en, key);
}

export function t(key: string, vars: Record<string, string | number> = {}): string {
  let text = TEXTS[lang.value][key] ?? TEXTS.en[key] ?? key;
  // A function replacement: "$&" inside a value (engine text, D26) stays literal.
  for (const [name, value] of Object.entries(vars)) {
    text = text.replace(`{${name}}`, () => String(value));
  }
  return text;
}

/** The text of a stable code of the backend, e.g. `code("error", "queue_full")`. */
export function code(prefix: "error" | "warning", value: string, parameter?: string): string {
  const key = `${prefix}_${value}`;
  const name = parameter ? settingName(parameter) : "";
  return t(has(key) ? key : "unknown_error", { parameter: name });
}

export function settingName(key: string): string {
  return has(`label.${key}`) ? t(`label.${key}`) : key;
}

/** The English name too, so a search works with either. */
export function englishName(key: string): string {
  return TEXTS.en[`label.${key}`] ?? key;
}

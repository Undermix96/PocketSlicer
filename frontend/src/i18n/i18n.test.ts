// The texts of the app (D18): both languages complete, and every text the code asks for exists.
import { describe, expect, test } from "vitest";
import { DIALOG_IDS, REASONS } from "../core/rules.ts";
import en from "./en.json" with { type: "json" };
import it from "./it.json" with { type: "json" };

// The source of the screens, to find the texts they ask for.
const modules = import.meta.glob("../ui/*.{ts,tsx}", {
  query: "?raw",
  import: "default",
  eager: true,
}) as Record<string, string>;
const sources = Object.values(modules);
const texts = en as Record<string, string>;

describe("texts", () => {
  test("both languages have the same keys, none empty", () => {
    expect(Object.keys(it).sort()).toEqual(Object.keys(en).sort());
    for (const lang of [en, it] as Record<string, string>[]) {
      expect(Object.values(lang).filter((v) => v.trim() === "")).toEqual([]);
    }
  });

  test("placeholders match", () => {
    const names = (s: string) => (s.match(/\{\w+\}/g) ?? []).sort().join();
    for (const [key, text] of Object.entries(en)) {
      expect(names((it as Record<string, string>)[key]), key).toBe(names(text));
    }
  });

  test("every greyed-out reason is explained", () => {
    expect(REASONS.filter((r) => !texts[`reason.${r}`])).toEqual([]);
    const unused = Object.keys(texts).filter(
      (k) => k.startsWith("reason.") && !REASONS.includes(k.slice(7)),
    );
    expect(unused).toEqual([]);
  });

  test("every confirmation has its title and text", () => {
    for (const id of DIALOG_IDS) {
      expect(texts[`dialog.${id}.title`], id).toBeTruthy();
      expect(texts[`dialog.${id}.text`], id).toBeTruthy();
    }
  });

  test("every text the screens ask for by a fixed key exists", () => {
    const used = new Set<string>();
    for (const source of sources) {
      for (const m of source.matchAll(/\bt\(\s*"([a-zA-Z_.]+)"/g)) used.add(m[1]);
    }
    // Keys composed at run time: quick_<tile>, preset_<type>, tab_<id>, mode_<m>, brim_<type>,
    // invalid_<code>, sent states, page/group/unit/enum/label (generated).
    const missing = [...used].filter((k) => !(k in texts) && !k.startsWith("label."));
    expect(missing).toEqual([]);
  });

  test("the keys composed at run time exist for every value", () => {
    const need = [
      ...["layer_height", "infill", "walls", "supports", "brim", "temperatures"].map(
        (t) => `quick_${t}`,
      ),
      ...["printer", "filament", "print"].flatMap((t) => [`preset_${t}`, `tab_${t}`]),
      ...["simple", "advanced"].map((m) => `mode_${m}`),
      ...["outer_only", "inner_only", "outer_and_inner"].map((b) => `brim_${b}`),
      ...[
        "required",
        "not_a_number",
        "not_an_integer",
        "out_of_range",
        "no_percent",
        "refused",
        "invalid_choice",
        "invalid_point",
        "one_line",
        "too_long",
        "invalid_characters",
        "invalid_thumbnails",
        "invalid_custom_parameters",
      ].map((c) => `invalid_${c}`),
    ];
    expect(need.filter((k) => !(k in texts))).toEqual([]);
  });
});

import { describe, expect, test } from "vitest";
import { SETTINGS, type Setting } from "./catalog.ts";
import * as format from "./format.ts";
import {
  checkField,
  escapeString,
  joinStrings,
  sameRaw,
  splitStrings,
  toField,
  toIni,
  unescapeString,
} from "./values.ts";

const s = (key: string): Setting => SETTINGS[key];
const code = (key: string, text: string) => checkField(key, s(key), text)?.code ?? null;

describe("PrusaSlicer string escapes", () => {
  const texts = ["", "G28", 'G28 ; home\nM117 "x"', "a\\n", "tab\there", "\r\n", "è ;"];

  test.each(texts)("round trips %j", (text) => {
    expect(unescapeString(escapeString(text))).toBe(text);
    expect(splitStrings(joinStrings([text]))).toEqual([text]);
    expect(splitStrings(joinStrings([text, "b"]))).toEqual([text, "b"]);
    expect(escapeString(text)).not.toMatch(/[\r\n]/);
    expect(joinStrings([text])).not.toMatch(/[\r\n]/);
  });

  test("written as PrusaSlicer writes them", () => {
    expect(escapeString("G28\nG1 X\\1")).toBe("G28\\nG1 X\\\\1");
    expect(joinStrings([""])).toBe('""');
    expect(joinStrings(["PLA", "a b"])).toBe('PLA;"a b"');
    expect(splitStrings('"a;b";c;')).toEqual(["a;b", "c", ""]);
  });

  test("a multi-line G-code field keeps its lines", () => {
    const raw = "G28\\nM117 hi";
    expect(toField(s("start_gcode"), raw)).toBe("G28\nM117 hi");
    expect(toIni(s("start_gcode"), "G28\nM117 hi", raw)).toBe(raw);
    expect(toField(s("start_filament_gcode"), '"M1\\nM2";"; other"')).toBe("M1\nM2");
    expect(toIni(s("start_filament_gcode"), "M3", '"M1\\nM2";"; other"')).toBe('M3;"; other"');
  });

  test("raw settings are shown and sent as written", () => {
    expect(toField(s("bed_shape"), "0x0,10x0,10x10")).toBe("0x0,10x0,10x10");
    expect(toIni(s("bed_shape"), "0x0,5x0,5x5", "x")).toBe("0x0,5x0,5x5");
  });
});

describe("lists and percents", () => {
  test("only the first item is shown and replaced (R14)", () => {
    expect(toField(s("temperature"), "215,230")).toBe("215");
    expect(toIni(s("temperature"), "200", "215,230")).toBe("200,230");
  });

  test("percent settings get the % back", () => {
    expect(toField(s("fill_density"), "15%")).toBe("15");
    expect(toIni(s("fill_density"), "20", "15%")).toBe("20%");
    expect(toIni(s("filament_retract_before_wipe"), "nil", "70%")).toBe("nil");
  });

  test("a decimal comma is accepted and sent as a point", () => {
    expect(code("layer_height", "0,15")).toBeNull();
    expect(toIni(s("layer_height"), "0,15", "0.2")).toBe("0.15");
  });

  test("equal values in another spelling are not a change", () => {
    expect(sameRaw(s("layer_height"), "0.2", "0.20")).toBe(true);
    expect(sameRaw(s("temperature"), "215,230", "215,231")).toBe(false);
    expect(sameRaw(s("first_layer_height"), "50%", "50")).toBe(false);
  });
});

describe("checks on typed values (D47, D24, D30)", () => {
  test.each([
    ["layer_height", "", "required"],
    ["layer_height", "abc", "not_a_number"],
    ["layer_height", "-1", "out_of_range"],
    ["layer_height", "0.2mm", "not_a_number"],
    ["layer_height", "٢", "not_a_number"],
    ["layer_height", "Infinity", "not_a_number"],
    ["layer_height", "1e999", "out_of_range"],
    ["perimeters", "2.5", "not_an_integer"],
    ["perimeters", "10001", "out_of_range"],
    ["temperature", "1501", "out_of_range"],
    ["first_layer_height", "50%", "no_percent"],
    ["bridge_speed", "50%", "no_percent"],
    ["perimeter_acceleration", "25", "refused"],
    ["infill_acceleration", "50", "refused"],
    ["skirt_height", "-1", "refused"],
    ["fill_density", "101", "out_of_range"],
    ["fill_pattern", "nonsense", "invalid_choice"],
    ["output_filename_format", "a\nb", "one_line"],
    ["bed_shape", "a\nb", "one_line"],
  ])("%s = %j is %s", (key, text, expected) => {
    expect(code(key, text)).toBe(expected);
  });

  test.each([
    ["layer_height", "0.2"],
    ["first_layer_height", "0.3"],
    ["external_perimeter_speed", "50%"],
    ["fill_density", "0"],
    ["start_gcode", "a\nb"],
    ["idle_temperature", "nil"],
    ["skirt_height", "1"],
  ])("%s = %j is accepted", (key, text) => {
    expect(code(key, text)).toBeNull();
  });

  test("every setting accepts a value at its limits and refuses one beyond", () => {
    for (const [key, spec] of Object.entries(SETTINGS)) {
      if (spec.raw || !/^(int|float|percent)/.test(spec.type)) continue;
      if (["perimeter_acceleration", "infill_acceleration", "skirt_height"].includes(key)) continue;
      for (const [limit, step] of [
        [spec.min, -1],
        [spec.max, 1],
      ] as const) {
        if (limit === undefined || Math.abs(limit) > 1e9) continue;
        expect(checkField(key, spec, String(limit)), `${key} ${limit}`).toBeNull();
        expect(checkField(key, spec, String(limit + step)), `${key} beyond`).not.toBeNull();
      }
    }
  });
});

describe("formatting", () => {
  test("locale-aware values, null when missing", () => {
    expect(format.duration("en", 3725)).toBe("1 hr 2 min");
    expect(format.duration("en", 12)).toBe("1 min");
    expect(format.duration("en", null)).toBeNull();
    expect(format.grams("it", 38.25)).toBe("38,3 g");
    expect(format.metersFromMm("en", 12600)).toBe("12.6 m");
    expect(format.millimetres("it", 23.6)).toBe("23,6 mm");
  });
});

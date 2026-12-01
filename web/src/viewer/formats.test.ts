// Invented buffers, laid out as domain/plate.py and domain/gcode_preview.py write them.
import { describe, expect, it } from "vitest";
import { decodeMesh, decodePreview } from "./formats.ts";
import { parseBedShape } from "./scene.ts";
import { typeSlug } from "./types.ts";

type Field = ["u8" | "u16" | "u32" | "f32", number] | ["str", string];

function pack(fields: Field[]): ArrayBuffer {
  const bytes: number[] = [];
  for (const [kind, value] of fields) {
    if (kind === "str") {
      for (const c of value) bytes.push(c.charCodeAt(0));
      continue;
    }
    const size = { u8: 1, u16: 2, u32: 4, f32: 4 }[kind];
    const view = new DataView(new ArrayBuffer(size));
    if (kind === "u8") view.setUint8(0, value);
    else if (kind === "u16") view.setUint16(0, value, true);
    else if (kind === "u32") view.setUint32(0, value, true);
    else view.setFloat32(0, value, true);
    bytes.push(...new Uint8Array(view.buffer));
  }
  return new Uint8Array(bytes).buffer;
}

const mesh = (lastIndex: number): Field[] => [
  ["str", "PSPM"],
  ["u16", 1],
  ["u32", 1],
  ["u32", 3],
  ["u32", 1],
  ...[0, 0, 0, 10, 0, 0, 0, 10, 5].map((v): Field => ["f32", v]),
  ["u32", 0],
  ["u32", 1],
  ["u32", lastIndex],
];

const preview = (type: number): Field[] => [
  ["str", "PSGP"],
  ["u16", 1],
  ...[100, 50, 0.5, 100, 50, 110, 60].map((v): Field => ["f32", v]),
  ["u8", 1],
  ["u8", 9],
  ["str", "Perimeter"],
  ["u32", 1],
  ["f32", 0.25],
  ["f32", 0.25],
  ["u32", 1],
  ["u8", type],
  ["u16", 450],
  ["u32", 2],
  ...[0, 0, 20, 20].map((v): Field => ["u16", v]),
];

describe("decodeMesh", () => {
  it("reads parts", () => {
    const [part] = decodeMesh(pack(mesh(2)));
    expect([...part.indices]).toEqual([0, 1, 2]);
    expect(part.positions[8]).toBe(5);
  });
  it("refuses an index past the vertices, trailing or missing bytes", () => {
    expect(() => decodeMesh(pack(mesh(3)))).toThrow("bad_format");
    expect(() => decodeMesh(pack([...mesh(2), ["u8", 0]]))).toThrow("bad_format");
    expect(() => decodeMesh(pack(mesh(2)).slice(0, -1))).toThrow();
  });
});

describe("decodePreview", () => {
  it("reads layers and scales coordinates", () => {
    const p = decodePreview(pack(preview(0)));
    expect(p.types).toEqual(["Perimeter"]);
    expect([...p.xy]).toEqual([100, 50, 110, 60]);
    expect([...p.layerPathStart]).toEqual([0, 1]);
    expect([...p.pathStart]).toEqual([0, 2]);
    expect(p.pathWidth[0]).toBeCloseTo(0.45);
  });
  it("refuses an unknown type, trailing bytes or a wrong magic", () => {
    expect(() => decodePreview(pack(preview(1)))).toThrow("bad_format");
    expect(() => decodePreview(pack([...preview(0), ["u8", 0]]))).toThrow("bad_format");
    expect(() => decodePreview(pack(mesh(2)))).toThrow("bad_format");
  });
});

describe("helpers", () => {
  it("maps unknown type names to other", () => {
    expect(typeSlug("Perimeter")).toBe("perimeter");
    expect(typeSlug("toString")).toBe("other");
  });
  it("parses bed shapes", () => {
    expect(parseBedShape("0x0,220x0,220x220")).toEqual([
      [0, 0],
      [220, 0],
      [220, 220],
    ]);
    expect(parseBedShape("0x0,1x1")).toBeNull();
    expect(parseBedShape(undefined)).toBeNull();
  });
});

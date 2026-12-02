// The effective configuration of a job: preset values plus the user's overrides.
import { listItems, splitStrings } from "./values.ts";

export type Values = Readonly<Record<string, string>>;

export class Config {
  readonly preset: Values;
  readonly overrides: Values;

  constructor(preset: Values, overrides: Values = {}) {
    this.preset = preset;
    this.overrides = overrides;
  }

  has(key: string): boolean {
    return Object.hasOwn(this.preset, key);
  }

  raw(key: string): string | undefined {
    if (!this.has(key)) return undefined;
    return Object.hasOwn(this.overrides, key) ? this.overrides[key] : this.preset[key];
  }

  /** First item of a comma list (or the whole value). */
  first(key: string): string {
    return listItems(this.raw(key) ?? "")[0] ?? "";
  }

  /** The number of the first item without "%"; NaN when absent, empty or nil. */
  num(key: string): number {
    const text = this.first(key).replace(/%$/, "");
    return text === "" ? Number.NaN : Number(text);
  }

  on(key: string): boolean {
    return this.first(key) === "1";
  }

  items(key: string): string[] {
    const raw = this.raw(key);
    return raw === undefined ? [] : listItems(raw);
  }

  /** True when a `;`-separated list has no non-empty item. */
  emptyStrings(key: string): boolean {
    return splitStrings(this.raw(key) ?? "").every((s) => s === "");
  }

  with(overrides: Values): Config {
    return new Config(this.preset, overrides);
  }
}

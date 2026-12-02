// Locale-aware numbers, durations and sizes (D18). Null values give null: the UI shows its
// "not available" text.

// Decimals are always written with a dot (D50); only the words (h, min) follow the language.
function unit(lang: string, value: number, name: string, digits = 0): string {
  return new Intl.NumberFormat(digits > 0 ? "en-US" : lang, {
    useGrouping: false,
    style: "unit",
    unit: name,
    unitDisplay: "short",
    maximumFractionDigits: digits,
  }).format(value);
}

export function duration(lang: string, seconds: number | null | undefined): string | null {
  if (seconds == null) return null;
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  if (hours > 0) return `${unit(lang, hours, "hour")} ${unit(lang, minutes, "minute")}`;
  return unit(lang, Math.max(minutes, seconds > 0 ? 1 : 0), "minute");
}

export function grams(lang: string, value: number | null | undefined): string | null {
  return value == null ? null : unit(lang, value, "gram", 1);
}

export function metersFromMm(lang: string, value: number | null | undefined): string | null {
  return value == null ? null : unit(lang, value / 1000, "meter", 2);
}

export function millimetres(lang: string, value: number): string {
  return unit(lang, value, "millimeter", 2);
}

export function percent(lang: string, fraction: number): string {
  return new Intl.NumberFormat(lang, { style: "percent", maximumFractionDigits: 0 }).format(
    fraction,
  );
}

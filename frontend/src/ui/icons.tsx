// Small line icons (no emoji). Decorative: the text beside them carries the meaning.
const PATHS = {
  warning: "M12 3 2 21h20L12 3Zm0 7v5m0 3v.5",
  check: "M4 12.5 9.5 18 20 6.5",
  close: "M5 5l14 14M19 5 5 19",
  back: "M10 5 3 12l7 7M3.5 12H21",
  info: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18Zm0 8v6m0-9.5v.5",
  up: "M5 15l7-7 7 7",
  down: "M5 9l7 7 7-7",
  upload: "M12 16V4m-5 5 5-5 5 5M4 20h16",
  reset: "M4 10a8 8 0 1 1 1 7M4 4v6h6",
  clock: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18Zm0 4v5l3 2",
} as const;

export function Icon({ name }: { name: keyof typeof PATHS }) {
  return (
    <svg class="icon" viewBox="0 0 24 24" aria-hidden="true" focusable="false">
      <path d={PATHS[name]} />
    </svg>
  );
}

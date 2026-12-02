// PrusaSlicer 2.9.7 ;TYPE: names (docs/ENGINE.md §3.7) -> colour token and i18n key suffix.
export const TYPE_SLUGS: Record<string, string> = {
  "External perimeter": "external_perimeter",
  Perimeter: "perimeter",
  "Overhang perimeter": "overhang_perimeter",
  "Internal infill": "internal_infill",
  "Solid infill": "solid_infill",
  "Top solid infill": "top_solid_infill",
  "Bridge infill": "bridge_infill",
  "Gap fill": "gap_fill",
  Ironing: "ironing",
  "Skirt/Brim": "skirt_brim",
  "Support material": "support_material",
  "Support material interface": "support_material_interface",
  "Wipe tower": "wipe_tower",
  Custom: "custom",
};

export function typeSlug(name: string): string {
  return Object.hasOwn(TYPE_SLUGS, name) ? TYPE_SLUGS[name] : "other";
}

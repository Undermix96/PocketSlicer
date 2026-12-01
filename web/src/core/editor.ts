// The user's changes to the settings of the selected presets: edits, invalid entries (D47),
// confirmations (brief §3) and the automatic changes (D36). Pure: every function returns a new
// state.
import { setting } from "./catalog.ts";
import { Config, type Values } from "./config.ts";
import {
  automaticChanges,
  changedKeys,
  type Dialog,
  disabledReason,
  nextDialog,
  type Patch,
  withValue,
} from "./rules.ts";
import { checkField, toField, toIni, type ValueError } from "./values.ts";

export interface Draft {
  text: string;
  error: ValueError;
}

export interface Pending {
  dialog: Dialog;
  /** the overrides before the user's change, restored when "No" reverts it */
  before: Values;
  /** the configuration before the change: some checks ask about what changed since */
  from: Config;
  /** every key the change and its answers touched, so no check of the chain is lost */
  changed: string[];
  /** dialogs already answered for this change, so a chain always ends */
  answered: string[];
}

export interface Editor {
  preset: Values;
  overrides: Values;
  /** typed texts that are not valid values: shown as errors, never sent */
  drafts: Readonly<Record<string, Draft>>;
  /** keys the app changed on the user's behalf (D36) */
  auto: readonly string[];
  pending: Pending | null;
}

export function createEditor(preset: Values, overrides: Values = {}): Editor {
  const known = Object.fromEntries(
    Object.entries(overrides).filter(([key]) => Object.hasOwn(preset, key)),
  );
  return { preset, overrides: known, drafts: {}, auto: [], pending: null };
}

export function configOf(editor: Editor): Config {
  return new Config(editor.preset, editor.overrides);
}

/** What the field of `key` shows. */
export function fieldText(editor: Editor, key: string): string {
  const draft = editor.drafts[key];
  if (draft) return draft.text;
  const spec = setting(key);
  const raw = configOf(editor).raw(key) ?? "";
  return spec ? toField(spec, raw) : raw;
}

export function isChanged(editor: Editor, key: string): boolean {
  return Object.hasOwn(editor.overrides, key) || Object.hasOwn(editor.drafts, key);
}

export function changeCount(editor: Editor): number {
  return new Set([...Object.keys(editor.overrides), ...Object.keys(editor.drafts)]).size;
}

export function hasErrors(editor: Editor): boolean {
  return Object.keys(editor.drafts).length > 0;
}

/** False for settings the presets do not contain, or greyed out by a rule. */
export function editable(editor: Editor, key: string): boolean {
  const config = configOf(editor);
  return config.has(key) && disabledReason(key, config) === null;
}

/** The state with new overrides and, if the change calls for one, the next confirmation. */
function settle(editor: Editor, overrides: Values, chain: Omit<Pending, "dialog">): Editor {
  const config = new Config(editor.preset, overrides);
  const dialog = nextDialog(config, chain.from, chain.changed, chain.answered);
  // A field greyed out by the change cannot be corrected any more: its invalid text goes.
  const drafts = Object.fromEntries(
    Object.entries(editor.drafts).filter(([key]) => disabledReason(key, config) === null),
  );
  return { ...editor, drafts, overrides, pending: dialog ? { ...chain, dialog } : null };
}

/** Applies the automatic changes after the user's own, then looks for a confirmation. */
function apply(editor: Editor, overrides: Values, changed: string[]): Editor {
  const from = configOf(editor);
  const after = new Config(editor.preset, overrides);
  const auto = automaticChanges(after, from, new Set(editor.auto));
  const kept = editor.auto.filter((k) => Object.hasOwn(auto.overrides, k));
  const next = { ...editor, auto: [...new Set([...kept, ...auto.added])] };
  const chain = { before: editor.overrides, from, changed, answered: [] };
  return settle(next, auto.overrides, chain);
}

/** A value typed or chosen by the user for `key` (field text). */
export function edit(editor: Editor, key: string, text: string): Editor {
  const spec = setting(key);
  if (!spec || !Object.hasOwn(editor.preset, key) || editor.pending) return editor;
  const drafts = { ...editor.drafts };
  const error = checkField(key, spec, text, editor.preset[key]);
  if (error) {
    drafts[key] = { text, error };
    return { ...editor, drafts };
  }
  delete drafts[key];
  const config = configOf(editor);
  // The other list items come from the preset.
  const raw = toIni(spec, text, editor.preset[key]);
  const overrides = withValue(config, editor.overrides, key, raw);
  // A key the user sets is no longer "changed by the app".
  const auto = editor.auto.filter((k) => k !== key);
  return apply({ ...editor, drafts, auto }, overrides, [key]);
}

function applyPatches(editor: Editor, overrides: Values, list: Patch[]): Values {
  let next = overrides;
  for (const { key, value } of list) next = withValue(configOf(editor), next, key, value);
  return next;
}

/** Answers the open confirmation. For an OK-only dialog pass true. */
export function answer(editor: Editor, yes: boolean): Editor {
  const pending = editor.pending;
  if (!pending) return editor;
  const { dialog } = pending;
  const previous = configOf(editor);
  const list = yes || dialog.no === null ? dialog.yes : dialog.no;
  // With nothing of the user's to undo (a preset load), the other questions still follow.
  const nothing = JSON.stringify(pending.before) === JSON.stringify(editor.overrides);
  if (list === "revert" && nothing) {
    return settle({ ...editor, pending: null }, editor.overrides, {
      before: pending.before,
      from: pending.from,
      changed: pending.changed,
      answered: [...pending.answered, dialog.id],
    });
  }
  if (list === "revert") {
    const auto = editor.auto.filter((k) => Object.hasOwn(pending.before, k));
    return { ...editor, overrides: pending.before, auto, pending: null };
  }
  const patched = applyPatches(editor, editor.overrides, list);
  // The answer can turn supports off again: what was added for them goes too.
  const after = new Config(editor.preset, patched);
  const { overrides } = automaticChanges(after, previous, new Set(editor.auto));
  // Values forced by the answer replace whatever was typed.
  const drafts = { ...editor.drafts };
  for (const { key } of list) delete drafts[key];
  const auto = editor.auto.filter((k) => Object.hasOwn(overrides, k));
  const touched = changedKeys(previous, new Config(editor.preset, overrides));
  return settle({ ...editor, drafts, auto, pending: null }, overrides, {
    before: pending.before,
    from: pending.from,
    changed: [...new Set([...pending.changed, ...touched])],
    answered: [...pending.answered, dialog.id],
  });
}

/** Back to the preset values ("Reset to presets"), for one key or all of them. */
export function reset(editor: Editor, key?: string): Editor {
  if (key === undefined) {
    return { ...editor, overrides: {}, drafts: {}, auto: [], pending: null };
  }
  const drafts = { ...editor.drafts };
  delete drafts[key];
  const overrides = { ...editor.overrides };
  delete overrides[key];
  const auto = editor.auto.filter((k) => k !== key);
  return apply({ ...editor, drafts, auto }, overrides, [key]);
}

/**
 * Other presets were chosen: the changes are dropped (they belonged to the previous presets) and
 * the checks the desktop program runs when loading a preset ask their questions.
 */
export function changePresets(editor: Editor, preset: Values): Editor {
  const from = configOf(editor);
  const next = createEditor(preset);
  const changed = changedKeys(from, configOf(next));
  return settle(next, {}, { before: {}, from, changed, answered: [] });
}

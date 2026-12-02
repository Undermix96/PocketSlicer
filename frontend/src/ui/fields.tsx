// One setting: name, state (changed, greyed out and why, invalid) and its control.
import { useEffect, useRef, useState } from "preact/hooks";
import { setting } from "../core/catalog.ts";
import { configOf, fieldText, isChanged } from "../core/editor.ts";
import { disabledReason } from "../core/rules.ts";
import { toField, type ValueError } from "../core/values.ts";
import { code, settingName, t } from "../i18n/index.ts";
import { useStore } from "./context.ts";
import { Icon } from "./icons.tsx";
import { choiceText, readable, unitText } from "./readable.ts";

export function errorText(error: ValueError): string {
  if (error.code === "out_of_range") {
    const { min, max } = error;
    const range =
      min !== undefined && max !== undefined
        ? t("range_both", { min, max })
        : min !== undefined
          ? t("range_min", { min })
          : max !== undefined
            ? t("range_max", { max })
            : t("range_any");
    return t("invalid_out_of_range", { range });
  }
  return t(`invalid_${error.code}`);
}

interface TextProps {
  id: string;
  value: string;
  disabled: boolean;
  invalid: boolean;
  describedBy: string;
  multiline?: boolean;
  numeric?: boolean;
  plainKeyboard?: boolean;
  onCommit: (text: string) => void;
}

/** A text field that reports its value when the user leaves it or presses Enter, so a dialog
 * never opens halfway through typing "100". */
function TextControl(props: TextProps) {
  const { value, multiline, numeric, onCommit } = props;
  const [text, setText] = useState(value);
  // Follows the value when it changes from outside (a confirmation, a reset), never on mount:
  // an effect that runs late must not put the old value back over what was just typed.
  const seen = useRef(value);
  useEffect(() => {
    if (seen.current !== value) {
      seen.current = value;
      setText(value);
    }
  }, [value]);
  // A field that disappears while it has typed text (the browser's or Android's back button) has
  // had no "change" event: the text is reported then, so it is not lost.
  const latest = useRef({ text, value, onCommit, committed: value });
  latest.current = { text, value, onCommit, committed: latest.current.committed };
  useEffect(
    () => () => {
      const { text: typed, value: shown, onCommit: report, committed } = latest.current;
      if (typed !== shown && typed !== committed) report(typed);
    },
    [],
  );
  const common = {
    id: props.id,
    value: text,
    disabled: props.disabled,
    "aria-invalid": props.invalid,
    "aria-describedby": props.describedBy,
    autocomplete: "off",
    spellcheck: false,
    onInput: (e: Event) => setText((e.target as HTMLInputElement).value),
    onChange: (e: Event) => {
      const typed = (e.target as HTMLInputElement).value;
      latest.current.committed = typed;
      onCommit(typed);
    },
  };
  return multiline ? (
    <textarea class="control code" rows={6} {...common} />
  ) : (
    <input
      class={numeric ? "control number" : "control code"}
      type="text"
      inputMode={numeric && !props.plainKeyboard ? "decimal" : "text"}
      enterkeyhint="done"
      {...common}
    />
  );
}

export function SettingRow({ name, compact = false }: { name: string; compact?: boolean }) {
  const store = useStore();
  const spec = setting(name);
  if (!spec) return null;
  const editor = store.editor.value;
  const config = configOf(editor);
  const present = config.has(name);
  const reason = present ? disabledReason(name, config) : null;
  const disabled = !present || reason !== null || store.loading.value !== "ready";
  const changed = isChanged(editor, name);
  const draft = editor.drafts[name];
  const refused = store.requestError.value;
  const serverError = refused?.parameter === name ? refused : null;
  const invalid = Boolean(draft || serverError);
  const value = present ? fieldText(editor, name) : "";
  const id = `field-${name}${compact ? "-quick" : ""}`;
  const noteId = `${id}-note`;
  const unit = unitText(name);
  const commit = (text: string) => store.change(name, text);

  const isBool = spec.type === "bool" || spec.type === "bools";
  const isEnum = spec.type === "enum" || spec.type === "enums";
  const notSet = spec.nullable && value === "nil";
  const isNumeric = /^(int|float|percent)/.test(spec.type);
  // The number pad has no "%" or "-".
  const plainKeyboard = /or_percent/.test(spec.type) || (spec.min !== undefined && spec.min < 0);

  // What "Set" starts from: the printer's value for a filament override, as the desktop shows.
  const startValue = () => {
    const base = name.replace(/^filament_/, "");
    const baseSpec = setting(base);
    const raw = config.raw(base);
    if (baseSpec && raw !== undefined && base !== name && raw !== "nil") {
      return toField(baseSpec, raw);
    }
    if (isBool) return "0";
    return spec.enum?.[0] ?? String(spec.min ?? 0);
  };

  let control = null;
  if (!present) {
    // The note says it ("not in the presets"): an empty box beside it would only look broken.
    control = null;
  } else if (notSet) {
    control = null;
  } else if (isBool) {
    const on = value === "1";
    control = (
      <button
        id={id}
        type="button"
        class="toggle"
        aria-pressed={on}
        aria-describedby={noteId}
        disabled={disabled}
        onClick={() => commit(on ? "0" : "1")}
      >
        {t(on ? "on" : "off")}
      </button>
    );
  } else if (isEnum) {
    const options = spec.enum ?? [];
    control = (
      <select
        id={id}
        class="control"
        value={value}
        disabled={disabled}
        aria-invalid={invalid}
        aria-describedby={noteId}
        onChange={(e) => commit((e.target as HTMLSelectElement).value)}
      >
        {!options.includes(value) && <option value={value}>{value}</option>}
        {options.map((o) => (
          <option key={o} value={o}>
            {choiceText(name, o)}
          </option>
        ))}
      </select>
    );
  } else {
    control = (
      <TextControl
        id={id}
        value={value}
        disabled={disabled}
        invalid={invalid}
        describedBy={noteId}
        multiline={spec.multiline !== undefined}
        numeric={isNumeric}
        plainKeyboard={plainKeyboard}
        onCommit={commit}
      />
    );
  }

  const classes = [
    "row",
    changed && "changed",
    disabled && "disabled",
    invalid && "invalid",
    spec.multiline && "wide",
    compact && "compact",
  ]
    .filter(Boolean)
    .join(" ");

  return (
    <div class={classes} data-setting={name}>
      <div class="row-name">
        <label for={present && !notSet ? id : undefined}>{settingName(name)}</label>
        <div id={noteId} class="row-notes">
          {changed && <span class="mark">{t("changed")}</span>}
          {!present && <span>{t("not_in_presets")}</span>}
          {reason && <span>{t(`reason.${reason}`)}</span>}
          {draft && (
            <span class="error-text" role="alert">
              <Icon name="warning" />
              {errorText(draft.error)}
            </span>
          )}
          {serverError && (
            <span class="error-text" role="alert">
              <Icon name="warning" />
              {code("error", serverError.code, name)}
            </span>
          )}
          {changed && present && (
            <span class="preset-inline">
              {t("preset_value", { value: readable(name, editor.preset[name]) })}
            </span>
          )}
        </div>
      </div>
      {!compact && <code class="row-key">{name}</code>}
      <div class="row-control">
        {spec.nullable && present && (
          <button
            type="button"
            class="toggle set"
            aria-pressed={!notSet}
            aria-label={`${settingName(name)}: ${t(notSet ? "not_set" : "set")}`}
            disabled={disabled}
            onClick={() => commit(notSet ? startValue() : "nil")}
          >
            {t(notSet ? "not_set" : "set")}
          </button>
        )}
        {control}
        {unit && !isBool && !isEnum && !notSet && <span class="unit">{unit}</span>}
      </div>
      {!compact && (
        <span class="row-preset">
          {changed && present
            ? t("preset_value", { value: readable(name, editor.preset[name]) })
            : ""}
        </span>
      )}
    </div>
  );
}

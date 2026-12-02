// The full settings page (D39): Print / Filament / Printer, Simple / Advanced, pages and groups,
// search, "Only changed", and the changes of this slice.
import { SETTINGS, TABS, type Tab, type TabId } from "../core/catalog.ts";
import { changeCount, configOf, hasErrors, isChanged } from "../core/editor.ts";
import { pageVisible } from "../core/rules.ts";
import { englishName, settingName, t } from "../i18n/index.ts";
import { changedLabel, JobProblem, LoadState } from "./common.tsx";
import { desktop, useStore } from "./context.ts";
import { SettingRow } from "./fields.tsx";
import { Icon } from "./icons.tsx";
import { readable } from "./readable.ts";
import type { SettingsView } from "./store.ts";

export interface Section {
  id: string;
  title: string;
  keys: string[];
}

interface Filter {
  view: SettingsView;
  changed: (key: string) => boolean;
  visible: (tab: string, page: string) => boolean;
  matches: (key: string, query: string) => boolean;
}

/** The groups shown for a view, in catalogue order. */
export function sections({ view, changed, visible, matches }: Filter): Section[] {
  const query = view.search.trim().toLowerCase();
  const everywhere = query !== "" || view.onlyChanged;
  const out: Section[] = [];
  const seen = new Set<string>();
  for (const tab of everywhere ? TABS : TABS.filter((x) => x.id === view.tab)) {
    for (const page of tab.pages) {
      if (!visible(tab.id, page.id)) continue;
      if (!everywhere && view.mode === "advanced" && page.id !== view.page) continue;
      for (const group of page.groups) {
        const keys = group.keys.filter((key) => {
          if (view.onlyChanged) {
            if (!changed(key)) return false;
          } else if (view.mode === "simple" && SETTINGS[key].mode !== "simple") return false;
          if (query && !matches(key, query)) return false;
          // A setting listed in two tabs appears once in a search.
          return !(everywhere && seen.has(key));
        });
        if (keys.length === 0) continue;
        for (const key of keys) seen.add(key);
        const name = t(`group.${tab.id}.${page.id}.${group.id}`);
        const pageName = t(`page.${tab.id}.${page.id}`);
        const long = everywhere || view.mode === "advanced" || tab.id === "printer";
        const title = everywhere
          ? `${t(`tab_${tab.id}`)} · ${pageName} · ${name}`
          : long && view.mode === "simple"
            ? `${pageName} · ${name}`
            : name;
        out.push({ id: `${tab.id}-${page.id}-${group.id}`, title, keys });
      }
    }
  }
  return out;
}

function pagesOf(tab: Tab, visible: Filter["visible"]) {
  return tab.pages.filter((page) => visible(tab.id, page.id));
}

function useView() {
  const store = useStore();
  const view = store.settingsView.value;
  const set = (change: Partial<SettingsView>) => {
    store.settingsView.value = { ...store.settingsView.value, ...change };
    document.querySelector(".settings-list")?.scrollTo(0, 0);
  };
  const config = configOf(store.editor.value);
  const visible = (tab: string, page: string) => pageVisible(tab, page, config);
  const tab = TABS.find((x) => x.id === view.tab)!;
  const pages = pagesOf(tab, visible);
  const page = pages.find((p) => p.id === view.page) ?? pages[0];
  const effective = { ...view, page: page?.id ?? "" };
  return { store, view: effective, set, tab, pages, visible };
}

function ModeToggle() {
  const { view, set } = useView();
  return (
    // biome-ignore lint/a11y/useSemanticElements: a fieldset cannot be styled as a segmented control
    <div class="segmented accent-segment" role="group" aria-label={t("mode_label")}>
      {(["simple", "advanced"] as const).map((mode) => (
        <button
          key={mode}
          type="button"
          aria-pressed={view.mode === mode}
          onClick={() => set({ mode })}
        >
          {t(`mode_${mode}`)}
        </button>
      ))}
    </div>
  );
}

function TabButtons() {
  const { view, set } = useView();
  return (
    // biome-ignore lint/a11y/useSemanticElements: a group of toggle buttons, not form fields
    <div class="tab-buttons" role="group" aria-label={t("tabs_label")}>
      {TABS.map((tab) => (
        <button
          key={tab.id}
          type="button"
          class={tab.id === "printer" ? "tab printer" : "tab"}
          aria-pressed={view.tab === tab.id}
          onClick={() => set({ tab: tab.id as TabId, page: "", search: "", onlyChanged: false })}
        >
          {t(`tab_${tab.id}`)}
          {tab.id === "printer" && <Icon name="warning" />}
        </button>
      ))}
    </div>
  );
}

/** Advanced: the pages of the tab. Simple: jumps to the groups of the one page. */
function PageNav({ list }: { list: Section[] }) {
  const { store, view, set, pages, tab } = useView();
  if (view.search || view.onlyChanged) return null;
  const editor = store.editor.value;
  const jump = (id: string) => document.getElementById(`group-${id}`)?.scrollIntoView();
  return (
    <nav class="page-nav" aria-label={t("pages_label")}>
      {view.mode === "advanced"
        ? pages.map((page) => {
            const count = page.groups
              .flatMap((g) => g.keys)
              .filter((k) => isChanged(editor, k)).length;
            return (
              <button
                key={page.id}
                type="button"
                aria-current={page.id === view.page ? "page" : undefined}
                onClick={() => set({ page: page.id })}
              >
                <span>{t(`page.${tab.id}.${page.id}`)}</span>
                {count > 0 && <span class="accent">{changedLabel(count)}</span>}
              </button>
            );
          })
        : list.map((section) => (
            <button key={section.id} type="button" onClick={() => jump(section.id)}>
              {section.title}
            </button>
          ))}
    </nav>
  );
}

function SearchBox() {
  const { view, set } = useView();
  return (
    <input
      type="search"
      class="control search"
      value={view.search}
      placeholder={t("search_label")}
      aria-label={t("search_label")}
      onInput={(e) => set({ search: (e.target as HTMLInputElement).value })}
    />
  );
}

function List({ list }: { list: Section[] }) {
  const { store, view } = useView();
  const note = store.editor.value.auto.includes("support_material_auto");
  return (
    <div class="settings-list">
      <LoadState />
      {((view.tab === "printer" && !view.search && !view.onlyChanged) ||
        list.some((s) => s.id.startsWith("printer-"))) && (
        <p class="card warn" data-testid="printer-warning">
          <Icon name="warning" />
          <span>
            <strong>{t("printer_warning_title")}</strong> {t("printer_warning")}
          </span>
        </p>
      )}
      {list.map((section) => (
        <section key={section.id} id={`group-${section.id}`} class="group">
          <h2>{section.title}</h2>
          {section.keys.map((key) => (
            <div key={key}>
              <SettingRow name={key} />
              {note && key === "support_material_auto" && (
                <p class="note" role="status">
                  <Icon name="info" />
                  {t("auto_support_note")}
                </p>
              )}
            </div>
          ))}
        </section>
      ))}
      {list.length === 0 && (
        <p class="muted" role="status">
          {t(view.onlyChanged && !view.search ? "changed_none" : "search_none")}
        </p>
      )}
    </div>
  );
}

function Changes() {
  const store = useStore();
  const editor = store.editor.value;
  const keys = [...new Set([...Object.keys(editor.overrides), ...Object.keys(editor.drafts)])];
  const config = configOf(editor);
  return (
    <section class="panel changes" aria-labelledby="changes-title">
      <h2 id="changes-title">{changedLabel(keys.length)}</h2>
      <ul>
        {keys.map((key) => (
          <li key={key}>
            <span>{settingName(key)}</span>
            <span class="accent">
              {readable(key, editor.preset[key])} →{" "}
              {editor.drafts[key]?.text ?? readable(key, config.raw(key))}
            </span>
          </li>
        ))}
      </ul>
      {keys.length > 0 && (
        <button type="button" class="link" onClick={() => store.reset()}>
          {t("reset_presets")}
        </button>
      )}
    </section>
  );
}

/** Why Slice is blocked, on its own line. Each invalid row announces itself, so this is not an
 * alert: a screen reader would read the same error twice. */
function FixErrors() {
  const editor = useStore().editor.value;
  if (!hasErrors(editor)) return null;
  const count = Object.keys(editor.drafts).length;
  return (
    <p class="error-text fix-errors" data-testid="fix-errors">
      <Icon name="warning" />
      {t(count === 1 ? "fix_errors_one" : "fix_errors", { count })}
    </p>
  );
}

function SliceButton() {
  const store = useStore();
  return (
    <button
      type="button"
      class="button primary"
      data-testid="slice"
      disabled={!store.canSlice()}
      onClick={() => void store.slice()}
    >
      {t("slice")}
    </button>
  );
}

export function Settings() {
  const { store, view, set, visible } = useView();
  const editor = store.editor.value;
  const list = sections({
    view,
    visible,
    changed: (key) => isChanged(editor, key),
    matches: (key, query) =>
      [settingName(key), englishName(key), key].some((s) => s.toLowerCase().includes(query)),
  });
  const count = changeCount(editor);
  const onlyChanged = (
    <button
      type="button"
      class="button"
      data-testid="only-changed"
      aria-pressed={view.onlyChanged}
      onClick={() => set({ onlyChanged: !view.onlyChanged })}
    >
      {desktop.value ? t("only_changed") : changedLabel(count)}
    </button>
  );
  const heading = view.search
    ? t("search_results")
    : view.onlyChanged
      ? t("only_changed")
      : // The tab is already highlighted at the side: the title is only where the user is.
        view.mode === "simple"
        ? t("simple_settings")
        : t(`page.${view.tab}.${view.page}`);

  const header = (
    <header class="top">
      <button type="button" class="button" onClick={() => store.go("prepare")}>
        <Icon name="back" />
        <span class={desktop.value ? "" : "visually-hidden"}>{t("back_to_plate")}</span>
      </button>
      <h1>{t("settings_title")}</h1>
      <ModeToggle />
    </header>
  );

  if (!desktop.value) {
    return (
      <div class="settings mobile">
        {header}
        <div class="settings-tools">
          <TabButtons />
          <SearchBox />
          <PageNav list={list} />
        </div>
        <List list={list} />
        <div class="bottom-bar">
          <JobProblem />
          {view.onlyChanged && count > 0 && (
            <button type="button" class="link" onClick={() => store.reset()}>
              {t("reset_presets")}
            </button>
          )}
          <FixErrors />
          <div class="bottom-buttons">
            {onlyChanged}
            <SliceButton />
          </div>
        </div>
      </div>
    );
  }
  return (
    <div class="settings">
      {header}
      <div class="settings-columns">
        <aside class="panel side">
          <TabButtons />
          <PageNav list={list} />
        </aside>
        <main class="settings-main">
          <div class="settings-head">
            <h1>{heading}</h1>
            <SearchBox />
            {onlyChanged}
          </div>
          <List list={list} />
        </main>
        <aside class="side-right">
          <Changes />
          <div class="panel actions">
            <p class="muted small">{t("changes_this_slice")}</p>
            <JobProblem />
            <FixErrors />
            <SliceButton />
          </div>
        </aside>
      </div>
    </div>
  );
}

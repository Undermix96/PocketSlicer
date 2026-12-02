import { useEffect } from "preact/hooks";
import { t } from "../i18n/index.ts";
import { desktop, StoreContext, useStore } from "./context.ts";
import { ConfirmChange, ConfirmPrint } from "./dialogs.tsx";
import { Icon } from "./icons.tsx";
import { Prepare } from "./prepare.tsx";
import { Preview } from "./preview.tsx";
import { Settings } from "./settings.tsx";
import { type Store, screenFromHash } from "./store.ts";

function Header() {
  const store = useStore();
  const screen = store.screen.value;
  const done = store.job.status.value.job?.state === "done";
  const preview = screen === "preview";
  return (
    <header class="top">
      {!desktop.value && preview ? (
        <button type="button" class="button" onClick={() => store.go("prepare")}>
          <Icon name="back" />
          {t("nav_prepare")}
        </button>
      ) : (
        <span class="brand">{t("app_name")}</span>
      )}
      {desktop.value && (
        <nav class="segmented" aria-label={t("nav_label")}>
          <button
            type="button"
            aria-current={!preview ? "page" : undefined}
            onClick={() => store.go("prepare")}
          >
            {t("nav_prepare")}
          </button>
          <button
            type="button"
            data-testid="nav-preview"
            disabled={!done || store.outdated()}
            aria-current={preview ? "page" : undefined}
            onClick={() => store.go("preview")}
          >
            {t("nav_preview")}
          </button>
        </nav>
      )}
      <span class="spacer" />
      <button
        type="button"
        class="button"
        data-testid="all-settings"
        onClick={() => store.go("settings")}
      >
        {t("all_settings")}
      </button>
    </header>
  );
}

function Screens() {
  const store = useStore();
  const screen = store.screen.value;
  if (screen === "settings") return <Settings />;
  return (
    <>
      <Header />
      {screen === "preview" ? <Preview /> : <Prepare />}
    </>
  );
}

export function App({ store }: { store: Store }) {
  useEffect(() => {
    const sync = () => {
      const screen = screenFromHash(location.hash);
      if (screen !== store.screen.value) {
        store.openTile.value = null;
        store.screen.value = screen;
      }
    };
    sync();
    const over = (e: DragEvent) => {
      if (e.dataTransfer?.types.includes("Files")) e.preventDefault();
    };
    const drop = (e: DragEvent) => {
      if (!e.dataTransfer?.types.includes("Files")) return;
      e.preventDefault();
      if (store.screen.value === "prepare") void store.upload([...e.dataTransfer.files]);
    };
    window.addEventListener("dragover", over);
    window.addEventListener("drop", drop);
    window.addEventListener("popstate", sync);
    window.addEventListener("hashchange", sync);
    return () => {
      window.removeEventListener("dragover", over);
      window.removeEventListener("drop", drop);
      window.removeEventListener("popstate", sync);
      window.removeEventListener("hashchange", sync);
    };
  }, [store]);
  return (
    <StoreContext.Provider value={store}>
      <Screens />
      <ConfirmChange />
      <ConfirmPrint />
    </StoreContext.Provider>
  );
}

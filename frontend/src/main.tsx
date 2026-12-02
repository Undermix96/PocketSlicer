// Entry point: language, layout, store, and the app.
import { effect } from "@preact/signals";
import { render } from "preact";
import "@fontsource/inter/latin-400.css";
import "@fontsource/inter/latin-500.css";
import "@fontsource/inter/latin-600.css";
import "@fontsource/inter/latin-700.css";
import "@fontsource/inter/latin-800.css";
import "@fontsource/jetbrains-mono/latin-500.css";
import "./ui/tokens.css";
import "./ui/base.css";
import "./ui/app.css";
import { createApi } from "./core/api.ts";
import { JobController } from "./core/job.ts";
import { SessionController } from "./core/session.ts";
import { lang, pickLanguage, setLanguage } from "./i18n/index.ts";
import { Root } from "./ui/app.tsx";
import { watchLayout } from "./ui/context.ts";
import { Store, screenFromHash } from "./ui/store.ts";

async function start(): Promise<void> {
  await setLanguage(pickLanguage(navigator.languages ?? [navigator.language]));
  document.documentElement.lang = lang.value;
  watchLayout();

  let storage: Storage | null = null;
  try {
    storage = window.localStorage;
  } catch {
    // Storage blocked by the browser: no resume after a reload (D48).
  }
  // Every call that finds the session ended waits for the login, then is sent again (D52).
  const session = new SessionController();
  const api = createApi(undefined, session);
  session.attach(api);
  const store = new Store(api, new JobController(api, storage), session);
  store.screen.value = screenFromHash(location.hash);
  store.watch();
  render(<Root store={store} session={session} />, document.getElementById("app")!);
  // The app loads its data once, after the first login (or at once with a session).
  const stop = effect(() => {
    if (!session.started.value) return;
    queueMicrotask(() => stop());
    void store.init();
  });
  void session.check();
}

void start();

// The installable app needs a secure context (HTTPS); over plain HTTP on the LAN this is a
// normal web page (D45).
if (import.meta.env.PROD && window.isSecureContext && "serviceWorker" in navigator) {
  navigator.serviceWorker.register("./sw.js").catch(() => {
    // Without it the app works the same, only not offline-startable.
  });
}

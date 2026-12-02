// Entry point: language, layout, store, and the app.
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
import { lang, pickLanguage, setLanguage } from "./i18n/index.ts";
import { App } from "./ui/app.tsx";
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
  const api = createApi();
  const store = new Store(api, new JobController(api, storage));
  store.screen.value = screenFromHash(location.hash);
  store.watch();
  render(<App store={store} />, document.getElementById("app")!);
  void store.init();
}

void start();

// The installable app needs a secure context (HTTPS); over plain HTTP on the LAN this is a
// normal web page (D45).
if (import.meta.env.PROD && window.isSecureContext && "serviceWorker" in navigator) {
  navigator.serviceWorker.register("./sw.js").catch(() => {
    // Without it the app works the same, only not offline-startable.
  });
}

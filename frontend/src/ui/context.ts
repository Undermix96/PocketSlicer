import { signal } from "@preact/signals";
import { createContext } from "preact";
import { useContext } from "preact/hooks";
import type { Store } from "./store.ts";

export const StoreContext = createContext<Store | null>(null);

export function useStore(): Store {
  const store = useContext(StoreContext);
  if (!store) throw new Error("no store");
  return store;
}

/** Desktop layout from 1024 px (ui-guidelines §7). */
export const desktop = signal(false);

export function watchLayout(): void {
  const query = window.matchMedia("(min-width: 1024px)");
  desktop.value = query.matches;
  query.addEventListener("change", (event) => {
    desktop.value = event.matches;
  });
}

// "Back to the plate" leaves every entry the app pushed, wherever Settings was opened from.
import { afterEach, beforeEach, describe, expect, test } from "vitest";
import type { Api } from "../core/api.ts";
import { JobController } from "../core/job.ts";
import { Store } from "./store.ts";

/** The part of the browser history the store uses. */
function fakeBrowser() {
  const entries: { state: unknown; hash: string }[] = [{ state: null, hash: "" }];
  let index = 0;
  const location = {
    pathname: "/",
    search: "",
    get hash() {
      return entries[index].hash;
    },
  };
  const history = {
    get state() {
      return entries[index].state;
    },
    pushState(state: unknown, _title: string, url: string) {
      entries.splice(index + 1);
      entries.push({ state, hash: url });
      index += 1;
    },
    replaceState(state: unknown, _title: string, url: string) {
      entries[index] = { state, hash: url.includes("#") ? url.slice(url.indexOf("#")) : "" };
    },
    go(delta: number) {
      index = Math.max(0, Math.min(entries.length - 1, index + delta));
    },
  };
  return { location, history, at: () => entries[index].hash };
}

describe("navigation history", () => {
  let browser: ReturnType<typeof fakeBrowser>;
  let store: Store;
  beforeEach(() => {
    browser = fakeBrowser();
    Object.assign(globalThis, { location: browser.location, history: browser.history });
    const api = {} as Api;
    store = new Store(api, new JobController(api));
  });
  afterEach(() => {
    store.dispose();
    Reflect.deleteProperty(globalThis, "location");
    Reflect.deleteProperty(globalThis, "history");
  });

  test("settings opened from the plate: back returns to the plate", () => {
    store.go("settings");
    expect(browser.at()).toBe("#settings");
    store.go("prepare");
    expect(browser.at()).toBe("");
  });

  test("settings opened from the preview: back returns to the plate, not the preview", () => {
    store.go("preview");
    store.go("settings");
    expect(browser.at()).toBe("#settings");
    store.go("prepare");
    expect(browser.at()).toBe("");
    expect(store.screen.value).toBe("prepare");
  });

  test("page opened on a #preview link: settings, then back to the plate lands on the plate", () => {
    browser.history.replaceState(null, "", "#preview");
    store.go("settings");
    expect(browser.at()).toBe("#settings");
    store.go("prepare");
    expect(browser.at()).toBe("");
  });

  test("settings opened directly from a link: no entry to go back to", () => {
    browser.history.replaceState(null, "", "#settings");
    store.go("prepare");
    expect(browser.at()).toBe("");
  });
});

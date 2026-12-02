// Verification 15 (P7 frontend): edge cases and invariants of the login flow, the service
// worker pinning and the texts. Written by an independent verifier.
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import vm from "node:vm";
import { describe, expect, it } from "vitest";
import { pinServiceWorker } from "../tooling/pin-sw.ts";
import en from "../i18n/en.json" with { type: "json" };
import it_ from "../i18n/it.json" with { type: "json" };
import { createApi } from "./api.ts";
import { SessionController } from "./session.ts";

const flush = () => new Promise<void>((resolve) => setTimeout(resolve, 0));
type Handler = (init?: RequestInit) => Response | Promise<Response>;

function rig(handlers: Record<string, Handler>) {
  const calls: string[] = [];
  const fetcher = (async (input: RequestInfo | URL, init?: RequestInit) => {
    const key = `${init?.method ?? "GET"} ${String(input).split("?")[0]}`;
    calls.push(key);
    const h = handlers[key];
    if (!h) return new Response(JSON.stringify({ error: "not_found" }), { status: 404 });
    return h(init);
  }) as typeof fetch;
  const session = new SessionController();
  const api = createApi(fetcher, session);
  session.attach(api);
  return { session, api, calls };
}
const reply = (status: number, body: unknown, headers?: Record<string, string>) =>
  new Response(JSON.stringify(body), { status, headers });
const unauth = () => reply(401, { error: "auth_required" });
const localPath = (u: URL) => u.pathname.replace(/^\/([A-Za-z]:)/, "$1");

describe("verify15: session edge cases", () => {
  it("a stale 401 (call sent before the login) does not reopen the login screen", async () => {
    let release: () => void = () => {};
    const gate = new Promise<void>((r) => {
      release = r;
    });
    let ok = false;
    const { session, api } = rig({
      "GET api/session": () => reply(200, { state: "ok" }),
      "POST api/session": () => {
        ok = true;
        return reply(200, { state: "ok" });
      },
      // slow call issued with the old cookie, answered 401 after the new login
      "GET api/profiles": async () => {
        await gate;
        return ok && slowCalls++ > 0
          ? reply(200, { printer: [], filament: [], print: [] })
          : unauth();
      },
      "GET api/config": () => (ok ? reply(200, { version: "x" }) : unauth()),
    });
    let slowCalls = 0;
    await session.check();
    const slow = api.profiles();
    const first = api.config(); // opens the login
    await flush();
    expect(session.view.value).toBe("login");
    await session.login("u", "p");
    await first;
    release();
    await flush();
    // No second login screen: the user has just logged in.
    expect(session.view.value).toBe("ok");
    void slow;
  });

  it("login while several calls are in flight resolves all of them", async () => {
    let ok = false;
    const { session, api, calls } = rig({
      "GET api/session": () => reply(200, { state: "ok" }),
      "POST api/session": () => {
        ok = true;
        return reply(200, { state: "ok" });
      },
      "GET api/config": () => (ok ? reply(200, { version: "x" }) : unauth()),
      "GET api/profiles": () => (ok ? reply(200, { printer: [] }) : unauth()),
      "GET api/jobs/j1": () => (ok ? reply(200, { id: "j1" }) : unauth()),
    });
    await session.check();
    const all = Promise.all([api.config(), api.profiles(), api.job("j1"), api.job("j1")]);
    await flush();
    expect(calls.filter((c) => c === "POST api/session")).toHaveLength(0);
    await session.login("u", "p");
    const results = await all;
    expect(results.every((r) => r.ok)).toBe(true);
  });

  it("calls issued while the login is open wait too, and go on after it", async () => {
    let ok = false;
    const { session, api } = rig({
      "GET api/session": () => reply(200, { state: "ok" }),
      "POST api/session": () => {
        ok = true;
        return reply(200, { state: "ok" });
      },
      "GET api/config": () => (ok ? reply(200, { version: "x" }) : unauth()),
    });
    await session.check();
    const a = api.config();
    await flush();
    const b = api.config();
    await flush();
    expect(session.view.value).toBe("login");
    await session.login("u", "p");
    expect((await a).ok && (await b).ok).toBe(true);
  });

  it("a logout while a call waits keeps it waiting until the next login", async () => {
    let ok = false;
    const { session, api } = rig({
      "GET api/session": () => reply(200, { state: "ok" }),
      "DELETE api/session": () => reply(200, { state: "login" }),
      "POST api/session": () => {
        ok = true;
        return reply(200, { state: "ok" });
      },
      "GET api/config": () => (ok ? reply(200, { version: "x" }) : unauth()),
    });
    await session.check();
    let done = false;
    const p = api.config().then(() => {
      done = true;
    });
    await flush();
    await session.logout();
    await flush();
    expect(done).toBe(false);
    expect(session.view.value).toBe("login");
    await session.login("u", "p");
    await p;
    expect(done).toBe(true);
  });

  it("logout shows the login screen even when the server cannot be reached", async () => {
    const session = new SessionController();
    const down = (async () => {
      throw new TypeError("offline");
    }) as typeof fetch;
    session.attach(createApi(down, session));
    await session.logout();
    expect(session.view.value).toBe("login");
  });

  it("parses Retry-After: seconds are kept, junk is dropped", async () => {
    const cases: [string, number | undefined][] = [
      ["30", 30],
      ["1", 1],
      ["0", undefined],
      ["-5", undefined],
      ["abc", undefined],
      ["Wed, 21 Oct 2026 07:28:00 GMT", undefined],
      ["", undefined],
    ];
    for (const [header, expected] of cases) {
      const { session } = rig({
        "GET api/session": () => reply(200, { state: "login" }),
        "POST api/session": () => reply(429, { error: "login_locked" }, { "retry-after": header }),
      });
      await session.check();
      await session.login("u", "p");
      expect(session.error.value?.error).toBe("login_locked");
      expect(session.error.value?.seconds, `header ${JSON.stringify(header)}`).toBe(expected);
    }
  });

  it("blocked page after a login that finds the app unconfigured, and back after a fix", async () => {
    let configured = false;
    const { session } = rig({
      "GET api/session": () =>
        configured
          ? reply(200, { state: "login" })
          : reply(200, { state: "blocked", problems: ["auth_not_configured"] }),
      "POST api/session": () => reply(503, { error: "auth_not_configured" }),
    });
    await session.check();
    expect(session.view.value).toBe("blocked");
    expect(session.problems.value).toEqual(["auth_not_configured"]);
    configured = true;
    await session.check();
    expect(session.view.value).toBe("login");
    expect(session.problems.value).toEqual([]);
  });

  it("the server turning blocked mid-session ends on the blocked page", async () => {
    let state = "ok";
    const { session, api } = rig({
      "GET api/session": () =>
        state === "ok"
          ? reply(200, { state: "ok" })
          : reply(200, { state: "blocked", problems: ["auth_password_invalid"] }),
      "GET api/config": () => unauth(),
      "POST api/session": () => reply(503, { error: "auth_not_configured" }),
    });
    await session.check();
    void api.config();
    await flush();
    expect(session.view.value).toBe("login");
    state = "blocked";
    await session.login("u", "p");
    expect(session.view.value).toBe("blocked");
    expect(session.problems.value).toEqual(["auth_password_invalid"]);
  });

  it("a double submit sends one login", async () => {
    let posts = 0;
    const { session } = rig({
      "GET api/session": () => reply(200, { state: "login" }),
      "POST api/session": async () => {
        posts++;
        await flush();
        return reply(200, { state: "ok" });
      },
    });
    await session.check();
    await Promise.all([session.login("u", "p"), session.login("u", "p")]);
    expect(posts).toBe(1);
  });

  it("an unreachable server at start, then a 401, opens the login over the app", async () => {
    let up = false;
    const { session, api } = rig({
      "GET api/session": () => {
        if (!up) throw new TypeError("down");
        return reply(200, { state: "login" });
      },
      "GET api/config": () => unauth(),
    });
    await session.check();
    expect(session.view.value).toBe("ok");
    up = true;
    void api.config();
    await flush();
    expect(session.view.value).toBe("login");
    expect(session.started.value).toBe(true);
  });

  it("a 401 whose body is not JSON is not mistaken for an ended session", async () => {
    const { session, api } = rig({
      "GET api/session": () => reply(200, { state: "ok" }),
      "GET api/config": () => new Response("<html>401</html>", { status: 401 }),
    });
    await session.check();
    const r = await api.config();
    expect(r.ok).toBe(false);
    expect(session.view.value).toBe("ok");
  });
});

describe("verify15: service worker pinning", () => {
  const worker = readFileSync(new URL("../../public/sw.js", import.meta.url), "utf8");
  const pinned = (assets: string[]) => {
    const src = pinServiceWorker(worker, "0123456789abcdef", assets);
    const m = /const ASSETS = (\[.*\]);/.exec(src);
    return { src, list: JSON.parse(m?.[1] ?? "null") as string[] };
  };

  it("keeps only flat hashed names and survives odd ones", () => {
    const odd = [
      "assets/ok-AbC_1.js",
      "assets/with space.js",
      "assets/ünï.js",
      "assets/a/b.js",
      "assets/",
      "assets/x.js\n",
      "assets/x.js?v=1",
      "assets/$&.js",
      'assets/"quote.js',
      "/assets/lead.js",
      "index.html",
    ];
    const { src, list } = pinned(odd);
    expect(list).toEqual(["assets/ok-AbC_1.js"]);
    expect(() => new vm.Script(src)).not.toThrow();
  });

  it("an empty list is valid JS and pins nothing", () => {
    const { src, list } = pinned([]);
    expect(list).toEqual([]);
    expect(() => new vm.Script(src)).not.toThrow();
  });

  it("the cache name follows the build id", () => {
    const a = pinServiceWorker(worker, "aaaaaaaa", []);
    const b = pinServiceWorker(worker, "bbbbbbbb", []);
    expect(a).not.toEqual(b);
    expect(() => pinServiceWorker(worker, "ABCDEF12", [])).toThrow();
  });

  function runWorker(assets: string[]) {
    const src = pinServiceWorker(worker, "0123456789abcdef", assets);
    const listeners: Record<string, (e: unknown) => void> = {};
    const sandbox: Record<string, unknown> = {
      self: {
        addEventListener: (n: string, f: (e: unknown) => void) => {
          listeners[n] = f;
        },
        registration: { scope: "https://h.example/app/" },
        skipWaiting: () => Promise.resolve(),
        clients: { claim: () => Promise.resolve() },
      },
      caches: { match: async () => undefined, open: async () => ({}), keys: async () => [] },
      URL,
      fetch: async () => new Response("x"),
    };
    vm.runInNewContext(src, sandbox);
    return (url: string, init: { method?: string; mode?: string } = {}) => {
      let responded = false;
      listeners.fetch?.({
        request: { url, method: init.method ?? "GET", mode: init.mode ?? "no-cors" },
        respondWith: () => {
          responded = true;
        },
        waitUntil: () => {},
      });
      return responded;
    };
  }

  it("the worker handles only what it should", () => {
    const handles = runWorker(["assets/index-1.js"]);
    expect(handles("https://h.example/app/assets/index-1.js")).toBe(true);
    expect(handles("https://h.example/app/assets/other-2.js")).toBe(false);
    expect(handles("https://h.example/app/assets/index-1.js", { method: "POST" })).toBe(false);
    expect(handles("https://h.example/app/api/jobs/x")).toBe(false);
    expect(handles("https://h.example/app/api")).toBe(false);
    expect(handles("https://h.example/app/api/session")).toBe(false);
    expect(handles("https://other.example/app/assets/index-1.js")).toBe(false);
    expect(handles("https://h.example/other/assets/index-1.js")).toBe(false);
    expect(handles("https://h.example/app/", { mode: "navigate" })).toBe(true);
    expect(handles("https://h.example/app/icon.svg", { mode: "navigate" })).toBe(false);
  });

  it("the built worker in dist (if present) pins every asset of the bundle", () => {
    let dist: string;
    try {
      dist = readFileSync(new URL("../../dist/sw.js", import.meta.url), "utf8");
    } catch {
      return;
    }
    const list = JSON.parse(/const ASSETS = (\[.*\]);/.exec(dist)?.[1] ?? "[]") as string[];
    const dir = localPath(new URL("../../dist/assets/", import.meta.url));
    const files = readdirSync(dir).filter((f) => statSync(join(dir, f)).isFile());
    expect([...list].sort()).toEqual(files.map((f) => `assets/${f}`).sort());
  });
});

describe("verify15: texts", () => {
  const src = localPath(new URL("..", import.meta.url));
  function files(dir: string): string[] {
    return readdirSync(dir).flatMap((n) => {
      const p = join(dir, n);
      if (statSync(p).isDirectory()) return n === "generated" ? [] : files(p);
      return /\.(ts|tsx)$/.test(n) && !/\.test\./.test(n) ? [p] : [];
    });
  }
  const code = files(src)
    .map((f) => readFileSync(f, "utf8"))
    .join("\n");
  const enT = en as Record<string, string>;
  const itT = it_ as Record<string, string>;

  it("en and it have the same keys", () => {
    expect(Object.keys(itT).sort()).toEqual(Object.keys(enT).sort());
  });

  it("every literal t(...) key used in code exists in en and it", () => {
    const keys = [...code.matchAll(/\bt\(\s*"([a-z][a-z_.0-9]*)"/g)].map((m) => m[1] ?? "");
    expect(keys.length).toBeGreaterThan(20);
    const plain = keys.filter((k) => !k.includes("."));
    expect(plain.filter((k) => !(k in enT))).toEqual([]);
    expect(plain.filter((k) => !(k in itT))).toEqual([]);
  });

  it("every backend error and warning code has a text in both languages", () => {
    const root = localPath(new URL("../../../src/pocketslicer/", import.meta.url));
    const api = readFileSync(join(root, "api.py"), "utf8");
    const cfg = readFileSync(join(root, "config.py"), "utf8");
    const errs = [...api.matchAll(/error\(\s*\d+,\s*"([a-z_]+)"/g)].map((m) => `error_${m[1]}`);
    const warns = [...cfg.matchAll(/warnings\.append\("([a-z_]+)"/g)].map((m) => `warning_${m[1]}`);
    for (const u of ["username", "password"]) {
      warns.push(`warning_auth_${u}_conflict`, `warning_auth_${u}_file_unreadable`);
    }
    const missing = [...errs, ...warns].filter((k) => !(k in enT) || !(k in itT));
    expect(missing).toEqual([]);
  });

  it("placeholders match between en and it", () => {
    const ph = (s: string) => (s.match(/\{[a-z_]+\}/g) ?? []).sort().join();
    const bad = Object.keys(enT).filter((k) => ph(enT[k] ?? "") !== ph(itT[k] ?? ""));
    expect(bad).toEqual([]);
  });
});

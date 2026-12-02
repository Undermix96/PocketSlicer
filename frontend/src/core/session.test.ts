// Login flow of the single user (D52): calls wait for a new login and are sent again.
import { describe, expect, it } from "vitest";
import { createApi } from "./api.ts";
import { SessionController } from "./session.ts";

type Answer = { status: number; body: unknown; headers?: Record<string, string> };

function server(answers: Record<string, Answer[]>) {
  const calls: string[] = [];
  const fetcher = (async (input: RequestInfo | URL, init?: RequestInit) => {
    const key = `${init?.method ?? "GET"} ${String(input).split("?")[0]}`;
    calls.push(key);
    const queue = answers[key];
    const answer = (queue && queue.length > 1 ? queue.shift() : queue?.[0]) ?? {
      status: 404,
      body: { error: "not_found" },
    };
    return new Response(JSON.stringify(answer.body), {
      status: answer.status,
      headers: answer.headers,
    });
  }) as typeof fetch;
  return { fetcher, calls };
}

const flush = () => new Promise<void>((resolve) => setTimeout(resolve, 0));
const CONFIG = { status: 200, body: { version: "x" } };

function setup(answers: Record<string, Answer[]>) {
  const { fetcher, calls } = server(answers);
  const session = new SessionController();
  const api = createApi(fetcher, session);
  session.attach(api);
  return { session, api, calls };
}

describe("session", () => {
  it("starts on the login screen without a session and opens the app after login", async () => {
    const { session } = setup({
      "GET api/session": [{ status: 200, body: { state: "login" } }],
      "POST api/session": [{ status: 200, body: { state: "ok" } }],
    });
    await session.check();
    expect(session.view.value).toBe("login");
    expect(session.started.value).toBe(false);
    await session.login("u", "p");
    expect(session.view.value).toBe("ok");
    expect(session.started.value).toBe(true);
  });

  it("repeats a call refused for an ended session once the user logs in again", async () => {
    const { session, api, calls } = setup({
      "GET api/session": [{ status: 200, body: { state: "ok" } }],
      "GET api/config": [{ status: 401, body: { error: "auth_required" } }, CONFIG],
      "POST api/session": [{ status: 200, body: { state: "ok" } }],
    });
    await session.check();
    let done = false;
    const pending = api.config().then((r) => {
      done = true;
      return r;
    });
    await flush();
    expect(session.view.value).toBe("login");
    expect(session.expired.value).toBe(true);
    expect(session.started.value).toBe(true); // the app stays mounted below
    expect(done).toBe(false);
    await session.login("u", "p");
    const result = await pending;
    expect(result.ok).toBe(true);
    expect(calls.filter((c) => c === "GET api/config")).toHaveLength(2);
  });

  it("several waiting calls all go on after one login", async () => {
    const { session, api } = setup({
      "GET api/session": [{ status: 200, body: { state: "ok" } }],
      "GET api/config": [
        { status: 401, body: { error: "auth_required" } },
        { status: 401, body: { error: "auth_required" } },
        CONFIG,
      ],
      "POST api/session": [{ status: 200, body: { state: "ok" } }],
    });
    await session.check();
    const both = Promise.all([api.config(), api.config()]);
    await flush();
    await session.login("u", "p");
    const results = await both;
    expect(results.every((r) => r.ok)).toBe(true);
  });

  it("keeps waiting after a wrong password and shows why", async () => {
    const { session, api } = setup({
      "GET api/session": [{ status: 200, body: { state: "ok" } }],
      "GET api/config": [{ status: 401, body: { error: "auth_required" } }, CONFIG],
      "POST api/session": [
        { status: 401, body: { error: "login_failed" } },
        { status: 429, body: { error: "login_locked" }, headers: { "retry-after": "30" } },
        { status: 200, body: { state: "ok" } },
      ],
    });
    await session.check();
    let done = false;
    void api.config().then(() => {
      done = true;
    });
    await flush();
    await session.login("u", "wrong");
    expect(session.error.value).toEqual({ error: "login_failed", seconds: undefined });
    await session.login("u", "wrong");
    expect(session.error.value).toEqual({ error: "login_locked", seconds: 30 });
    await flush();
    expect(done).toBe(false);
    await session.login("u", "p");
    await flush();
    expect(done).toBe(true);
    expect(session.error.value).toBeNull();
  });

  it("shows the blocked page with its reasons", async () => {
    const { session } = setup({
      "GET api/session": [
        { status: 200, body: { state: "blocked", problems: ["auth_not_configured"] } },
      ],
    });
    await session.check();
    expect(session.view.value).toBe("blocked");
    expect(session.problems.value).toEqual(["auth_not_configured"]);
  });

  it("opens the app offline, so it shows its own unreachable card (offline shell)", async () => {
    const session = new SessionController();
    const api = createApi((() => Promise.reject(new Error("offline"))) as typeof fetch, session);
    session.attach(api);
    await session.check();
    expect(session.view.value).toBe("ok");
    expect(session.started.value).toBe(true);
    expect(await api.config()).toMatchObject({ ok: false, error: "server_unreachable" });
  });

  it("logs out to the login screen", async () => {
    const { session, calls } = setup({
      "GET api/session": [{ status: 200, body: { state: "ok" } }],
      "DELETE api/session": [{ status: 200, body: { state: "login" } }],
    });
    await session.check();
    await session.logout();
    expect(session.view.value).toBe("login");
    expect(session.expired.value).toBe(false); // a deliberate logout is not "session ended"
    expect(calls).toContain("DELETE api/session");
  });

  it("other errors are returned, not turned into a login", async () => {
    const { session, api } = setup({
      "GET api/session": [{ status: 200, body: { state: "ok" } }],
      "GET api/config": [{ status: 503, body: { error: "auth_not_configured" } }],
    });
    await session.check();
    const result = await api.config();
    expect(result).toMatchObject({ ok: false, error: "auth_not_configured" });
    expect(session.view.value).toBe("ok");
  });
});

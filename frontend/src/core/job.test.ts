// The two-step job against a fake API and manual timers.
import { describe, expect, test } from "vitest";
import type { Api, JobState, JobView, Result, Settings } from "./api.ts";
import { createApi } from "./api.ts";
import { CONFIG_DEBOUNCE_MS, JobController, POLL_RETRIES, STORAGE_KEY } from "./job.ts";

const settings = (overrides: Record<string, string> = {}): Settings => ({
  printer: "p",
  filament: "f",
  print: "r",
  overrides,
});

const view = (state: JobState, extra: Partial<JobView> = {}): JobView => ({
  id: "j1",
  state,
  prepared: state !== "preparing" && state !== "error",
  error: null,
  error_detail: null,
  plate_error: null,
  presets: {},
  overrides: {},
  models: ["a.stl"],
  gcode_name: "a.gcode",
  created_at: "2026-12-01T00:00:00+00:00",
  finished_at: null,
  stats: null,
  ...extra,
});

const ok = <T>(body: T): Result<T> => ({ ok: true, body });
const refused = <T>(error: string, parameter?: string): Result<T> => ({
  ok: false,
  error,
  parameter,
});

function fakes() {
  const calls: string[] = [];
  let server = view("ready");
  const next: Partial<Record<keyof Api, Result<unknown>[]>> = {};
  const take = <T>(name: keyof Api, fallback: () => Result<T>): Promise<Result<T>> => {
    const queued = next[name]?.shift() as Result<T> | undefined;
    return Promise.resolve(queued ?? fallback());
  };
  const api: Api = {
    config: () => take("config", () => refused("unused")),
    profiles: () => take("profiles", () => refused("unused")),
    values: () => take("values", () => refused("unused")),
    session: async () => ({ ok: false, error: "unused" }),
    login: async () => ({ ok: false, error: "unused" }),
    logout: async () => ({ ok: false, error: "unused" }),
    createJob: (s) => {
      calls.push(`create ${JSON.stringify(s.overrides)}`);
      return take("createJob", () => ok({ id: "j1" }));
    },
    job: () => {
      calls.push("poll");
      return take("job", () => ok(server));
    },
    configure: (_id, s) => {
      calls.push(`configure ${JSON.stringify(s.overrides)}`);
      return take("configure", () => ok(view("preparing")));
    },
    slice: () => {
      calls.push("slice");
      return take("slice", () => ok(view("queued")));
    },
    send: (_id, print) => {
      calls.push(`send ${print}`);
      return take("send", () => ok({ ok: true, print_started: print }));
    },
  };

  let timers: { id: number; ms: number; callback: () => void }[] = [];
  let counter = 0;
  const manual = {
    set(callback: () => void, ms: number) {
      counter += 1;
      timers.push({ id: counter, ms, callback });
      return counter;
    },
    clear(handle: unknown) {
      timers = timers.filter((t) => t.id !== handle);
    },
  };
  const flush = () => new Promise<void>((resolve) => setTimeout(resolve, 0));
  /** runs the pending timers, `rounds` times */
  const tick = async (rounds = 1) => {
    for (let i = 0; i < rounds; i += 1) {
      const due = timers;
      timers = [];
      for (const t of due) t.callback();
      await flush();
    }
  };
  const stored = new Map<string, string>();
  const storage = {
    getItem: (k: string) => stored.get(k) ?? null,
    setItem: (k: string, v: string) => void stored.set(k, v),
    removeItem: (k: string) => void stored.delete(k),
  };
  return {
    api,
    calls,
    next,
    tick,
    flush,
    stored,
    storage,
    timers: () => timers,
    serve: (job: JobView) => {
      server = job;
    },
    controller: new JobController(api, storage, manual),
  };
}

const files = [new File(["x"], "a.stl")];

async function uploaded() {
  const f = fakes();
  await f.controller.upload(settings(), files);
  f.calls.length = 0;
  return f;
}

describe("upload and slice", () => {
  test("upload arranges, then slicing is a second step", async () => {
    const f = fakes();
    expect(await f.controller.upload(settings({ perimeters: "2" }), files)).toBe(true);
    expect(f.calls).toEqual(['create {"perimeters":"2"}', "poll"]);
    expect(f.controller.status.value.job?.state).toBe("ready");
    expect(f.controller.canSlice()).toBe(true);
    await f.controller.slice();
    expect(f.controller.status.value.job?.state).toBe("queued");
    expect(f.controller.canSlice()).toBe(false);
    f.serve(view("done"));
    const before = f.controller.status.value.revision;
    await f.tick();
    expect(f.controller.status.value.job?.state).toBe("done");
    expect(f.controller.status.value.revision).toBe(before + 1);
    expect(f.timers()).toEqual([]);
  });

  test("a refused upload keeps no job and reports the parameter", async () => {
    const f = fakes();
    f.next.createJob = [refused("invalid_parameter_value", "perimeters")];
    expect(await f.controller.upload(settings(), files)).toBe(false);
    expect(f.controller.status.value).toMatchObject({
      job: null,
      working: false,
      error: { code: "invalid_parameter_value", parameter: "perimeters" },
    });
    expect(f.stored.size).toBe(0);
  });

  test("a plate error cannot be sliced", async () => {
    const f = fakes();
    f.serve(view("ready", { plate_error: "model_too_large" }));
    await f.controller.upload(settings(), files);
    expect(f.controller.canSlice()).toBe(false);
  });

  test("network hiccups are retried, then reported", async () => {
    const f = fakes();
    f.next.job = Array.from({ length: POLL_RETRIES + 1 }, () => refused("server_unreachable"));
    await f.controller.upload(settings(), files);
    await f.tick(POLL_RETRIES);
    expect(f.controller.status.value.error?.code).toBe("server_unreachable");
    expect(f.timers().length).toBe(1);
    await f.tick();
    expect(f.controller.status.value.error).toBeNull();
  });

  test("a job gone from the server is dropped", async () => {
    const f = await uploaded();
    await f.controller.slice();
    f.next.job = [refused("job_not_found")];
    await f.tick();
    expect(f.controller.status.value.job).toBeNull();
    expect(f.controller.status.value.error?.code).toBe("job_not_found");
    expect(f.stored.size).toBe(0);
  });
});

describe("settings changes (D27)", () => {
  test("a real change arranges again after a pause; the same value does not", async () => {
    const f = await uploaded();
    f.controller.setSettings(settings());
    expect(f.timers()).toEqual([]);
    f.controller.setSettings(settings({ perimeters: "4" }));
    expect(f.controller.status.value.stale).toBe(true);
    expect(f.timers()[0].ms).toBe(CONFIG_DEBOUNCE_MS);
    await f.tick();
    expect(f.calls).toEqual(['configure {"perimeters":"4"}', "poll"]);
    expect(f.controller.status.value.stale).toBe(false);
  });

  test("going back before the pause ends sends nothing", async () => {
    const f = await uploaded();
    f.controller.setSettings(settings({ perimeters: "4" }));
    f.controller.setSettings(settings());
    await f.tick();
    expect(f.calls).toEqual([]);
  });

  test("slicing with unsent changes arranges first, then slices once: one tap", async () => {
    const f = await uploaded();
    f.controller.setSettings(settings({ perimeters: "4" }));
    await f.controller.slice();
    await f.flush();
    // Never the older settings: the slice request comes after the arrangement with the new ones.
    expect(f.calls).toEqual(['configure {"perimeters":"4"}', "poll", "slice"]);
  });

  test("a refused arrangement cancels the slice that was waiting for it", async () => {
    const f = await uploaded();
    f.next.configure = [refused("invalid_parameter_value", "brim_width")];
    f.controller.setSettings(settings({ brim_width: "999" }));
    await f.controller.slice();
    await f.flush();
    expect(f.calls).toEqual(['configure {"brim_width":"999"}']);
    f.controller.setSettings(settings());
    await f.tick();
    expect(f.calls).not.toContain("slice");
  });

  test("a slice that was waiting is cancelled when the user changes their mind", async () => {
    const f = await uploaded();
    f.controller.setSettings(settings({ perimeters: "4" }));
    const tap = f.controller.slice();
    // An invalid value, an open confirmation or other presets: the store cancels the slice.
    f.controller.cancelPendingSlice();
    await tap;
    await f.flush();
    expect(f.calls).toEqual(['configure {"perimeters":"4"}', "poll"]);
  });

  test("a poll that finds nothing new does not touch the status", async () => {
    const f = await uploaded();
    await f.controller.slice();
    f.serve(view("slicing"));
    await f.tick();
    const before = f.controller.status.value;
    await f.tick();
    await f.tick();
    expect(f.controller.status.value).toBe(before);
    f.serve(view("done"));
    await f.tick();
    expect(f.controller.status.value).not.toBe(before);
  });

  test("changes during a slice are sent when it ends", async () => {
    const f = await uploaded();
    await f.controller.slice();
    f.serve(view("slicing"));
    f.controller.setSettings(settings({ perimeters: "4" }));
    await f.tick();
    expect(f.calls.filter((c) => c.startsWith("configure"))).toEqual([]);
    f.serve(view("done"));
    await f.tick();
    f.serve(view("ready"));
    await f.tick();
    expect(f.calls).toContain('configure {"perimeters":"4"}');
  });

  test("a refused change keeps the plate, blocks slicing and shows the parameter", async () => {
    const f = await uploaded();
    f.next.configure = [refused("invalid_parameter_value", "brim_width")];
    f.controller.setSettings(settings({ brim_width: "999" }));
    await f.tick();
    expect(f.controller.status.value.error?.parameter).toBe("brim_width");
    await f.controller.slice();
    expect(f.calls).not.toContain("slice");
    f.controller.setSettings(settings());
    expect(f.controller.status.value.error).toBeNull();
    expect(f.controller.status.value.stale).toBe(false);
  });

  test("job_busy polls and sends again", async () => {
    const f = await uploaded();
    f.next.configure = [refused("job_busy")];
    f.controller.setSettings(settings({ perimeters: "4" }));
    await f.tick(2);
    expect(f.calls.filter((c) => c.startsWith("configure")).length).toBe(2);
    expect(f.controller.status.value.stale).toBe(false);
  });

  test("a failed upload job cannot be reconfigured", async () => {
    const f = fakes();
    f.serve(view("error", { error: "model_invalid" }));
    await f.controller.upload(settings(), files);
    f.calls.length = 0;
    f.controller.setSettings(settings({ perimeters: "4" }));
    await f.tick();
    expect(f.calls).toEqual([]);
  });
});

describe("resume (D48)", () => {
  test("keeps the job id and preset ids only", async () => {
    const f = await uploaded();
    expect(JSON.parse(f.stored.get(STORAGE_KEY)!)).toEqual({
      id: "j1",
      presets: { printer: "p", filament: "f", print: "r" },
    });
  });

  test("returns the job's own overrides", async () => {
    const f = fakes();
    f.serve(view("done", { overrides: { perimeters: "5" } }));
    const overrides = await f.controller.resume("j1", settings());
    expect(overrides).toEqual({ perimeters: "5" });
    f.controller.setSettings(settings({ perimeters: "5" }));
    expect(f.controller.status.value.stale).toBe(false);
  });

  test("forgets a job the server no longer has, keeps it when unreachable", async () => {
    const f = fakes();
    f.stored.set(STORAGE_KEY, "x");
    f.next.job = [refused("job_not_found")];
    expect(await f.controller.resume("j1", settings())).toBeNull();
    expect(f.stored.size).toBe(0);
    f.next.job = [refused("server_unreachable")];
    expect(await f.controller.resume("j1", settings())).toBeNull();
    expect(f.controller.remembered()?.id).toBe("j1");
  });

  test.each(["", "null", "{", '{"id":1}', '{"id":"a","presets":{}}'])(
    "ignores unreadable storage %j",
    (text) => {
      const f = fakes();
      f.stored.set(STORAGE_KEY, text);
      expect(f.controller.remembered()).toBeNull();
    },
  );
});

describe("sending", () => {
  async function done() {
    const f = fakes();
    f.serve(view("done"));
    await f.controller.upload(settings(), files);
    return f;
  }

  test.each([
    [false, false, "sent"],
    [true, true, "printing"],
    [true, false, "not_started"],
  ])("print=%s started=%s gives %s", async (print, started, status) => {
    const f = await done();
    f.next.send = [ok({ ok: true, print_started: started })];
    await f.controller.send(print);
    expect(f.controller.status.value.send.status).toBe(status);
  });

  test("a printer error is kept as a code", async () => {
    const f = await done();
    f.next.send = [refused("printer_unreachable")];
    await f.controller.send(true);
    expect(f.controller.status.value.send).toEqual({
      status: "failed",
      error: "printer_unreachable",
    });
  });

  test("nothing is sent before the slice is done, nor twice at once", async () => {
    const f = await uploaded();
    await f.controller.send(true);
    expect(f.calls).toEqual([]);
    const g = await done();
    g.calls.length = 0;
    await Promise.all([g.controller.send(true), g.controller.send(true)]);
    expect(g.calls).toEqual(["send true"]);
  });
});

describe("api client", () => {
  const client = (status: number, body: string) =>
    createApi((async () => new Response(body, { status })) as typeof fetch);

  test("returns stable codes", async () => {
    expect(await client(400, '{"error":"unknown_preset"}').profiles()).toEqual({
      ok: false,
      error: "unknown_preset",
      parameter: undefined,
    });
    expect(await client(502, "<html>").profiles()).toMatchObject({ error: "unknown_error" });
    expect(await client(200, "not json").profiles()).toMatchObject({ error: "unknown_error" });
    const offline = createApi((async () => {
      throw new TypeError("offline");
    }) as typeof fetch);
    expect(await offline.job("a")).toEqual({ ok: false, error: "server_unreachable" });
  });

  test("uses relative URLs (D45)", async () => {
    const urls: string[] = [];
    const api = createApi((async (url: string) => {
      urls.push(url);
      return new Response("{}", { status: 200 });
    }) as typeof fetch);
    await api.config();
    await api.values(settings());
    await api.send("a/b", false);
    expect(urls).toEqual([
      "api/config",
      "api/profiles/values?printer=p&filament=f&print=r",
      "api/jobs/a%2Fb/send",
    ]);
  });
});

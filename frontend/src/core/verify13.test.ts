// Independent verification of the job state machine after the first round of fixes.
import { describe, expect, test } from "vitest";
import type { Api, JobState, JobView, Result, Settings } from "./api.ts";
import { JobController } from "./job.ts";

const settings = (overrides: Record<string, string> = {}, filament = "f"): Settings => ({
  printer: "p",
  filament,
  print: "r",
  overrides,
});
const view = (state: JobState): JobView => ({
  id: "j1",
  state,
  prepared: state !== "preparing",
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
});
const ok = <T>(body: T): Result<T> => ({ ok: true, body });
const lost = { ok: false as const, error: "server_unreachable" };
const flush = () => new Promise<void>((resolve) => setTimeout(resolve, 0));
function deferred<T>() {
  let resolve: (v: T) => void = () => {};
  const promise = new Promise<T>((r) => {
    resolve = r;
  });
  return { promise, resolve };
}

function fakes(extra: Partial<Api> = {}) {
  const server = { job: view("ready") };
  const api: Api = {
    config: async () => lost,
    profiles: async () => lost,
    values: async () => lost,
    session: async () => ({ ok: false, error: "unused" }),
    login: async () => ({ ok: false, error: "unused" }),
    logout: async () => ({ ok: false, error: "unused" }),
    createJob: async () => ok({ id: "j1" }),
    job: async () => ok(server.job),
    configure: async () => ok(view("preparing")),
    slice: async () => ok(view("queued")),
    send: async () => ok({ ok: true, print_started: false }),
    ...extra,
  };
  let timers: { id: number; callback: () => void }[] = [];
  let counter = 0;
  const manual = {
    set(callback: () => void) {
      counter += 1;
      timers.push({ id: counter, callback });
      return counter;
    },
    clear(handle: unknown) {
      timers = timers.filter((t) => t.id !== handle);
    },
  };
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
  return { server, tick, stored, api, controller: new JobController(api, storage, manual) };
}
const files = [new File(["x"], "a.stl")];

describe("job races", () => {
  test("revert while a configure is in flight, answer lost: still not arranged", async () => {
    const answer = deferred<Result<JobView>>();
    const f = fakes({ configure: () => answer.promise });
    await f.controller.upload(settings(), files);
    f.controller.setSettings(settings({ temperature: "230" }));
    await f.tick();
    f.controller.setSettings(settings()); // revert before the answer
    answer.resolve(lost); // the server may have applied 230
    await flush();
    await f.tick(2);
    expect(f.controller.status.value.stale).toBe(true);
  });

  test("a lost slice answer does not leave the job unpolled", async () => {
    const f = fakes();
    await f.controller.upload(settings(), files);
    f.api.slice = async () => {
      f.server.job = view("done"); // accepted, the answer is lost
      return lost;
    };
    await f.controller.slice();
    await f.tick(5);
    expect(f.controller.status.value.job?.state).toBe("done");
  });

  test("a change made while a refused slice request is in flight is still sent", async () => {
    const answer = deferred<Result<JobView>>();
    const sent: string[] = [];
    const f = fakes({
      slice: () => answer.promise,
      configure: async (_id, s) => {
        sent.push(s.overrides.temperature);
        return ok(view("preparing"));
      },
    });
    await f.controller.upload(settings(), files);
    const slicing = f.controller.slice();
    f.controller.setSettings(settings({ temperature: "230" }));
    await f.tick(); // debounce ends while slicing
    answer.resolve({ ok: false, error: "queue_full" });
    await slicing;
    await f.tick(5);
    expect(sent).toEqual(["230"]);
  });

  test("a reload during the resume request keeps the job (D48)", async () => {
    const f = fakes({ job: () => new Promise(() => {}) });
    f.stored.set("pocketslicer.job", JSON.stringify({ id: "j1", presets: settings() }));
    void f.controller.resume("j1", settings());
    expect(f.stored.size).toBe(1);
  });

  test("presets of a configure with a lost answer are remembered or re-checked", async () => {
    const f = fakes({ configure: async () => lost });
    await f.controller.upload(settings({}, "pla"), files);
    f.controller.setSettings(settings({}, "petg"));
    await f.tick(); // applied by the server, answer lost, then the page is reloaded
    expect(f.controller.remembered()?.presets.filament).toBe("petg");
  });
});

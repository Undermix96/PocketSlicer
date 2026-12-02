// Recovery paths found by the screen verification: a refused upload keeps the current job, and a
// failed slice can be tried again.
import { describe, expect, test } from "vitest";
import type { Api, JobState, JobView, Result, Settings } from "./api.ts";
import { JobController } from "./job.ts";

const settings: Settings = { printer: "p", filament: "f", print: "r", overrides: {} };
const view = (state: JobState, extra: Partial<JobView> = {}): JobView => ({
  id: "j1",
  state,
  prepared: true,
  error: null,
  error_detail: null,
  plate_error: null,
  presets: {},
  overrides: {},
  models: ["a.stl"],
  gcode_name: "a.gcode",
  created_at: "",
  finished_at: null,
  stats: null,
  ...extra,
});
const ok = <T>(body: T): Result<T> => ({ ok: true, body });

function setup(server: { job: JobView }, create: () => Result<{ id: string }>) {
  const calls: string[] = [];
  const nope = () => Promise.resolve({ ok: false, error: "unused" } as Result<never>);
  const api: Api = {
    config: nope,
    profiles: nope,
    values: nope,
    session: async () => ({ ok: false, error: "unused" }),
    login: async () => ({ ok: false, error: "unused" }),
    logout: async () => ({ ok: false, error: "unused" }),
    createJob: async () => create(),
    job: async () => ok(server.job),
    configure: async () => {
      calls.push("configure");
      return ok(view("preparing"));
    },
    slice: async () => {
      calls.push("slice");
      return ok(view("queued"));
    },
    send: nope,
  };
  const timers = { set: () => 0, clear: () => undefined };
  return { calls, controller: new JobController(api, null, timers) };
}

const files = [new File(["x"], "a.stl")];

describe("recovery", () => {
  test("a refused upload keeps the job that was on screen", async () => {
    const server = { job: view("done") };
    let refuse = false;
    const { controller } = setup(server, () =>
      refuse
        ? { ok: false, error: "invalid_parameter_value", parameter: "brim_width" }
        : ok({ id: "j1" }),
    );
    await controller.upload(settings, files);
    refuse = true;
    expect(await controller.upload(settings, files)).toBe(false);
    const status = controller.status.value;
    expect(status.job?.state).toBe("done");
    expect(status.uploading).toBeNull();
    expect(status.error).toEqual({ code: "invalid_parameter_value", parameter: "brim_width" });
    expect(controller.canSlice()).toBe(false);
  });

  test("slicing is off while files are being sent", async () => {
    const server = { job: view("ready") };
    const { controller } = setup(server, () => ok({ id: "j1" }));
    await controller.upload(settings, files);
    expect(controller.canSlice()).toBe(true);
    const pending = controller.upload(settings, files);
    expect(controller.status.value.uploading).toBe(0);
    expect(controller.canSlice()).toBe(false);
    await pending;
  });

  test("after a failed slice the plate is arranged again, then it can be sliced", async () => {
    const server = { job: view("error", { error: "engine_timeout" }) };
    const { controller, calls } = setup(server, () => ok({ id: "j1" }));
    await controller.upload(settings, files);
    expect(controller.canSlice()).toBe(true);
    await controller.slice();
    expect(calls).toEqual(["configure"]);
  });

  test("a job that never converted its models cannot be tried again", async () => {
    const server = { job: view("error", { error: "model_invalid", prepared: false }) };
    const { controller } = setup(server, () => ok({ id: "j1" }));
    await controller.upload(settings, files);
    expect(controller.canSlice()).toBe(false);
  });
});

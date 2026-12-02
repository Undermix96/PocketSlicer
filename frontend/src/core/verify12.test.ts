// Independent verification of the web core: each test states an expected behaviour of the spec
// (brief §3, D36, D47, D48, D49). Preset values are invented.
import { describe, expect, test } from "vitest";
import type { Api, JobState, JobView, Result, Settings } from "./api.ts";
import { setting } from "./catalog.ts";
import { answer, changePresets, createEditor, type Editor, edit } from "./editor.ts";
import { JobController } from "./job.ts";
import { checkField } from "./values.ts";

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
const flush = () => new Promise<void>((resolve) => setTimeout(resolve, 0));

function fakes(extra: Partial<Api> = {}) {
  const calls: string[] = [];
  const server = { job: view("ready") };
  const api: Api = {
    config: async () => ({ ok: false, error: "unused" }),
    profiles: async () => ({ ok: false, error: "unused" }),
    values: async () => ({ ok: false, error: "unused" }),
    session: async () => ({ ok: false, error: "unused" }),
    login: async () => ({ ok: false, error: "unused" }),
    logout: async () => ({ ok: false, error: "unused" }),
    createJob: async () => ok({ id: "j1" }),
    job: async () => ok(server.job),
    configure: async (_id, s) => {
      calls.push(`configure ${JSON.stringify(s.overrides)}`);
      return ok(view("preparing"));
    },
    slice: async () => {
      calls.push("slice");
      return ok(view("queued"));
    },
    send: async (_id, print) => {
      calls.push(`send ${print}`);
      return ok({ ok: true, print_started: print });
    },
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
  return { calls, server, tick, controller: new JobController(api, null, manual) };
}

const files = [new File(["x"], "a.stl")];

describe("job", () => {
  test("a setting changed while the files upload is never lost", async () => {
    let release: (r: Result<{ id: string }>) => void = () => {};
    const f = fakes({ createJob: () => new Promise((resolve) => (release = resolve)) });
    const done = f.controller.upload(settings(), files);
    f.controller.setSettings(settings({ temperature: "230" }));
    release(ok({ id: "j1" }));
    await done;
    await f.controller.slice();
    await f.tick(3);
    expect(f.calls[0]).toBe('configure {"temperature":"230"}');
  });

  test("an older G-code is not printed while the screen shows newer settings", async () => {
    const f = fakes();
    f.server.job = view("done");
    await f.controller.upload(settings(), files);
    f.controller.setSettings(settings({ temperature: "230" }));
    await f.controller.send(true);
    expect(f.calls).not.toContain("send true");
  });

  test("a job gone at configure time leaves an error to show", async () => {
    const f = fakes({ configure: async () => ({ ok: false, error: "job_not_found" }) });
    await f.controller.upload(settings(), files);
    f.controller.setSettings(settings({ temperature: "230" }));
    await f.tick();
    expect(f.controller.status.value.error?.code).toBe("job_not_found");
  });

  test("a resumed job with a slice failure accepts new settings", async () => {
    const f = fakes();
    // A failed slice: the server says the models are converted.
    f.server.job = view("error", { error: "engine_timeout", prepared: true });
    await f.controller.resume("j1", settings());
    f.controller.setSettings(settings({ layer_height: "0.3" }));
    await f.tick();
    expect(f.calls).toContain('configure {"layer_height":"0.3"}');
  });

  test("reverting after a lost configure answer does not slice the unwanted settings", async () => {
    const f = fakes({ configure: async () => ({ ok: false, error: "server_unreachable" }) });
    await f.controller.upload(settings(), files);
    f.controller.setSettings(settings({ temperature: "230" }));
    await f.tick();
    // The server may have applied it: reverting must not count as "nothing to send".
    f.controller.setSettings(settings());
    expect(f.controller.status.value.stale).toBe(true);
  });
});

const preset = {
  perimeters: "2",
  top_solid_layers: "4",
  fill_density: "20%",
  support_material: "0",
  support_material_auto: "0",
  support_material_enforce_layers: "0",
  support_material_style: "grid",
  support_material_contact_distance: "0",
  support_material_synchronize_layers: "0",
  overhangs: "0",
  wipe_tower: "1",
  spiral_vase: "0",
  thin_walls: "0",
};

const seen = (start: Editor): string[] => {
  const ids: string[] = [];
  let editor = start;
  while (editor.pending) {
    ids.push(editor.pending.dialog.id);
    editor = answer(editor, true);
  }
  return ids;
};

describe("confirmations", () => {
  test("supports on asks both the wipe tower and the overhangs question", () => {
    expect(seen(edit(createEditor(preset), "support_material", "1"))).toEqual([
      "wipe_tower_sync",
      "supports_overhangs",
    ]);
  });

  test("a loaded preset asks every question it calls for", () => {
    const next = { ...preset, support_material: "1" };
    expect(seen(changePresets(createEditor(preset), next))).toContain("supports_overhangs");
  });

  test("refusing spiral vase when supports go on still asks about overhangs", () => {
    const vase = {
      ...preset,
      wipe_tower: "0",
      spiral_vase: "1",
      perimeters: "1",
      top_solid_layers: "0",
      fill_density: "0%",
    };
    const asked = edit(createEditor(vase), "support_material", "1");
    expect(asked.pending?.dialog.id).toBe("spiral_vase");
    expect(answer(asked, false).pending?.dialog.id).toBe("supports_overhangs");
  });

  test("spiral vase turning supports off also drops the automatic supports it added (D36)", () => {
    let editor = createEditor({ ...preset, wipe_tower: "0", overhangs: "1" });
    editor = edit(editor, "support_material", "1");
    editor = answer(edit(editor, "spiral_vase", "1"), true);
    expect(editor.overrides).not.toHaveProperty("support_material_auto");
  });

  test("auto supports turned off by the user stay off when the preset has them on (D36)", () => {
    let editor = createEditor({
      ...preset,
      wipe_tower: "0",
      overhangs: "1",
      support_material_auto: "1",
    });
    editor = edit(editor, "support_material_auto", "0");
    editor = edit(editor, "support_material", "1");
    expect(editor.overrides.support_material_auto).toBe("0");
  });
});

describe("typed values", () => {
  test("custom parameters are multi-line, as in PrusaSlicer", () => {
    for (const key of ["custom_parameters_print", "custom_parameters_printer"]) {
      expect(checkField(key, setting(key)!, '{\n"a": 1\n}')).toBeNull();
    }
  });

  test("an integer with no minimum in the source has floor 0 (brief §3)", () => {
    const key = "first_layer_bed_temperature";
    expect(checkField(key, setting(key)!, "-60")).not.toBeNull();
  });

  test("unparsable custom parameters and thumbnails are shown as errors (brief §3)", () => {
    expect(checkField("thumbnails", setting("thumbnails")!, "big picture")).not.toBeNull();
    const key = "custom_parameters_print";
    expect(checkField(key, setting(key)!, "{oops")).not.toBeNull();
  });

  test("characters the server refuses are refused by the UI too", () => {
    for (const bad of ["a\u000bb", "a\u000cb", "a b"]) {
      expect(checkField("start_gcode", setting("start_gcode")!, bad)).not.toBeNull();
    }
  });
});

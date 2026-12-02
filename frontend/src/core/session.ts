// The login of the single user (D52). Decides what the app shows: the blocked page, the login
// screen or the app. When a call finds the session ended, the login screen opens over the app
// and the call waits (AuthGate), so the plate, the settings and the job stay as they were.
import { signal } from "@preact/signals";
import type { Api, AuthGate } from "./api.ts";

export type SessionView = "checking" | "blocked" | "login" | "ok";

export interface LoginError {
  error: string;
  /** seconds to wait, for `login_locked` */
  seconds?: number;
}

export class SessionController implements AuthGate {
  readonly view = signal<SessionView>("checking");
  /** warning codes that explain the blocked page */
  readonly problems = signal<string[]>([]);
  readonly error = signal<LoginError | null>(null);
  readonly busy = signal(false);
  /** true once the app has been shown: later logins keep it mounted below the login screen */
  readonly started = signal(false);
  /** true while the login is open because the session ended (not after a deliberate logout) */
  readonly expired = signal(false);

  private api: Api | null = null;
  private waiting: (() => void)[] = [];
  private session = 0;

  attach(api: Api): void {
    this.api = api;
  }

  /** Asks the server whether a session is open. */
  async check(): Promise<void> {
    if (!this.api) return;
    this.view.value = "checking";
    const result = await this.api.session();
    if (!result.ok) {
      // Offline or the server restarting: the app opens on its own "unreachable" card with
      // Retry (D45, the offline shell); a call that then needs a session opens the login.
      this.apply("ok", []);
      return;
    }
    this.apply(result.body.state, result.body.problems ?? []);
  }

  async login(username: string, password: string): Promise<void> {
    if (!this.api || this.busy.value) return;
    this.busy.value = true;
    this.error.value = null;
    const result = await this.api.login(username, password);
    this.busy.value = false;
    if (result.ok) {
      this.apply("ok", []);
      return;
    }
    if (result.error === "auth_not_configured") {
      await this.check();
      return;
    }
    this.error.value = { error: result.error, seconds: result.retryAfter };
  }

  async logout(): Promise<void> {
    if (!this.api) return;
    await this.api.logout();
    this.error.value = null;
    this.expired.value = false;
    this.view.value = "login";
  }

  generation(): number {
    return this.session;
  }

  /** AuthGate: the session ended during a call. */
  required(sentUnder: number): Promise<void> {
    // Sent before the current session began (a slow call answered after a new login): send
    // it again at once instead of reopening the login.
    if (sentUnder !== this.session && this.view.value === "ok") return Promise.resolve();
    if (this.view.value === "ok") {
      this.error.value = { error: "auth_required" };
      this.expired.value = true;
      this.view.value = "login";
    }
    return new Promise((resolve) => this.waiting.push(resolve));
  }

  private apply(state: "ok" | "login" | "blocked", problems: string[]): void {
    this.problems.value = problems;
    this.view.value = state;
    if (state !== "ok") return;
    this.session += 1;
    this.error.value = null;
    this.expired.value = false;
    this.started.value = true;
    const waiting = this.waiting;
    this.waiting = [];
    for (const resolve of waiting) resolve();
  }
}

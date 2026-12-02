// Login and blocked screens (D52, D53), built from the existing tokens (D37).
import { useEffect, useRef, useState } from "preact/hooks";
import type { SessionController } from "../core/session.ts";

import { code, t } from "../i18n/index.ts";
import { Icon } from "./icons.tsx";

/** True over plain HTTP: the password and the session travel unencrypted (D53). */
export function unencrypted(): boolean {
  return typeof window !== "undefined" && !window.isSecureContext;
}

function loginMessage(error: { error: string; seconds?: number }): string {
  if (error.error === "login_locked") {
    return t("error_login_locked", { seconds: String(error.seconds ?? 30) });
  }
  return code("error", error.error);
}

export function Login({ session, overlay }: { session: SessionController; overlay: boolean }) {
  const user = useRef<HTMLInputElement>(null);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const error = session.error.value;
  const busy = session.busy.value;
  useEffect(() => user.current?.focus(), []);
  const submit = (e: Event) => {
    e.preventDefault();
    void session.login(username, password).then(() => setPassword(""));
  };
  return (
    <main
      class={overlay ? "login-screen overlay" : "login-screen"}
      data-testid="login"
      aria-labelledby="login-title"
    >
      <form class="login-card" onSubmit={submit} noValidate>
        <p class="brand">{t("app_name")}</p>
        <h1 id="login-title">{t("login_title")}</h1>
        {overlay && session.expired.value && <p class="muted">{t("login_again")}</p>}
        {unencrypted() && (
          <div class="card warn" role="note" data-testid="http-warning">
            <Icon name="warning" />
            <div>
              <p>
                <strong>{t("login_http_title")}</strong>
              </p>
              <p>{t("login_http_text")}</p>
            </div>
          </div>
        )}
        <label class="login-field">
          <span>{t("login_username")}</span>
          <input
            ref={user}
            class="control"
            type="text"
            name="username"
            autocomplete="username"
            autocapitalize="none"
            spellcheck={false}
            required
            value={username}
            onInput={(e) => setUsername((e.target as HTMLInputElement).value)}
          />
        </label>
        <label class="login-field">
          <span>{t("login_password")}</span>
          <input
            class="control"
            type="password"
            name="password"
            autocomplete="current-password"
            required
            value={password}
            onInput={(e) => setPassword((e.target as HTMLInputElement).value)}
          />
        </label>
        {error && error.error !== "auth_required" && (
          <p class="login-error" role="alert" data-testid="login-error">
            <Icon name="warning" />
            {loginMessage(error)}
          </p>
        )}
        <button
          type="submit"
          class="button primary"
          disabled={busy || username === "" || password === ""}
        >
          {busy ? t("login_busy") : t("login_submit")}
        </button>
      </form>
    </main>
  );
}

export function Blocked({ session }: { session: SessionController }) {
  const problems = session.problems.value;
  return (
    <main class="login-screen" data-testid="blocked" aria-labelledby="blocked-title">
      <div class="login-card">
        <p class="brand">{t("app_name")}</p>
        <h1 id="blocked-title">{t("blocked_title")}</h1>
        <p>{t("blocked_text")}</p>
        <pre class="login-code">{"AUTH_USERNAME=…\nAUTH_PASSWORD=…"}</pre>
        <p class="muted">{t("blocked_secrets")}</p>
        {problems.length > 0 && (
          <div class="card error" role="alert">
            <Icon name="warning" />
            <div>
              <p>
                <strong>{t("blocked_problems")}</strong>
              </p>
              <ul>
                {problems.map((p) => (
                  <li key={p}>{code("warning", p)}</li>
                ))}
              </ul>
            </div>
          </div>
        )}
        <button type="button" class="button" onClick={() => void session.check()}>
          {t("blocked_check")}
        </button>
      </div>
    </main>
  );
}

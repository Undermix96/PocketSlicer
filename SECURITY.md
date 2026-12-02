# Security

This document states honestly what PocketSlicer protects and what it does not. Decisions: D14
(repo checks), D16 (configuration), D21 (first public release), D52 (login), D53 (HTTP and HTTPS),
D54 (audits), D55 (request hardening).

## Current security posture

PocketSlicer has a **single-user login** but has **not had its security audit rounds yet** (D54).
Keep it on your home network or behind a VPN (for example WireGuard or Tailscale), never publish
its port on the internet, and bind it to a LAN or VPN address (see `compose.example.yaml`).

### Login (D52)

- One user, set with `AUTH_USERNAME` and `AUTH_PASSWORD` (or `AUTH_USERNAME_FILE` and
  `AUTH_PASSWORD_FILE` for Docker secrets) when the container is created. Without them the app does
  not open: the page only explains what to set. The password is changed the same way, and
  recreating the container logs everyone out.
- Every API call except the healthcheck and the login itself needs a session. Sessions are random
  tokens kept in memory for 30 days; the cookie is `HttpOnly` and `SameSite=Strict`, and `Secure`
  when the request came over HTTPS (also through a proxy sending `X-Forwarded-Proto`).
- Username and password are compared in constant time. After five wrong attempts in a row the login
  is locked for 30 s, doubling with each further failure up to 15 minutes.
- Logs record only login outcomes, never the username or the password. The password is never
  returned by the API.

### Transport (D53)

- Use HTTPS through a reverse proxy. Over plain `http://` the login screen warns that the password
  and the session travel unencrypted: anyone who can read your network traffic can take over the
  session. The app serves no TLS of its own.
- The proxy must pass the original host on: either the `Host` header (nginx:
  `proxy_set_header Host $host;`) or `X-Forwarded-Host`. Otherwise every change is refused as
  coming from another site (`cross_origin`), most visibly over plain HTTP, where browsers send no
  Fetch Metadata. `ALLOWED_HOSTS` is checked against the same host.

### Requests and content (D55)

- Writes (`POST`, `PUT`, `PATCH`, `DELETE`) sent by a browser from another site or origin are
  refused (Fetch Metadata, then the `Origin` header).
- Optional `ALLOWED_HOSTS` limits the host names the app answers to.
- Every answer carries a strict Content Security Policy (no inline scripts or styles, no framing),
  `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer` and `X-Frame-Options: DENY`.
- Limits: upload size, number of files, queued jobs and slicing time (`.env`); request bodies
  (1 MiB of JSON); setting values (16384 characters, 500 per job); job data on disk
  (`MAX_DATA_MB`); 3MF uploads (10000 entries, 512 MiB unpacked).
- The installed app's service worker caches only the files of its own release and never the API.

### Other protections

- Runs as a non-root user (uid 10001). `compose.example.yaml` adds a read-only root filesystem,
  no Linux capabilities and `no-new-privileges`.
- Calls PrusaSlicer only as a separate process with sanitized file names, using one generated
  config file per job. Presets must exist in a bundle in the profiles folder.
- Never passes post-processing scripts or print host settings from a bundle to the engine, never
  returns them through the API and never logs preset names or values (D23).
- Checks every changed setting against a schema generated from the PrusaSlicer source before
  slicing (type, allowed values, limits), because the engine silently replaces some invalid values
  (D24).
- Never returns the Moonraker API key through the API. Keep it in `.env` or a Docker secret
  (`MOONRAKER_API_KEY_FILE`), never in the image.
- Logs only counts, outcomes and error types, never file names or model content.
- Deletes models and G-code after `RETENTION_HOURS` (24 by default).
- Has no trackers and loads no external resources.

### Accepted risks

- **Custom G-code is free text.** The logged-in user can change what is sent to the printer
  (start G-code, substitutions), as with any slicer. The single user is trusted.
- **Global login lock.** The lock after wrong passwords is shared by all clients (behind a proxy
  they all have one address), so someone on your network who keeps sending wrong passwords can keep
  you locked out. They cannot log in that way.
- **No rate limits per client** beyond the login lock and the limits above.
- **Plain HTTP** (see Transport).

## Supply chain

- Images are built only by the manually triggered GitHub Actions workflow (D7) and published on
  GHCR. Each release lists the image digests and attaches the full source of the engine (D8).
- Secret scanning (gitleaks) runs before every commit and in CI; Dependabot updates base images and
  actions weekly (D14).

## Reporting a vulnerability

Please use the "Report a vulnerability" button in this repository's "Security" tab (GitHub private
vulnerability reporting, enabled on 2026-11-30): only the maintainer sees the report. Do not
describe security problems in public issues.

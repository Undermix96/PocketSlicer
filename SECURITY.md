# Security

This document states honestly what PocketSlicer protects and what it does not. Decisions: D10
(no authentication yet), D14 (repo checks), D16 (configuration), D21 (first public release).

## Current security posture (prototype)

**There is no login.** Anyone who can reach the web page can upload models, slice them, download
G-code and **start prints on your printer**. Run PocketSlicer only on your home network or behind
a VPN (for example WireGuard or Tailscale). Never publish its port on the internet, and bind it to
a LAN or VPN address (see `compose.example.yaml`). Authentication is planned for a later phase.

What the app does:

- Runs as a non-root user (uid 10001). `compose.example.yaml` adds a read-only root filesystem,
  no Linux capabilities and `no-new-privileges`.
- Calls PrusaSlicer only as a separate process with sanitized file names, using one generated
  config file per job. Presets must exist in a bundle in the profiles folder.
- Never passes post-processing scripts or print host settings from a bundle to the engine, never
  returns them through the API and never logs preset names or values (D23).
- Checks every changed setting against a schema generated from the PrusaSlicer source before
  slicing (type, allowed values, limits), because the engine silently replaces some invalid values
  (D24). Text settings such as custom G-code stay free text: anyone who can open the page can
  change what is sent to the printer, as with any slicer.
- Limits upload size, number of files, queued jobs and slicing time (settings in `.env`).
- Never returns the Moonraker API key through the API. Keep it in `.env` or a Docker secret
  (`MOONRAKER_API_KEY_FILE`), never in the image.
- Logs only counts, outcomes and error types, never file names or model content.
- Deletes models and G-code after `RETENTION_HOURS` (24 by default).
- Has no trackers and loads no external resources.

What it does not do yet:

- No authentication, no HTTPS of its own (put it behind a reverse proxy with TLS if you need it),
  no CSRF protection, no rate limiting beyond the limits above.

## Supply chain

- Images are built only by the manually triggered GitHub Actions workflow (D7) and published on
  GHCR. Each release lists the image digests and attaches the full source of the engine (D8).
- Secret scanning (gitleaks) runs before every commit and in CI; Dependabot updates base images and
  actions weekly (D14).

## Reporting a vulnerability

Please use the "Report a vulnerability" button in this repository's "Security" tab (GitHub private
vulnerability reporting, enabled on 2026-11-30): only the maintainer sees the report. Do not
describe security problems in public issues.

# V4.9.2 — simpler local configuration
This APK-only navigation change uses the existing V4.9.1 gateway unchanged.
The original authenticated ChatGPT connection now advertises all 30 tools.
Discovery is not permission to execute.

- Dashboard: session status, Start an authorized session, Stop & disarm all
  sessions, Connection setup, Diagnostics, Settings.
- Connection setup: authenticated support check, API-key and OAuth alternatives,
  gateway identity and upgrade only when needed. No key rotation or upgrade is
  needed just to use a healthy existing V4.9.1 deployment.
- Authorized session: select the connected authentication method explicitly,
  duration and existing tool preferences. Android is opt-in, with the same
  supported-app selection, accessibility settings, native-read-only preference
  and local arm confirmation. Use Open selected app locally, then approve
  individual native requests on-device. Local session defaults remain disarmed.
- Settings: existing tool allowlist/read-only controls, proof/tunnel controls,
  network, server security, command-approval CLI and backup.
- No worker, D1, credentials, gateway policy, command dispatch, authorization
  rule, Android service, Java/Python protocol or storage changes. No paid plan.
- Install over V4.9.1 only with the same signing certificate; do not uninstall
  for a signature mismatch. Verify the physical-device UI, leased execution
  and disarmed behavior separately from host/build checks.

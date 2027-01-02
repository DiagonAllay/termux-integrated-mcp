# V4.9.1 — stable authenticated catalog

- Both the existing API-key /mcp-key and OAuth /mcp endpoints advertise the
  same 30 schemas regardless of arm state or selected auth mode. Credentials
  remain required; an owner-disabled gateway still returns an empty list.
- Discovery does not start or extend a lease, select an app, grant permissions,
  queue any job, expose device data, or bypass local review. All execution,
  claim, result, selected-app, per-call Android approval, read-only, expiry,
  revocation and disarm checks are unchanged. mobile_ping retains its existing
  harmless proof behavior, which requires a listening phone.
- The existing gateway management status version is now 3, so the protected
  APK upgrade flow recognizes version 2 (V4.9) as requiring an update. The
  Worker and D1 remain the existing resources; the migration is additive and
  idempotent. OAuth, API keys, endpoint URLs and temporary tunnel are preserved.
- API key rotation verifies the complete known catalog or the legacy/disabled
  listing. It rejects duplicate, partial extended and unexpected tool names.
- Install the same-signature APK in place. Stop the proof listener, temporary
  tunnel and cloud arm. Dashboard > Cloudflare tools > Check cloud tool support.
  If upgrade required, use Upgrade existing gateway and enter an appropriate
  short-lived Cloudflare management token in the protected dialog. Verify V4.9.1
  ready and revoke the management token afterward. No paid service is needed;
  existing free-tier limits still apply.
- Leave cloud tools disarmed while refreshing the MCP catalog in ChatGPT.
  If the private plugin UI lacks refresh, inspect underlying workspace app
  settings; only if necessary create a separate private registration using
  the same endpoint and existing key. Do not publish the mobile-control app
  workspace-wide just to refresh. Verify 30 tool names in a new chat.
- To test, choose a non-sensitive app on the phone, enable accessibility, leave
  native read-only on, arm Android + the matching auth mode, and open the
  selected app. Request android_read_screen and approve on the phone. Stop
  after the test. Live Android/ChatGPT validation is separate from host tests.

# Termux MCA V4.9.4 — Recover existing gateway

This release retains the production V4.9.1 Worker implementation, 30-tool
catalog, API-key and OAuth endpoints, V4.9.3 Android app scopes and all local
lease/approval controls. It adds a local, owner-confirmed lost-profile
recovery workflow. No new Worker, database, tunnel, or paid service is created.
The existing production Worker is temporarily replaced by a fail-closed
maintenance deployment and restored with freshly generated device and OAuth
credentials. The API-key row (hash, revision and expiry) is preserved exactly.

## On the owner's phone

1. Install as an update over V4.9.3 using the V4.9.3 owner signing certificate.
   Keep the app data and Python installed. Back up important Termux files first.
2. Stop all cloud and temporary tunnel sessions locally.
3. MCP > Connection setup > Gateway & connection profile > Recover existing
   gateway. This control is for a missing local profile, not normal upgrades.
4. Enter the precise existing Worker HTTPS URL (base or /mcp-key), the matching
   Cloudflare account ID and a fresh, account-scoped management token. Use
   Workers Scripts edit and D1 edit; the token must permit reading the account
   subdomain, the exact Worker settings and the existing database/query.
   Never paste these credentials into chat. The app does not store the token.
5. Read the impact notice and select Recover / resume. Do not cancel or start
   another operation during the process. The existing endpoint is temporarily
   unavailable. No new resources are created. If interrupted, leave app data
   intact and repeat the same recovery with the same account and Worker and
   valid management token. A private, durable checkpoint reuses the same fresh
   credentials and distinguishes the maintenance, reset and deployed states.
6. Check cloud tool support. Expect a verified, disarmed 30-tool catalog.
   Check API key status. The existing key is usable if it remains active and
   the ChatGPT connection still holds the key. If expired or lost, rotate it
   in the app, then reconnect ChatGPT using the same /mcp-key URL and new key.
7. OAuth is still supported, but older OAuth access/refresh grants, codes and
   pairing secret are invalidated. Any OAuth connection must be reauthorized
   with the fresh client secret and pairing code.
8. Only after verifying the gateway, arm a bounded read-only session, perform
   mobile_ping and a non-sensitive screen read with local approval, then stop
   and disarm. Revoke the temporary Cloudflare management token when finished.

## Safety and limits

Require a missing local profile (never overwrite an extant file), explicit
confirmation, exact account workers.dev subdomain, exact existing Worker name,
D1 UUID, four expected bindings, public proof marker, unique marker/pair/policy/
key rows and expected schema. Refuse conflicting state, unsupported schemas or
extra bindings. Fresh secret staging occurs before deployment. Maintenance
rejects all MCP/OAuth traffic; only the new device key can access recovery
status/reset. Reset is one guarded D1 batch: invalidate OAuth generations,
requests, codes, tokens, probe jobs and extended leases/jobs; replace the pair
hash, preserve all owner policy limits and API-key record. Verify committed
state and regular authenticated endpoints before promoting the staged profile.
Do not automatically retry writes after uncertain responses. Resume manually
from the verified checkpoint. Concurrent independent gateway administration
is unsupported during recovery. Cloudflare deployment propagation may take
time; if verification fails, leave the checkpoint intact; do not create a
new Worker or delete data. After a failure during maintenance, the existing
endpoint may remain unavailable until recovery resumes successfully.

The settings export remains non-secret; this release does not add export of
plaintext gateway secrets. The recovery checkpoint is not an external backup.
No arbitrary remote tool execution or additional Android permissions are added.
Physical device/cloud acceptance remains required; tests use local mocks and
SQLite, not live Cloudflare mutations.

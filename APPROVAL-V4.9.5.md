# V4.9.5 — local command visibility and manual lease extension

Baseline: installed V4.9.4, integration c3c361974ce20d8eb9304e813088694768e8de39.
The real phone reported a pending command (local ID 28e3a718fcea5df760919ff6292b04d1).
The approval page in that revision had static instructions; it did not read the
queue. Its default CLI also inherited MCA_STATE_DIR, which could select a
different state tree. The old request is no longer accessible through the
disarmed gateway. Its on-device record has not been inspected and the precise
cause of the owner's original empty terminal list is not established.

## Command review

- Start a local API-key or OAuth session with command request and result
  tools permitted; no new plugin or key.
- Open Dashboard > Local command approval. The page refreshes the actual
  cloud queue while visible (approximately every four seconds, subject to
  helper availability). It shows live pending IDs, time remaining and recent
  local states, but not argv/reasons/output; these stay in the terminal.
- Choose Copy review command & open terminal. Paste the command. Inspect the
  exact argv, reason, timeout, project location and permissions. Type the
  exact APPROVE confirmation yourself to run once. To reject, choose the
  corresponding button and paste the reject command. The UI copies only,
  never executes. The copied command uses the same explicit state directory
  and Python helper as the cloud relay, regardless of terminal configuration.
- Check results through the existing result tool while the matching lease
  remains live. Expired and previous-lease work cannot execute. A request
  itself retains its existing 300-second approval deadline.

## Extend session

The owner requested unlimited *repeated local extensions*, not automatic or
unattended renewal. An active session can be refreshed to five minutes from
now using Extend active session > Extend locally (Dashboard or command page).
The authentication mode, exact session identity, allowed tools, native scope
and policy revisions do not change. Each extension requires local confirmation.
No remote MCP operation can extend or approve a session. A stopped, expired
or revoked session cannot be revived by extension. The original per-request
300-second deadline remains, and a new arm never inherits old approvals.

First install the V4.9.5 APK over V4.9.4 using the same owner signing certificate.
Stop active sessions, then use Connection setup > Upgrade existing gateway
with an account-scoped Workers Scripts Edit and D1 Edit token to enable the
new device-only route. The existing API key, OAuth credentials, Worker, D1,
30-tool catalog and security policies remain; no new billed resources.
The queue UI works before the upgrade; extension reports upgrade required
against the old Worker. No secret or admin token is stored by the UI.

Verification: isolated helper/interactive pseudoterminal tests and real SQLite
Worker tests exercise queue persistence, rejection, exact approval, result,
expiry, separate tunnel, repeated renewal, revoked/expired leases, unchanged
scope and interrupted local stop. Live device acceptance remains pending.

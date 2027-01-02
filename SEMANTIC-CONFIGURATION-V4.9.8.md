# V4.9.8 — bounded configuration refinement

Baseline: V4.9.7 integration revision 6ee3d16bcbb1eda9cc760a68a1cd712ea6fc05ac.

One authoritative configuration definition per setting, shared relationships, and task-specific derived views remain. No separate preferences store, new knowledge stage or new service.

* Native UI writes include the existing fresh, one-use screen snapshot (60 seconds); reads and screenshots do not require that snapshot. A time-valid snapshot hint does not prove the foreground app or screen still matches.
* Harmless phone proof does not require the extended relay. Extended execution still requires its authenticated relay and local lease.
* API key and device-authenticated gateway policy reads do not depend on an unused or matching OAuth pairing code. The read-only policy observation uses the existing management status route; existing pairing checks for mutations are unchanged.
* Readiness checks select sources from the objective's dependency chain, retain unaffected observations while the page remains live, and distinguish unknown evidence, required controls and conditional maintenance. A network failure alone is not evidence that recovery or upgrade is required.
* A fixed status header on every dashboard route and the pairing, temporary tunnel and credential-test activities stays outside the scrollable body. It reports page-relevant state without displaying credentials. Claiming a lease is distinct from proving a tool call.
* Optional executable presence is a local availability hint, not proof of Android permissions or successful execution.

Exactly 30 existing tools, API key/OAuth endpoints, gateway Worker and D1, command approval/direct opt-in and local lease boundaries remain. No gateway redeployment or credential rotation required. The source-level/fake-device tests do not certify a physical Android session, client catalog refresh or actual tool execution. Confirm those after installing the signed update.

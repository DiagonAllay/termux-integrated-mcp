# Verification checkpoint — 2026-12-31

| Check | Result |
|---|---|
| Existing V3 R1 full tools tests | 15/15 passed on host |
| V1 core stdio and protocol tests | 7/7 passed on host |
| New integrated supervisor test and tunnel parser | 3/3 passed on host (fake tunnel, real local HTTP, exact public health logic mocked) |
| OAuth unauthenticated rejection, Origin rejection, exact callback/issuer, PKCE exchange, replay rejection | Passed in local integration test |
| 21-tool discovery, disarmed denial, owner arm/disarm, stop and lease removal | Passed in local integration test |
| Upstream source anchors | Applied against individually retrieved official v0.118.3 Java and manifest files; checked Git blob hashes |
| New Java sources | ECJ source/target Java 8 against SDK 34 extension 12 compiled; three non-blocking API deprecation warnings |
| Complete Android build, app signature, Android PackageManager install | CI workflow prepared; full build and phone test not yet run at this source checkpoint |
| Real Cloudflare tunnel / ChatGPT connector | NOT RUN; host tests use simulated executable. Actual APK now requires a public HTTPS metadata + unauthenticated 401 check before displaying ready, and displays authenticated initialize/list/probe counters. |
| Actual phone migration and restore | NOT RUN; original install remains untouched |
| Remote native official mobile/desktop plugin availability | Not independently confirmed |

No claims of complete APK delivery, compatibility with all Termux builds,
security audit, or live ChatGPT connection. The source is an initial prototype
for controlled owner testing, not a production remote-control service.
Use only after normal Android and security qualification. Current transport is
temporary and requires deliberate ChatGPT-side plugin registration.

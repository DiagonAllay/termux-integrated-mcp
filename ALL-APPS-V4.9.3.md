# V4.9.3 — optional all-supported-app scope
This release adds a locally selected Android scope in the V4.9.2 unified
session dashboard. It leaves the V4.9.1 Worker, D1, existing API key, OAuth,
catalog (30 tools), temporary tunnel and protocol unchanged. No paid service.

- Start an authorized session > Include Android interaction > All supported apps.
  Leave the switch off to select one app as before. The wider scope is neither
  default nor stored in preferences. A local confirmation explicitly names
  the chosen scope and mode. Android Accessibility remains opt-in.
- Only one eligible foreground user-installed launcher app may be read or
  acted upon at a time. Existing package exclusions (system apps, MCA itself,
  permission managers), lock, interactive state, network, lease, read-only,
  bounded screen tree, password fields, secure window screenshot restrictions
  and per-operation local approval remain. Android cannot identify all possible
  confidential content; approve only the screen you intend to share.
- Switch apps on the phone without disarming. A screen read gives the actual
  package and a one-use, short-lived snapshot tied to that package, window and
  contents. The exact package/digest is checked again after approval and during
  screenshot capture. A snapshot from one app can never authorize an action on
  another app. The service collects no event text and cannot open arbitrary
  apps remotely; opening/switching is local. Home/Back may leave eligible scope.
- Use read-only initially; turn it off locally only for a bounded write trial.
  The global read-only setting overrides the native read-only switch. Stop &
  disarm ends access; no automatic re-arm.
- Physical device validation: arm all-supported apps on a harmless first app,
  approve screen read and verify package; switch to a second harmless app
  without rearming, attempt an action with first snapshot (must reject), read
  and approve second app. Test denied system screen, password field, lock,
  approval rejected, lease expiry and stop. Confirm screenshot on Android 14+.
  Test one harmless action with fresh snapshot only when locally allowed.
- Install over V4.9.1/V4.9.2 only with the existing signer. Back up Termux files
  first, never uninstall to work around a signature mismatch.

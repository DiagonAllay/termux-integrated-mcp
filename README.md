# Termux Integrated MCP V4 — source integration checkpoint

This repository is a build overlay for the upstream open-source Termux
app at tag `v0.118.3`, retaining its real terminal and package name
`com.termux`. The original app and project files are not modified by this archive.
Do not uninstall your working Termux until a signed replacement is verified and
your data and packages have been backed up and restoration has been checked.

## What is implemented

- A non-exported Android control activity available from the original Terminal
  context menu as **Termux MCP**, plus a non-exported foreground service and
  notification stop action.
- The existing Termux MCP 0.3.0 R1 engine (21 tools). It is bundled in the
  app as Python assets, extracted to private app files. No separate adapter APK
  or external RUN_COMMAND permission is needed in the proposed fork.
- A user-initiated one-button dependency setup using the configured Termux
  package repositories, then authenticated development tunnel start. Python and
  cloudflared still need to be installed from a working compatible package
  repository after the initial Termux bootstrap; they are not embedded binaries.
- Owner-only subprocess stdin controls. Stop, disarm, a five-minute local arm
  lease and explicit local interactive command approval. Fresh process starts
  disarmed, with new random OAuth credentials and one-time pairing code. No
  model API key, ChatGPT sign-in inside the fork, API inference or paid fallback.
- Bounded loopback-only JSON Streamable HTTP, OAuth authorization server and
  protected-resource metadata, PKCE and exact callback binding. The current
  source uses the documented stable ChatGPT callback and RFC9207 issuer on
  successful redirects. Invalid requests return local errors, not arbitrary
  redirects. The local API is not opened separately on the LAN.
- The tunnel is an accountless Cloudflare Quick Tunnel for development only,
  with a temporary HTTPS URL. Do not use for production or unattended permanent
  control. Each restart generates a different URL and credentials; ChatGPT
  plugin setup must be repeated if they change. The app cannot self-register a
  plugin in the user's private ChatGPT workspace. Live tunnel, OAuth and ChatGPT
  product surface availability are not verified. No claim of unlimited included
  model usage or no future service charges is made; this source does not call
  a metered inference API. The free transport may be unavailable or rate limited.
- Termux API tools require the applicable installed/runtime Android API
  components; an APK signing-key change also affects shared-UID Termux plugins.
  This source does not provide root, screen taps, arbitrary app access or ADB.

## Build on a suitable Android build host

1. Obtain official source: https://github.com/termux/termux-app/tree/v0.118.3
   Use a clean checkout. The overlay checks Git blob hashes for both modified
   upstream Java/manifest files before applying changes.
2. Follow upstream Android build setup. This version specifies compile SDK 30
   and NDK 22.1.7171670. Build dependencies, Gradle and official Termux
   bootstraps must be available. The supplied build driver requests ABI splits and verifies the ARM64
   release APK. Upstream Termux code and corresponding source are governed by
   its LICENSE.md and component licenses.
3. Use a new **private** Android signing keystore. Do not use the publicly
   available upstream development key. Keep the private key and credentials
   securely backed up; do not upload them with this project.
4. Set ANDROID_HOME, ANDROID_BUILD_TOOLS, KEYSTORE, KEY_ALIAS,
   KEYSTORE_PASSWORD and KEY_PASSWORD locally; run:

   ```bash
   bash build-release.sh /path/to/clean/termux-app
   ```

   The script applies the overlay and builds, aligns, signs and verifies a
   release APK. This full build command has **not yet run successfully** in
   the current workspace because the upstream checkout and required native
   Android toolchain are unavailable. Use a new clean checkout after an
   interrupted overlay; it intentionally refuses modified sources.

## Public GitHub Actions build

The pinned workflow uses the standard Ubuntu runner, refuses to run on a
private repository, and compiles the exact upstream commit
`5b657c6adf4304e5198951ce815fe0205dcac29c`. It runs host tests and verifies
the APK package, ABI, native ELF headers, non-exported service/activity and
bundled assets. Only one unsigned ARM64 artifact is retained for one day.
The runner does not sign with the upstream public debug key. Download the
artifact and use `sign-release.sh` on a private trusted host; retain the
private signing key securely for upgrades. Standard public runner compute is
free; artifact storage limits may still apply to the account.

## V4.2 navigation update

The terminal has a visible MCP button above its drawer. The status screen
contains no connection credentials and permits screenshots; use **Show private
connection details** for credentials in a screenshot-protected dialog. Copy
buttons mark clipboard contents sensitive. The update increments Android
versionCode to 1003. Installation over V4.1 is intended using the same signing
certificate and package, without clearing Termux data. Device verification is
still required.

## V4.3 device feedback update

The V4.2 phone recording confirmed the control screen opens but its inherited
text color is unreadable against the black background. V4.3 uses explicit
high-contrast colors, including disabled buttons, and disables Android forced
dark conversion on this screen. It keeps the MCP button, same package and
signing identity, and increments Android versionCode to 1004. Startup messages
distinguish dependency setup, adapter extraction, Python launch, tunnel startup,
public verification and unexpected process exits. Status messages use fixed
stages and numeric exit codes, not raw package, tunnel or OAuth logs.
No authentication or tool permissions are changed. The real device connection
remains to be qualified.

## V4.4 scoped encrypted DNS fallback

V4.3 device diagnostics twice verified the local metadata and unauthenticated
401 challenge and registered the Cloudflare QUIC/HTTP2 transport, but reported
Android DNS resolution failure for the public endpoint. V4.4 uses Android's
normal HTTPS path first; only a resolver error enables a bounded DNS-over-HTTPS
lookup for the exact allocated Quick Tunnel hostname. Google and Cloudflare
public resolvers are tried over TLS using published bootstrap IPs. Public
addresses are validated, HTTPS retains the original hostname, SNI and platform
certificate validation, and both exact metadata and 401 checks remain
required. No global DNS setting is changed. No tokens, pairing credentials or
user data are sent to the DNS service. Status shows the actual failure stage.
The fallback only affects the adapter's verification; the browser and ChatGPT
must separately be able to resolve and access the actual tunnel. Live Android
DNS fallback, transport and ChatGPT pairing remain unverified.

## Phone qualification (after a real signed APK is available)

1. Verify APK manifest/package, signature, ABI and build provenance. Retain
   current installation until local backup and restoration procedure checked.
   Uninstalling official Termux erases its private files and packages. Signing
   keys differ, so an in-place upgrade is not presumed possible. An installed
   Termux add-on sharing Termux UID/identity can also prevent installation or
   require compatible signing. Do not remove add-ons without backing up data.
2. Install the replacement, finish normal Termux bootstrap; test terminal,
   package manager and file access. Restore appropriate personal files only
   through a reviewed process. Do not blindly restore stale credentials,
   leases, processes or old runtime directories.
3. Tap the visible MCP button at the top of the terminal (or long press in the terminal and select Termux MCP). Install/update packages or
   start the remote endpoint. Verify cloudflared version is at least 2026.10.2.
   Actual Android integration, including package provisioning, is pending.
4. Register the displayed MCP URL in the supported ChatGPT web workspace
   plugin setup, using predefined OAuth client details and the pairing
   code. Never share the code, client secret or tokens in this chat.
   Authenticate and inspect the detected tools while disarmed. First test
   `mobile_ping` and `termux_capabilities` only. Verify denial of unauthorized
   and disarmed requests, then arm locally for a specific bounded action.
5. Verify safe cancellation, token rejection, tunnel shutdown, lease expiry,
   app background lifecycle, and the connection from the official client.
   Re-register only with the new URL when the temporary endpoint changes.

Command review from the local terminal:

```bash
export MCA_STATE_DIR="$HOME/.mca-integrated-v4"
python "$HOME/../mca-integrated-v4/mca_full.py" pending
python "$HOME/../mca-integrated-v4/mca_full.py" approve REQUEST_ID
```

The latter requires exact visible review and interactive local confirmation.
Remote clients cannot approve their own command requests. A locally approved
general command runs with the normal Termux account's permissions; it is not
a security sandbox.

## Source licenses and provenance

The upstream project is Termux, https://github.com/termux/termux-app/tree/v0.118.3.
The overlay is intended to be built in compliance with the upstream GPLv3 and
applicable component licenses. The attached source integration does not include
the entire upstream source or its third-party binaries. The build uses that
exact upstream source plus these supplied modifications. Preserve upstream
notices and supply corresponding source under the applicable licenses if
distributing a binary. This repository contains the integration source only; never commit secrets or personal data.

Protocol and tool implementation came from the user's Termux-MCP-V3 R1.
See VERIFICATION.md for the precise evidence and limitations.

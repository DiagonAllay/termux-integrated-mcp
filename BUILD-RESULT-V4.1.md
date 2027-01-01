# V4.1 ARM64 build evidence — 2026-12-31

## Build provenance

- Upstream: termux/termux-app v0.118.3, commit `5b657c6adf4304e5198951ce815fe0205dcac29c`
- Integration source: `e15212780d0acd1deee679e2ed50a79d37a298c0`
- GitHub Actions [run 52976549336](https://github.com/DiagonAllay/termux-integrated-mcp/actions/runs/52976549336): completed/success on standard public Ubuntu runner.
- Original run failed because sdkmanager was not on PATH. Explicit discovery of the runner's installed SDK fixed the problem.
- Host tests: 15 full tests, 7 protocol tests, 3 integrated supervisor tests = 25 passed.
- CI artifact SHA-256 verified after download: `a65c02fca8043775448b1204db5903b8d6101ef4fd4df9cdb977e0f227a31916`. Archive contained unsigned ARM64 APK, build evidence and checksum.
- Unsigned APK checksum matched the CI manifest.
- Signed on private build host with dedicated RSA-3072 key, not upstream publicly known development key. No private signing credentials committed.
- Signed APK: Termux-Integrated-V4.1-arm64.apk, 31,329,107 bytes.
- SHA-256: `83eb9e984aafb5fc03e113ea7c1e8b130f0b3896e102566873d242c72bf6240e`
- Signing certificate SHA-256: `1466ab523bf202b5c480d01af7ff40cc5066b25f8f72fc68d4bce415bf6aba51`
- APK Signature Scheme v2 and v3 verified; one signer, ZIP alignment verified.
- Package `com.termux`, version `0.118.3-mca.4.1`, versionCode 1002, min API 24, target API 28, ABI `arm64-v8a`.
- Native AArch64 Termux bootstrap and terminal libraries, DEX descriptors for TermuxActivity, McaActivity, McaService, nonexported MCP activity and service, and exact four bundled Python sources independently verified.

## Not yet verified

Actual Android installation/bootstrap/migration, optional Termux API add-on interoperability, real Cloudflare public transport from the phone, ChatGPT workspace registration/OAuth and authenticated tool calls. The supervisor's public HTTPS/unauthenticated 401 check is implemented and host-tested with mock responses, not a substitute for a real phone test. Quick Tunnel URL and OAuth credentials rotate on restart, so repeat registration may be needed. No API inference charges are incurred by the adapter's implementation; actual ChatGPT plan limits/workspace restrictions and repository storage limits still apply.

**Do not uninstall the existing Termux before a verified owner backup and a reviewed migration plan.** The private signing key must be retained securely for subsequent upgrades.

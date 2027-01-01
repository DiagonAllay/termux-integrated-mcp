# V4.2 build result — 2026-12-31

- Upstream Termux commit: `5b657c6adf4304e5198951ce815fe0205dcac29c`.
- Integration source commit: `dfbde1b9b0fbb2f97dd584668aeaa8a4f47a0efb`.
- Standard public GitHub Actions run: https://github.com/DiagonAllay/termux-integrated-mcp/actions/runs/52982031864 — success.
- Host tests: 15 full, 7 protocol, 3 integrated; all passed in CI.
- Artifact ZIP SHA-256: `4e4137e5152156647d4b17f1c572723fa96f75dc834c45974b69f029eb5b014f` (verified before extraction). Embedded APK checksum also verified.
- Signed ARM64 APK: `Termux-Integrated-V4.2-arm64.apk`, 31,329,107 bytes, SHA-256 `e1494a5f96b4d231ea2d2e8968192c39c3bb0133f6d024c0b06f2f28b9c53e00`.
- Package `com.termux`, versionCode 1003, versionName 0.118.3-mca.4.2. APK signature v2 and v3 verified; signing certificate matches V4.1 (SHA-256 `1466ab523bf202b5c480d01af7ff40cc5066b25f8f72fc68d4bce415bf6aba51`). Alignment, archive CRCs, exact bundled Python sources, AArch64 ELF headers, non-exported Android components, and resource-table-resolved Terminal layout containing the MCP navigation button verified.
- Change: visible terminal MCP navigation and a screenshot-safe status screen with private connection credentials isolated in a protected dialog. Existing engine and 21-tool catalog unchanged.
- Device status: V4.1 log shows the control activity view drew; exact cause of the user's inability to show the controls is not established. V4.2 phone installation, navigation, public tunnel and actual ChatGPT OAuth/discovery/tool invocation remain unverified. Do not uninstall V4.1 to update; investigate any signature/install rejection first.
- No model API key or paid CI fallback was used. The temporary development tunnel is not a permanent or pre-registered ChatGPT connection.

# V4.5 signed update — 2027-01-01

- Integration commit db0c167f4681786fce4e95448cc950f2e9bf3aee; pinned upstream 5b657c6adf4304e5198951ce815fe0205dcac29c; [public CI run 53110060425](https://github.com/DiagonAllay/termux-integrated-mcp/actions/runs/53110060425) succeeded.
- Existing 31 host tests, five private configuration/renewal/recovery client tests, SQLite-backed Worker OAuth and pairing regression suite, and local Android Java compilation passed.
- Artifact archive SHA-256 41ac6a63a34fc74d75fda502177716f0e5ebac69bcb4dd1ea424a4aefb5627b7 verified; unsigned APK digest, package, ARM64 native terminal, nonexported components, exact bundled Python and Worker code, signed archive CRC, alignment and v2/v3 signature verified.
- Signed Termux-Integrated-V4.5-arm64.apk: 31,349,811 bytes, SHA-256 8cfed3f9ec45139f1c7fe78bbc67fd0fd36357e40038bc296f6c3e83f7bd628f; com.termux, version 0.118.3-mca.4.5 / 1006, same V4.4 signing certificate SHA-256 1466ab523bf202b5c480d01af7ff40cc5066b25f8f72fc68d4bce415bf6aba51.
- Live existing Worker upgrade, Android in-place install, actual gateway pairing and ChatGPT OAuth/MCP round trip remain unverified. No new cloud resources or production remote tools enabled by the build.

# V4.9.7 — Unified configuration knowledge

Base: V4.9.6 integration revision c7946e397d196b25ba21e42527db16d5c7fcfe28.
This is a dashboard/observation change, not a new authorization engine.

## Owner experience

- Dashboard keeps start, extend, stop, local command approval and diagnostics.
- Configuration groups the existing connection, permissions, connectivity,
  security and maintenance controls. Redundant editable controls are replaced
  by links to the canonical control (duration, retry, pairing renewal, upgrade).
- Settings and relationships: view the same configuration definitions by topic
  or all settings. Related control links are deduplicated.
- Configuration guide: choose one of 13 objectives. Traverse its dependencies
  into a unique ordered chain, with the selected/active API-key or OAuth branch.
  The list distinguishes satisfied observations, actions needed, unverified
  evidence, and informational settings. It never starts or arms a service.
- The guide's explicit Check gateway readiness action uses the existing local,
  cloud_status, inspect and key_status helper operations. These are serialized
  and only issued with active services stopped. No rotation or remote policy
  mutation. Observations are in-memory, redacted and age out after 90 seconds;
  key/code expiry is checked individually. Revisit the guide and check again
  after making changes. No new credentials or configuration values are stored.
- Live grants are read-only snapshots of the exact local session after the
  gateway acknowledges it, not the preference switches. A starting or
  stopping service is not labeled as an active authorization. Existing
  direct/manual boundaries, Android per-action approvals, time limits, repeated
  local extension and protected credential dialogs are unchanged.

## Unified concept

McaConfiguration contains stable concept identities, semantic topic mappings,
source/authority labels, and dependency links. Tool identities come directly
from the existing 21-tool preference registry and 9-tool native registry.
McaSettings, gateway D1 policy, protected profile, and actual runtime state
remain authoritative for values. The graph defines neither credentials nor
new execution permissions; its guide is advisory and cannot grant access.

The 30-tool bundled catalog is distinct from observed client discovery.
Authenticated extended-relay support does not prove that a given ChatGPT
connection discovered 30 tools. Client authentication/discovery and end-to-end
tool success still require actual client/device verification. The guide does
not show these as verified merely because settings are enabled.

## Verification

Compare all embedded .py, .mjs and .json assets with the signed V4.9.6 baseline;
they should be byte-identical. Existing 30-tool schemas, OAuth/API-key
transport, security policy, direct and manual execution, gateway recovery,
and temporary tunnel are unchanged. No gateway deployment, resource creation,
credential rotation or paid service is required for this APK.

Pure Java model tests cover shared identity, all tools, dynamic authentication
branches, dependency ordering and deduplication, read versus write Android
requirements, discovery independent of authorization, expiry/freshness,
selection versus actual grant, and unknown status. Additional dashboard tests
verify existing keys/registries, read-only guide and acknowledged lease view.
The Android build, saved-key signature and device installation are separate
acceptance checks. User-visible interaction and actual client tool invocation
must still be verified on the phone.

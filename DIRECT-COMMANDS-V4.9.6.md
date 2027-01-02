# V4.9.6 — optional direct command execution

Based on V4.9.5, integration revision 0a0b102135cc33a52d295dcdced239f7a7ef660c.
The same 30 tool names, input schemas, API-key and OAuth authentication,
existing Worker and D1, recovery, Android per-action authorization and
temporary tunnel remain. No new paid service is required.

## Owner-facing configuration

Install over V4.9.5 (same signing certificate); keep Termux data. Stop active
sessions. Open Start an authorized session. Choose the existing API key or
OAuth authentication. Enable termux_request_command and termux_command_result
in Tools & permissions, with global read-only off. Turn on Full direct command
execution, then Arm selected session. Read the explicit warning and select
Arm direct commands. Selection defaults to off and is not persisted.

The existing termux_request_command tool now has two behaviors:
- Default manual: submit a private pending request, review it in Termux and
  type exact APPROVE confirmation, as previously.
- Direct: only a locally confirmed direct cloud lease can submit a direct
  command. A receipt returns a local request ID and direct_queued state;
  termux_command_result reports running, finished, expired or interrupted.
  Submission alone is not execution or success; poll the same ID. Do not
  blindly resubmit after transport errors.

The existing Worker transport needs no change to execute this feature.
The bundled Worker contains only an updated description for the existing
command tool. A normal existing-gateway upgrade can publish that description
and, if the V4.9.5 Worker upgrade was not yet completed, session extension.
No key rotation or plugin recreation is required for direct execution.

## Safety and limitations

Arming is local, mode is bound to the exact lease and cannot be set by a tool
argument. No automatic boot start or remote arming. Manual mode, expiry,
re-arm isolation, read-only checks and timed local extensions remain.
Direct mode accepts exact argv, no implicit shell, existing 1–60 second
timeout, bounded output and one direct command at a time. The async relay
persists the request before starting the one-shot helper and checks a private
claim, unchanged local mode/lease, and command validity before launch.
Same gateway job IDs are deduplicated while records are retained.
Stop and expiry stop supervised process groups; ordinary Android background
process constraints still apply. An interrupted or lost receipt does not
prove that a command did not execute.

IMPORTANT: full direct command execution is NOT sandboxed. The trusted
connected client can execute arbitrary programs with the Termux app UID,
including access to private files, stored gateway credentials, network,
destructive changes, or subprocesses that can escape supervision. Stop
cannot undo effects already performed or guarantee termination of a program
that deliberately evades process-group supervision. Do not share access or
enable this mode for untrusted clients. Android install confirmations,
system permissions and protected native windows remain enforced by Android.
No root, privileged installation or permission bypass is introduced.

Host fixtures exercise direct process execution, same-job replay, rejection
of the wrong claim, stop/expiry, time/output limits, default manual approval,
auth-mode contract, extension, and redacted queue metadata. Android build
and device/cloud live acceptance are separate.

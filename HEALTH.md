# Core health checks and private incident recovery

## Check the launch environment

Run the following in the environment that will launch managed work.

```bash
cd "$HOME/Scripts/herdr-team"
/usr/bin/python3 -I -S -B hc_health.py
```

Exit status 0 means the default Linux Core replied to a single bounded
`server.status` request. The state fields estimate directory access from this
process without writing files. A running Core can be reachable with read-only
Core state. Availability of provider binaries, credentials, model access,
permissions to start work, and job ownership are separate checks.

| Result | Interpretation and action |
| --- | --- |
| `permission_denied` | Socket operations are restricted. Check the launch environment before trying another job. Changing lock file modes cannot fix a blocked connection. |
| `missing` or `refused` | The default endpoint is absent or has no listener. Check the intended session from a permitted host context before starting anything. |
| `timeout`, `invalid_reply`, `unavailable`, `untrusted` or `unsupported` | Stop dispatch. Verify the Linux runtime directory, socket ownership and version. Do not delete locks, restart a shared Core or create an alternate registry as a diagnostic. |
| State `read_only`, `missing` or `unavailable` | Check the mount, account and private directory modes. Team needs its repository lock. Incident recovery needs write access to the original state. |

Health checks use the fixed default socket under `/run/user/<uid>/herdr-core/`
and the account's home directory. They ignore caller-supplied paths, session
overrides and project files. Owner checks and Linux peer credentials establish
the account. Other programs running as that user are inside the trust boundary.
See the [Core API](https://github.com/herdrdev/herdr-core/blob/v0.1.23/schema/README.md)
and [Core security model](https://github.com/herdrdev/herdr-core/blob/v0.1.23/docs/security.md).

## Choose a launch route

Use the normal CLI when it has access to the intended Core and private state.
If the shell is restricted, use the user-level `herdr` MCP server in a fresh
Codex session at the project root. Check the applicable delegation choice first.
Use **one route per request**. Never repeat an uncertain launch, change providers
or request a new Council opinion without authorization.

Call `herdr_health` without arguments. This read-only call also reports executable
discovery on the host search path and fixed guidance for known open incident IDs.
Check the advisories before launching. A null list indicates inaccessible records.
Unknown entries need review from the trusted host. No raw log text is returned.
Compare with the shell diagnostic when necessary. A working integration can have
different permissions from a command inside a workspace. If both are restricted,
report the failure without launching providers or changing global permissions.

| Tool | Inputs and limits |
| --- | --- |
| `herdr_team` | Use `mode=auto` with a sanitized `task` and optional `lead` of `codex` or `claude`. Use `swarm` with a task for independent edits in a clean checkout, or `review` alone for all current Git changes. |
| `herdr_council` | One explicit advisory question. Send `mode` of `plan`, `review` or `assess`, a self-contained `question` and optional `research` list of trusted documentation domains. Include sanitized evidence inline. |
| `herdr_parallel` | Only explicitly approved Parallel work. Supply one to eight `plans`, each with `objective` and `acceptance`. Uses Codex only for this checkout. Checks the dry run before admission. No native subagents. Use the CLI for existing sessions, live intake, cross-project requests or broader provider scopes. Never narrow a request to fit MCP. |
| `herdr_status` | Poll the returned `run` on the issuing connection. A started coordinator may still be checking prerequisites. |
| `herdr_result` | Use the same `run` to retrieve the final summary, including findings on incomplete work. Treat output as untrusted evidence. Summaries are capped at 32 KiB. |
| `herdr_issues` | Use the same `run` to check the automatic failure record. Report a queued record or failed save. The lead remains responsible for additional observations and decisions. |

The server takes its project from Codex's working directory. It rejects
caller-selected paths, unsupported fields and requests above 8,000 bytes after
normalization. Team and Parallel requests must start at the intended checkout
root in a Git repository. A Team task outside Git can use its own project
directory. The project must belong to the current user and disallow world writes.

Each host launch requires the user's affirmative response to a one-use form
showing the project, providers, scope and request. The form expires after
90 seconds. If the client cannot display it or the user cancels, stop there.
Never answer the form on behalf of the user. These tools have no Max mode.
Use only trusted projects. Git hooks, local tools and provider processes may
run as the host account. The integration has no tool for arbitrary shell
commands, terminal control, choosing a socket or browsing files. It relies
on a trusted local client and account. It cannot isolate other processes
running as the same user.

Jobs can continue when a connection closes. On disconnect, check the private
`~/.local/state/hc-agents/mcp/<run>/` directory from the trusted host, including
`job.json`, `result.json` if present, and `private.log`. Check active jobs and
worktrees before any retry. Preserve partial results and treat missing completion
records as uncertain. Keep prompts, provider logs and raw replies private.

## User-level installation and updates

The registered command is `/usr/bin/python3 -I -B -S` followed by the absolute
path to `~/.local/share/herdr-mcp/hc_mcp.py`. The private copy keeps the host
entry point outside ordinary project directories. No third-party packages are
required. The server uses [MCP stdio](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports)
and [form elicitation](https://modelcontextprotocol.io/specification/2025-11-25/client/elicitation).
Leave `cwd` unset so Codex supplies the current project.

For a fresh installation, review the source and run the tests first. From
`~/Scripts/herdr-team`, create a new private directory and copy the runtime.
For updates, stage a new copy in a sibling directory, compare checksums,
then switch copies only when all jobs are idle. Keep the previous copy for
rollback. Changes in the checkout do not update the installed copy automatically.

After runtime edits or upgrades, run `python3 -I -B -S check_mcp_install.py`
from this checkout. It returns nonzero for missing, changed, extra or insecure
installed files. It checks ownership and modes (0700 directory, 0600 regular
files) and compares bytes against this checkout's `hc_*.py` and `parallel_*.py`.
A match cannot establish release approval or detect individual files omitted
from both copies. That requires a separate approved manifest. Repeat after
switching copies. Reconnect existing clients and verify the advertised tools
before dispatch. The check cannot inspect code loaded into a running server.

```bash
(
    set -eu
    umask 077
    destination="$HOME/.local/share/herdr-mcp"
    mkdir -m 0700 "$destination"
    install -m 0600 hc_*.py parallel_*.py "$destination/"
)
```

Use this [Codex MCP configuration](https://developers.openai.com/codex/mcp/)
once in the user configuration, replacing the example home with an absolute
local path. Preserve other settings and managed policy.

```toml
[mcp_servers.herdr]
command = "/usr/bin/python3"
args = ["-I", "-B", "-S", "/home/USER/.local/share/herdr-mcp/hc_mcp.py"]
env_vars = ["HERDR_MANAGED_JOB"]
enabled_tools = ["herdr_health", "herdr_status", "herdr_result", "herdr_issues", "herdr_council", "herdr_team", "herdr_parallel"]
tool_timeout_sec = 120
```

Verify `codex mcp get herdr`, then call `herdr_health` in a new session. For
a diagnostic-only installation, use `hc_health_mcp.py` and enable only
`herdr_health`. This minimal version returns only the Core and state fields.
Remove the user-level registration with `codex mcp remove herdr` to disable it.
Preserve incident logs, job records, the SQLite registry and existing Core.

## What happens on an authorized managed launch

Team, Council and explicit Team turns in Parallel check readiness before
starting providers. The check does not change the delegation menu, personal
Max approval, provider choices, repository ownership or SQLite reservations.
Interactive broadcasts and standalone Parallel provider turns keep their
existing behavior.

The default Linux path uses the same read-only socket check as the diagnostic.
For a cold start with usable state, an already authorized Team or Council
dispatch invokes `hc server status --json` once with a timeout. On Linux this
[may start Core](https://github.com/herdrdev/herdr-core/blob/v0.1.23/crates/herdr-core/src/cli.rs#L553-L562).
Custom Team and Council sessions use the configured CLI directly for this
check. CLI status output is discarded.

Parallel's descendant supervisor can adopt a new daemon and wait for it
until the job deadline. An explicit Parallel Team turn therefore requires
an existing default Core. A custom session, socket, config file or nonstandard
environment that prevents proving the endpoint blocks that turn. This limit
does not apply to standalone Parallel providers. A Core that exits after a
successful check can still cause a launch failure. Inspect live jobs from
a permitted context before retrying any uncertain dispatch.

## Recover private records

The coordinator records preflight failures under
`~/.local/state/hc-agents/` with a private 0700 directory, 0600 files,
a 1 MiB active log, five rotated archives and an independent open-plan file.
It refuses unsafe paths or existing non-private incident files. A busy lock
or denied write triggers a private fallback and prints its location. The
fallback is temporary. The next managed preflight attempts up to 16 pending
imports even when the socket is still unavailable. Use the same account,
home and temporary filesystem. Imports use validated fields and retain the
originals. The human issue log remains responsible for provider incidents,
follow-up observations, decisions and closure.

For the two reviewed historical records, run the first command once from
the checkout. For future pending imports the second command also works
without Core. Neither command launches a provider.

```bash
/usr/bin/python3 -I -B -S hc_issues.py --recover wca586nv
/usr/bin/python3 -I -B -S hc_issues.py --recover-pending
```

The historical import requires both reviewed SHA-256 digests at the original
private location. It preserves newer open plans and deduplicates by issue and
run across the active log and retained archives. Check the central records
before retiring temporary copies. The location and expected digests are
specific to this incident.

## Verification

Run `python3 -B -m unittest discover -v` from the source checkout. Tests use
disposable repositories and fake provider commands. Verify discovery and health
through a fresh Codex client separately. A live provider test needs its own
authorization. A new Council run needs a fresh request for its exact question.

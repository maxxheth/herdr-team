# Parallel provider turns

A turn runs synchronously in the plan's isolated worktree. The supervisor owns timeouts and checks for unexpected changes to Git state. It retains private attempt records, including prompts, answers and diagnostic logs. These can contain project data. Keep them private and exclude secrets from plans and accessible source material.

| Phase | Provider | Access | Evidence |
| --- | --- | --- | --- |
| Analyze | Codex, GPT-6.3 Astra Medium | Read only | Feasibility, testable acceptance, prerequisite IDs, resource names and optional provider preference |
| Write | Assigned provider, Medium | Workspace edits | Changed paths and check results |
| Repair | Assigned provider, High | Workspace edits | Findings addressed and checks rerun |
| Review | Configured reviewer, High | Read only | Independent findings with paths and verification results |

Only analysis receives peer IDs and objectives from the same project. A recommendation cannot start a team or council. Review uses a fresh invocation and can reject incomplete work. A permission or approval request must explain the blocker. The adapter rejects invalid responses and missing evidence. It cannot establish that a reported check actually ran.

Single-provider jobs use the existing model mapping in `hc_team.py` and pass prompts on stdin. Codex writes to its output file, Claude returns text, and AGY uses stream JSON with exactly one successful result. The adapter requests Codex read-only or workspace-write sandboxing, restricts Claude's tool list and uses plan mode for read-only Claude jobs. Read-only AGY sessions disable slash expansion and request default mode with explicit write, unsandboxed and MCP denials. The AGY plan flag is ineffective with expansion disabled. These controls depend on the installed CLIs. A worktree alone does not isolate the host, credentials, network or other files. Use trusted projects and suitably restricted accounts. Existing account usage limits and charges can apply. The runner never approves billing changes.

Managed workers use the [coordinator command protocol](HC-AGENTS.md#coordinator-command-requests). Command results resume the same provider within the existing attempt and worktree reservation. Each command is validated locally. All attempts using the same home directory share [dynamic command capacity](HC-AGENTS.md#dynamic-command-capacity) with Team. Command slots do not increase the number of provider assignments or change existing worktree reservations. Approval and permission blocks use the scheduler's existing states. A native child must pass requests through its parent. The coordinator never grants another provider invocation at Max automatically.

Native delegation defaults off. Only Codex write and repair turns can opt in with both a positive agent count (1–5) and depth 1. The adapter sets Codex's thread and depth limits, requests Astra Medium for children and keeps multi-agent v2 disabled. Use this option only with a CLI that supports those settings. The adapter tests command construction without launching real subagents.

An explicit `team` assignment uses the existing Herdr Team planner, implementers and reviewers with their own model and effort policy. It shares the assignment with all three providers and uses the existing Herdr transport. Allow up to eight simultaneous probes, at most three per provider. The attempt's `team-path` file points to the team records. If a team invocation ends abnormally, check `hc ls`, its report and the worktree before retrying. Herdr jobs may outlive the supervisor.

Run `python3 -m unittest test_provider` for offline tests using temporary CLI doubles and a mocked team.

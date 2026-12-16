# Herdr team

From a trusted project directory, use the same shell environment and Herdr session you normally use. Keep `hc-agents` and `hc_team.py` together.

```bash
~/Scripts/hc-agents --status
~/Scripts/hc-agents --review
~/Scripts/hc-agents --auto "Fix the failing tests and explain the cause"
~/Scripts/hc-agents --lead codex "Implement the pagination change and test it"
~/Scripts/hc-agents --lead claude "Resolve the dependency cycle"
~/Scripts/hc-agents --lead agy "Add input validation and regression tests"
~/Scripts/hc-agents --swarm "Implement the independent changes in the project plan"
```

Managed jobs use fresh CLI processes on the same local hc server. They don't read your interactive conversations. Each provider receives project context and may receive the others' reports. Check that the project can be shared with all three providers. Start with `--review` on a Git project with changes. Read-only roles use Codex read-only, Claude restricted tools and plan mode, and AGY plan mode. Model instructions and plan modes are not operating system isolation.

Neon Medium plans up to eight tasks and selects a lead unless specified. Up to eight parallel investigations run according to scope. Astra, Opus and Hydrogen execute at Medium. Hydrogen Extra High checks each successful task, with one High repair attempt. Independent Astra and Opus reviews run at High or Extra High. Neon Extra High reviews the combined result. A failed integrated review allows one correction cycle and fresh reviews. Standalone review never requests corrections. Inspect the test evidence before shipping.

The normal writer works in your current checkout. Swarm uses detached Git worktrees for independent tasks in a clean repository. Workers must mark new source files with `git add -N`. Conflicts, untracked files and changed base state stop integration. Successful patches are applied without committing. Changed worktrees are retained under the printed temporary directory. Inspect with `git worktree list` and save anything needed before temporary storage expires. Failures can leave edits in place. There is no automatic rollback.

Job prompts, logs, answers and the combined report are in the printed private temporary directory. These may contain sensitive project information. Check `hc ls --table` before retrying interrupted jobs. A terminal may still be running. A malformed result, permission problem or unavailable model stops the workflow. Check the job log and answer. The coordinator never automatically accepts trust dialogs.

## Exceptional effort

Automatic jobs cap effort at xhigh. Ultra and Persistent are excluded. Only use Max for severe pervasive defects, exceptionally complex undocumented legacy systems or repeated lower-effort failures.

```bash
~/Scripts/hc-agents --lead codex "Describe the specific problem" --max-case exhausted
```

Choose codex or claude and one of severe-bugs, undocumented-legacy or exhausted. Planning and exploration use normal effort. Read the first implementation assignment and type the exact one-time challenge yourself to authorize that turn. A mismatch cancels. No saved approval, piped input, automatic retry at Max or inherited approval. Further tasks use normal effort. This local confirmation controls coordinator launches only. It does not authenticate the operator or govern other processes with terminal access.

## Interactive terminals

Without options the launcher starts or reuses interactive sessions. New Codex and Claude sessions use Astra Medium and Opus Medium. New AGY sessions request Orchestrator (Neon). In AGY use `/model` to confirm Neon Medium and Tab to choose Hydrogen Medium on eligible accounts. Native Orchestrator ignores standalone effort flags. Existing sessions retain their settings.

`--send`, `--team` and `--read` use existing interactive terminals. These shortcuts do not run managed review or enforce provider effort settings. Keep the interactive agents idle during managed edits. Use `--status` for managed terminal names, requested models and effort. Use `hc attach NAME` to inspect an active job.

Run offline tests with `python3 -m unittest test_hc_team` from the Scripts directory.

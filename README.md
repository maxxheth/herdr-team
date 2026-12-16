# Herdr Team

Coordinate Codex, Claude Code and Antigravity CLI through one local Herdr Core server. The Python launcher supports managed delegation, independent reviews, parallel Git worktrees and interactive terminal broadcasts.

## Install

Use Linux with Python 3.10+, Git and authenticated installations of `hc`, `codex`, `claude` and `agy`. No Python packages are required. The model selections in `hc_team.py` depend on account availability.

For a fresh installation, run the following commands. If a destination already exists, inspect it before linking.

```bash
mkdir -p ~/Scripts ~/.agents/skills
gh repo clone maxxheth/herdr-team ~/Scripts/herdr-team
ln -s ~/Scripts/herdr-team/hc-agents ~/Scripts/hc-agents
ln -s ~/Scripts/herdr-team/skills/herdr-team ~/.agents/skills/herdr-team
ln -s ~/Scripts/herdr-team/skills/herdr-council-of-experts ~/.agents/skills/herdr-council-of-experts
```

## Use

From a project you can share with all three providers, run `~/Scripts/hc-agents --status` to see active terminals. Use `~/Scripts/hc-agents --review` for current Git changes, or ask Codex to use `$herdr-team` with a specific task.

Read the [workflow and approval guide](HC-AGENTS.md) before running automated edits. Managed jobs cap automatic effort at Extra High. Max requires personal approval for each exceptional turn.

For an explicit, advisory-only second opinion, use `$herdr-council-of-experts` in Codex. See [council modes and evidence](HC-AGENTS.md#herdr-council-of-experts). To enable recommendations across projects, include the optional council section of [the team skill](skills/herdr-team/SKILL.md#optional-herdr-council-of-experts) in your global Codex instructions.

## Test

Run `python3 -m unittest test_hc_team` in this directory. Tests use simulated CLIs and disposable Git repositories.

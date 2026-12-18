# Preparing approved plans

Select a Markdown or JSON file, a directory containing only approved plans,
or leave the selection empty to use the approved inbox. Directory scans include
nested `.md`, `.markdown` and `.json` files and skip hidden paths. Review the
whole selection before starting. Every matching file can become a job. Exclude
secrets and unrelated documentation.

A plain Markdown file can contain just the task. Explicit selections outside
the inbox default to the invocation project. Every inbox entry needs its own
`project`, even when selected explicitly. Use an absolute path for predictable
results. Relative project paths resolve from the invocation project. The
target must be a Git working tree root with a commit.

## Markdown

Optional metadata starts and ends with a line containing three hyphens.
Use one unquoted key and value per line. Lists use commas or JSON arrays.
The parser supports this small syntax only.

```markdown
---
id: api-tests
project: /work/shop
priority: 5
provider: auto
review: codex
size: small
resources: db:shop, port:8080
acceptance: Checkout tests cover an expired cart and pass locally.
---
Add an expired-cart case to the checkout integration tests.
Use the existing test fixtures.
```

The body supplies the objective unless an explicit `objective` is present.
Describe required tools and provider capabilities in the plan. Analysis
receives the full plan and can infer missing acceptance criteria.

## JSON

Supply one object, an array of objects or an object with a `plans` or
`backlog` array. Each entry is self-contained. Put project and approval
fields on individual entries.

```json
{
  "plans": [
    {"id": "schema", "project": "/work/shop", "objective": "Add a cart expiry field."},
    {"id": "client", "project": "/work/ui", "deps": ["schema"],
     "objective": "Display cart expiry.", "acceptance": ["Tests pass", "Dates use local time"]}
  ]
}
```

Use stable IDs for dependencies. IDs start with a letter or digit and use
up to 80 ASCII letters, digits, dots, underscores or hyphens. Omitted IDs
derive from filenames with a one-based suffix for array entries. Reordering
an array changes these generated IDs. Revision hashes include the resolved
project and plan content.

- Higher integer `priority` goes first. The default is 0.
- `provider` defaults to `auto`. Other values are `codex`, `claude`, `agy` and
  `team`. The `review` field accepts an individual provider and defaults to `codex`.
- `size` accepts `small`, `medium` (default) or `large`.
- `deps` lists prerequisite IDs. Missing, cyclic or blocked prerequisites
  block execution. Duplicate IDs produce a single blocker listing all sources.
- `resources` names exclusive resources. Use identical case-sensitive names
  across projects. Linked Git worktrees share a repository lock.
- If supplied, `approved` must be true, `draft` must be false and `status`
  must be `approved` or `ready`. Draft directories, draft filenames and
  symlink inputs are blocked. Keep unapproved work outside selected paths.

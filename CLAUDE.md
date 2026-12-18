<!-- Shared with bootstrap: repo/tools/claude/files/CLAUDE.md.merge.toml. -->
<!-- A change in this file stays. A removed bootstrap item comes back at the next -->
<!-- sync, unless .config/bootstrap/tools.toml has an override for it. -->
<!-- bootstrap:start - the next sync writes this part again, and a change in it is lost -->

**Tasks**

- Run a task with `mise run <task>`, and list the tasks with `mise tasks`.
- The aggregate tasks are `setup`, `code`, `code:format`, `code:check`,
  `code:lint`, `code:sec`, `code:precommit`, `test`, `test:e2e` and
  `test:golden`.
- A part of an aggregate has a number prefix for its run order, for example
  `code:lint:NN-<name>` or `setup:deps:NN-<name>`.
- To add a tool, run `bootstrap add tool <tool>`. Do not run a bare
  `mise use`, and do not edit a synced file (a file with the
  `Synced from bootstrap` header) by hand.
- Prefix each tool call with `mise x --`, for example `mise x -- dprint check`.
- An own task is a Python uv script below `.config/mise/tasks/` that imports
  `helpers` from `_scripts/`.

**Dependencies**

- Install the dependencies with `mise run setup`, and upgrade them with
  `mise run setup --upgrade`. Do not run the package manager directly.
- Write a range in the manifest. The lockfile holds the exact version.
- Ask the user before you add a dependency: name it and what it is for.
- For a merge conflict in a lockfile, take one side, then install again with
  `mise run setup`.
- mise run setup installs from the lockfile and fails when it does not agree
  with its package.json; after an edit of a package.json, run mise run setup
  --upgrade, which writes the lockfile inside the ranges and never edits a
  range, and commit both files.
- Python comes from mise: never run uv python install and never pin a Python
  version in uv; use uv sync --locked through mise run setup, never --frozen by
  hand.
- mise run setup --upgrade runs cargo update: Cargo.lock takes the newest
  versions that the ranges of Cargo.toml allow, never a new major version. mise
  run setup reports the outdated dependencies with cargo upgrade --incompatible
  --dry-run; to take a new major version, edit its range in Cargo.toml, then run
  mise run setup --upgrade and commit both files.

**Gates**

- `code:check:50-pyrefly`: pyrefly checks the types of the Python files, in a
  repository with a `pyproject.toml`.
- `code:check:70-cargo`: cargo check compiles each Cargo workspace and its
  tests.
- `code:check:80-tsc`: tsc --noEmit checks the types of each folder with a
  tsconfig.json.
- `code:format:05-dprint`: dprint checks the format of each file type that
  `dprint.jsonc` configures.
- `code:lint:05-linter`: the house linter (`@virajp.dev/linter`) lints the
  TypeScript, JavaScript, JSON, YAML, TOML, Markdown, CSS, HTML and Astro files.
- `code:lint:06-shellcheck`: ShellCheck finds the problems of severity warning
  or higher in the shell scripts.
- `code:lint:07-pinact`: each GitHub Action of a workflow or an `action.yml`
  must be pinned to a commit SHA; `mise run setup --upgrade` pins and upgrades
  them.
- `code:lint:60-bootstrap`: bootstrap check validates the values in
  `.config/bootstrap/`.
- `code:lint:70-ruff`: ruff lints the Python files, in a repository with a
  `pyproject.toml`.
- `code:lint:75-clippy`: clippy lints each Cargo workspace, and a warning fails
  the gate.
- `code:lint:90-uv`: each `uv.lock` must agree with its `pyproject.toml`.
- `code:lint:91-node`: each pnpm or aube lockfile must agree with its
  package.json; mise run setup --upgrade writes it.
- `code:lint:92-cargo`: each Cargo.lock must agree with its Cargo.toml (`cargo
  metadata --locked`).
- `code:sec:10-gitleaks`: gitleaks finds secrets in the files and in the staged
  changes; its seed is `.config/gitleaks.toml`: fix the code, not the seed.
- `code:sec:20-grype`: grype finds the known vulnerabilities of the
  dependencies; its seed is `.config/grype.yaml`: fix the code, not the seed.
- `code:sec:30-osv-scanner`: osv-scanner finds the known vulnerabilities of the
  lockfiles and of the container images in the OSV database; its seed is
  `.config/osv-scanner.toml`: fix the code, not the seed.

<!-- bootstrap:end - add own text below this line -->

# claude-status

## Branches

**All work lands on `develop` through a feature branch. Nothing is authored on
`main` or `develop` directly.**

`main` is the release branch: it holds what has shipped, and both tag lines are
cut from it. Work lands on `develop`, and reaches `main` only by merge, once it
has been confirmed.

| Branch    | Holds                                | You may                           |
| --------- | ------------------------------------ | --------------------------------- |
| a feature | one change                           | commit, push freely               |
| `develop` | work in progress; the GitHub default | merge a feature branch into it    |
| `main`    | what has shipped; the release branch | fast-forward it to `develop`, tag |

The cycle is: commit on a feature branch → `mise run git:merge:develop` →
confirm → `mise run git:merge:main` → `mise run release:claude-status:prod` and
`mise run release:site:prod` on `main`.

**Merge with the tasks, not by hand.** bootstrap ships them, and
`[branches.*]` of `.config/bootstrap/repo.toml` configures them (both
`direct-merge`). `git:merge:develop` lands a feature branch on `develop`;
`git:merge:main` fast-forwards `main` to `develop`. Both refuse a dirty or
unpushed branch, push, and return you to the branch you started on. Create and
delete a worktree with `git:worktree:create` and `git:worktree:delete`.

**Five gates enforce this, and they fail at different moments on purpose:**

| Gate                                   | Fires at           | Refuses                                                         |
| -------------------------------------- | ------------------ | --------------------------------------------------------------- |
| `no-commit-to-branch`, via pre-commit  | `git commit`       | a commit authored on `main` or `develop`                        |
| `git:merge:develop` / `git:merge:main` | the merge          | a merge from `main`, or into `main` from anything but `develop` |
| `release:preflight`                    | before you tag     | a release cut from the wrong branch or state                    |
| `release.yml`, in `verify`             | a pushed `v*`      | a tag whose commit is not on `main`                             |
| `site.yml`, in `gate`                  | a pushed `site-v*` | the same, before the site deploys                               |

The local pair exist because the CI pair cannot fail until the tag is already
pushed, and un-pushing a tag is worse than not cutting one. The CI pair exist
because the local pair can be skipped. Neither replaces the other.

**A merge is not blocked by `no-commit-to-branch`** — git runs
`pre-merge-commit` for a merge, not `pre-commit`.

Both CI gates ask whether the tagged commit is *contained in* `main`, not
whether it equals `main` — a tag that sits behind later work is still a valid
release of an earlier commit.

## vwf workflow

This repo uses the **vwf** Product → Blueprint → Plan → Execute workflow. Docs
live under `docs/blueprint/` (the desired state) and `docs/plans/` (the diffs to
apply).

**Order:** `/vwf:setup` → `/vwf:product` → `/vwf:architecture` →
`/vwf:design-system` (once a UI exists) → `/vwf:blueprint` (a full-product sweep
— `plan` halts until its coverage stamp reads complete) → `/vwf:plan <slice>` →
`/vwf:execute` → `/vwf:archive` — then, after you deploy, `/vwf:verify <env>`
and `/vwf:feedback` route what production says back into product/blueprint/plan.

Blueprint flow passes render each flow's screens (happy & sad paths) into the
gitignored `docs/scratchpad/` tree for visual review in your browser before the
pass is approved — mockups are realizations for review, never part of the
contract, and are never pushed to the design tool. Design-first instead:
`/vwf:screens prompt <flow>` writes a brief you paste into the canvas chat (one
interactive page per platform, named `<flow>--<platform>`),
`/vwf:screens
import` folds the designs back through blueprint passes.
`/vwf:mockups [flow]` batch re-renders (e.g. after a design-system change);
`/vwf:feedback canvas` harvests the canvas review conversation back into the
contracts (as routed intent, never as files).

**The blueprint is a code-independent contract.** It records only decisions that
have more than one reasonable answer *and* are true regardless of how the code
is written today. Reuse-vs-build, file placement, step ordering, and library
choices are `plan`'s job — not the blueprint's.

**Docs:**

- `docs/blueprint/product.md` — problem, users, measurable goals (every flow
  `Serves:` one; entities trace through flows), slice priority.
- `docs/blueprint/architecture.md` — system shape + machine-readable Project
  Registry.
- `docs/blueprint/design-system.md` — product-wide UX/visual contract (if UI).
- `docs/blueprint/conventions.md` — cross-cutting decisions (auth, errors, ids,
  config…).
- `docs/blueprint/environment.md` — per-project inventory of env vars + secrets,
  no values (if the system has an external integration/secret).
- `docs/blueprint/flows/<project>/<NNN>-<flow>/` — one folder per flow, the
  **primary** blueprint unit: `index.md` carries the platform-agnostic contract
  (trigger, actors, steps, jobs, acceptance) and one `<platform>.md` per
  implemented platform (`mobile` / `tablet` / `desktop` / `web` / `auto`)
  carries that platform's screens, each row with its frame code. Numbers are
  designated — `100` is always `home`. `flows/index.md` holds the catalog +
  inter-service contracts.
- `docs/blueprint/entities/<entity>/` — one folder per entity, the supporting
  data contracts: `index.md` (lifecycle, relationships, invariants) +
  `schema.yaml` (the authoritative data model). `entities/index.md` holds the
  catalog + product-wide ER diagram.
- `docs/blueprint/apis/<project>.openapi.yaml` — the authoritative API contract
  per service project; `apis/released/` holds the frozen production snapshots
  (backward compatibility is enforced against the latest one). The blueprint
  root holds only the system docs above.

**The blueprint is an OKF bundle.** `docs/blueprint/` is an Open Knowledge
Format (OKF) v0.1 bundle — every doc is a typed concept (YAML frontmatter) and
relationships are markdown links. So it is portable: any OKF-aware tool (e.g.
the OKF static-HTML graph visualizer) can render it, and it can be ingested by a
knowledge-graph tool like graphify — no vwf-specific reader required.

Re-run `/vwf:setup` after upgrading vwf to migrate the docs to the latest
format.

## Where a fact belongs

**No document restates behaviour that a test already holds.** That restatement
is what drifted, and the `spec-retirement` cycle exists because of it: one
behaviour contract accumulated fourteen sections and thirty-six amendments, and
five of its claims were actively wrong by the time it was audited — including a
reference invocation that printed an error instead of a bar.

Four homes, and the boundaries are the point:

| The fact                                  | Lives in                                 |
| ----------------------------------------- | ---------------------------------------- |
| **What the binary does**                  | the test that pins it                    |
| **Why the code is shaped that way**       | the comment beside it, citing that test  |
| **Why a decision was taken, or reversed** | [`docs/decisions.md`](docs/decisions.md) |
| **What a user needs**                     | the site, under `site/`                  |

Two things sit outside that table, deliberately:

- [`docs/usage-mirror-contract.md`](docs/usage-mirror-contract.md) — the usage
  mirror, because its consumer lives in another repository and **this repo's
  tests cannot verify it**. It is the one place a document is the authority.
- `docs/plans/` — cycle plans, which are proposals and records of what was true
  when they ran, not descriptions of the tree.

**When you change behaviour, change the test.** If you find yourself writing a
paragraph that describes what the code does, ask what test it duplicates — and
either write that test or cite it. If the thing you want to record is *why*, it
is a decision: put it in `docs/decisions.md` with its date and its reasoning,
and if it reverses something, keep both halves.

# AWP repository working contract

## Branch policy (Owner decision, 2026-12-25)

This policy applies to this repository, `ANS-Project-Workspace` (AWP), not to other project repositories.

- `main` is the discussion and design branch. Keep project proposals, specification drafts, conceptual design, decisions, and their documentation here. Do not develop or build a formal implementation on main.
- After the Owner confirms a version's scope and authorizes implementation, create or select a dedicated release branch, e.g. `release/v1.0`, from an exact confirmed main design commit. Formal implementation, executable CLI/scripts, builds, tests, regression, and release preparation belong on that release branch (or bounded feature branches targeting it).
- Bind the release branch to its confirmed design revision. Later discussion changes on main do not silently change an in-flight release; incorporate changes through an explicit scope decision and review.
- Release acceptance and tags must identify the actual tested commit and evidence. Do not merge implementation back to main as a routine step: main remains discussion/design. Share relevant findings, revised specification and release summaries on main without importing implementation.
- Before editing, verify the current branch and task scope. When branch/scope is unclear, inspect and record the decision before proceeding. Do not create a release branch simply because a new design discussion is underway.
- Respect authorization for remote pushes, releases, and any deployment. No branch operation grants permission to alter other repositories.

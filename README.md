# ANS Project Workspace (AWP)

**English** | [简体中文](README.zh-CN.md)

**Project Delivery Orchestration for Human–AI Teams**

[![AWP 2.2](https://img.shields.io/badge/AWP-2.2-blue)](https://github.com/zljie/ANS-Project-Workspace/tree/release/v2.2) · [Quickstart](#quickstart--one-prompt-for-your-agent) · [CLI Guide (中文)](https://github.com/zljie/ANS-Project-Workspace/blob/release/v2.2/docs/CLI.md) · [Verification (中文)](https://github.com/zljie/ANS-Project-Workspace/blob/release/v2.2/docs/release-v2.2/VERIFICATION.md)

AWP brings requirements, project knowledge, engineering governance, agent collaboration, and delivery evidence into one evolving workspace. It enables a project lead agent to coordinate specialized agents and turn agreed requirements into verifiable delivery candidates, while humans focus on objectives, meaningful business choices, and final acceptance.

AWP is repository-agnostic and model-agnostic. It works with existing repositories and agent hosts instead of requiring a particular IDE, monorepo, or multi-agent platform.

## Quickstart — One prompt for your agent

Copy the prompt below into Codex, Claude Code, or another development agent with access to your project's files and terminal:

> Set up AWP 2.2 for my current project using the verified release at https://github.com/zljie/ANS-Project-Workspace/tree/release/v2.2 (commit 48540f3ba3baab96416adb5ffb6759089a1448b3). Inspect my existing repositories, clone the release into a separate directory, read the CLI guide and awp-goal skill, build the CLI, preview and initialize or migrate a single management workspace within my authorization, preserve an existing ANS lock or, for a new instance with no approved source, propose the public ANS bootstrap revision https://github.com/zljie/AI-Native-Scrum/commit/8af8fd2cd0b8973316d75efffe1440aa65b8ac61 (verify the exact commit and trust before binding) and select appropriate roles, install the project-scoped awp-goal skill, and verify status, doctor, skill status, and host skill discovery separately. If the host cannot discover awp-goal, explicitly read the installed project-local .agents/skills/awp-goal/SKILL.md and continue with the verified AWP CLI while reporting native discovery as UNVERIFIED. Preserve existing code, uncommitted changes, and history; report conflicts or missing dependencies rather than forcing migration or inventing acceptance results. Show me the workspace location, readiness, how to start the first Goal, and only the meaningful choices that require my decision.

For a new project, the agent can start with a separate empty workspace. For an existing project, it should preview adoption before writing anything. Once the workspace is ready, ask in natural language:

> Use awp-goal to add saved filters to the order list that persist after reopening the application. Coordinate planning, implementation, and independent acceptance. Ask me about business trade-offs, and do not deploy to production yet.

**Requirements:** a POSIX environment (such as macOS or Linux), Git, and Python 3.9+. The core CLI needs no online model, daemon, or database. Actual professional-agent execution requires your own authorized agent host. Advanced browser tests, source indexing, and ANS instantiation require their corresponding trusted local dependencies.

<details>
<summary>Manual setup (optional)</summary>

Run these commands in a location that will not overwrite an existing project:

```sh
git clone --branch release/v2.2 --single-branch https://github.com/zljie/ANS-Project-Workspace.git awp-2.2
cd awp-2.2
git checkout --detach 48540f3ba3baab96416adb5ffb6759089a1448b3
python3 -B tools/build.py
AWP="$PWD/dist/ans-workspace"
"$AWP" --version
# For a new, separate workspace only. Use your own project ID, name, and owner.
WS="$PWD/../my-project-workspace"
"$AWP" init "$WS" --id my-project --name "My Project" --owner my-owner
"$AWP" -C "$WS" skill install --dry-run --json
# Review the preview, then set TX to its transaction value before continuing.
"$AWP" -C "$WS" skill install --confirm "$TX"
"$AWP" -C "$WS" skill status
"$AWP" -C "$WS" status
"$AWP" -C "$WS" doctor
```

A newly initialized workspace will report BLOCKED or UNVERIFIED until its code repositories, ANS instance, authorized environment, and confirmed Goal are ready. This is expected and does not mean setup has failed. Continue with the [full CLI guide (中文)](https://github.com/zljie/ANS-Project-Workspace/blob/release/v2.2/docs/CLI.md) and [migration guide (中文)](https://github.com/zljie/ANS-Project-Workspace/blob/release/v2.2/docs/release-v2.2/RELEASE.md). For existing projects, use `adopt --dry-run` or `migrate --dry-run` as appropriate before applying changes. Installing a project-scoped skill and confirming that the host discovers it are separate checks.

**Public ANS bootstrap for a new instance:** [AI-Native-Scrum 1.3 at `8af8fd2`](https://github.com/zljie/AI-Native-Scrum/commit/8af8fd2cd0b8973316d75efffe1440aa65b8ac61) is available from an ordinary public clone and has passed an isolated AWP 2.2 onboarding smoke test (local Git binding, `developer_agent` and `test_agent` roles, zero framework-check errors or warnings, Skill installation, and read-only Goal context). After attaching the authorized code repository, a new instance can use:

```sh
git clone https://github.com/zljie/AI-Native-Scrum.git "$PWD/../ans-bootstrap"
ANS="$PWD/../ans-bootstrap"
git -C "$ANS" cat-file -t 8af8fd2cd0b8973316d75efffe1440aa65b8ac61
# After reviewing the ANS source and selecting roles:
"$AWP" -C "$WS" instantiate --ans-source "$ANS" \
  --ans-commit 8af8fd2cd0b8973316d75efffe1440aa65b8ac61 \
  --role developer_agent --role test_agent
```

This is a **bootstrap smoke-tested revision**, not the ANS revision used for all 2.2 release qualification tests. The qualification guide's `b275e31047344843c6d75ce40ab542b775cd4eaa` was not present in an ordinary public clone at the time of the check. Do not silently replace existing ANS locks or substitute latest `main`. Host discovery, execution, and full release qualification with the public bootstrap revision remain unverified. If the exact approved source cannot be retrieved, keep ANS binding pending and report what remains blocked.

</details>

## Why AWP?

Monorepos and multi-repos organize source code, but neither inherently solves goal drift, repeated context transfer, lost project knowledge, or inconsistent acceptance across people and agents.

AWP manages the delivery process and its authoritative records, not the topology of your code repositories.

- **Goals over chat history:** Goals, acceptance criteria, decisions, tasks, and evidence have clear ownership and can be resumed across sessions.
- **Business semantics over file searches:** Project wiki pages, ontology concepts, code symbols, tests, and evidence are connected through traceable references.
- **Verifiable outcomes over agent assertions:** Engineering checks and independent acceptance are distinct. Candidate, environment, and data changes require evidence to be revalidated.
- **Delegated execution with explicit boundaries:** The lead can drive work within existing authorization. The owner retains important business decisions and formal acceptance.

## AWP 2.2 — The 1 + 3 + N collaboration model

```mermaid
flowchart TD
    O["Owner · Goals / Decisions / Final Acceptance"]
    L["Lead · Project Coordination"]
    B["Agent Collaboration Bus"]
    P["Product Design · Scenarios / Acceptance Contract"]
    D["Development · Implementation / Configuration / Self-test"]
    Q["Independent QA · Business Flows / Observed Results"]
    R["On-demand Experts · Architecture / Review / UX / Operations"]
    K["Project Knowledge · Wiki / Ontology / Code Index"]
    E["Evidence · Candidates / Independent Checks / Delivery Board"]
    O <--> L
    L <--> B
    B <--> P
    B <--> D
    B <--> Q
    B <--> R
    K <--> B
    B --> E
    E --> L
```

- **1 project lead:** Align objectives, orchestrate work, resolve dependencies and resource conflicts, integrate candidates, and escalate meaningful decisions.
- **3 core professional roles:** Product Design defines scenarios and acceptance criteria; Development implements and runs engineering tests; Independent QA verifies real user flows against the same candidate.
- **N on-demand specialists:** Bring in architecture, code review, data, UX, or operations expertise when the work warrants it. Small tasks do not need unnecessary coordination layers.

The **Agent Collaboration Bus** transfers structured work packets, revisions, leases, and receipts rather than relying on humans to relay chat messages between sessions. AWP is the governance and delivery control plane; an authorized agent host is the execution plane. A role or group-chat membership does not itself grant permission.

## From an idea to a verifiable delivery

| Stage | Capability | Records and outcomes |
| --- | --- | --- |
| 01 Align intent | Business value, vocabulary, scenarios, constraints, meaningful choices | Goal, Story, acceptance criteria, frozen contract |
| 02 Understand the project | OKF-based LLM Wiki, project ontology, code indexing, impact tracing | Sources, semantic mappings, code and test references |
| 03 Orchestrate work | Role routing, dependencies, resource coordination, parallel execution, handoffs | Tasks, collaboration bus, leases, receipts |
| 04 Implement | Isolated development, versioned changes, reversible work, engineering self-test | Commits, configuration, action records, candidates |
| 05 Verify independently | Same-candidate checks, positive and negative cases, risk review, evidence validation | PASS / FAIL / UNKNOWN / NOT_RUN / STALE |
| 06 Deliver and learn | Check the contract, repair defects, reconcile remaining conditions | Delivery board, retrospective, owner acceptance and deployment status |

The `awp-goal` natural-language skill routes new requirements, iterations, bug fixes, acceptance, resumption, and read-only review through appropriate workflows. Passing engineering checks does not establish business acceptance, and passing independent acceptance does not automatically deploy a release.

## One workspace, one project

```text
Project-Workspace/
├── project.yaml       # Project identity, repositories, environments, domain paths
├── Project-Control/   # Goals, governance, decisions, risks, delivery contracts
├── Project-Scrum/     # Stories, sprints, tasks, handoffs, retrospectives
├── Project-Wiki/      # OKF-based LLM Wiki, vocabulary, feature maps
├── Project-ANS/       # Pinned ANS version, project extensions, roles, context
└── Project-Evidence/  # Tests, observations, artifacts, receipts, evidence verification
```

A workspace can bind one or several independent Git repositories, as well as a single-repository project. Evidence records and validates what happened; it does not make business decisions. The reusable ANS framework is separated from its project-specific instances so that individual project rules do not leak into general templates.

## Release history

| Version | Theme | Main additions |
| --- | --- | --- |
| [1.0](docs/AWP-1.0-Design.md) | Project Workspace | Single-project workspace, five authoritative domains, initialization |
| [1.5](https://github.com/zljie/ANS-Project-Workspace/tree/release/v1.5) | Engineering Foundations | CLI, migration, quality contracts, task resumption |
| [2.0](https://github.com/zljie/ANS-Project-Workspace/tree/release/v2.0) | Intent & Execution Loop | Intent alignment, autonomous execution loops, quality feedback, awp-goal |
| [2.1](https://github.com/zljie/ANS-Project-Workspace/tree/release/v2.1) | Project Ontology & Semantic Hooks | Project ontology, code intelligence, semantic mappings, staleness checks |
| **[2.2](https://github.com/zljie/ANS-Project-Workspace/tree/release/v2.2)** | **Project Delivery Orchestration** | **Agent Collaboration Bus, 1+3+N, frozen candidates, independent delivery board** |

### Verified results and limitations in 2.2

- Both source and packaged CLI entry points passed **192/192** regression tests, with 2,722 CLI calls each, zero skips, and zero unexpected exit codes.
- In synthetic configuration and timeline examples, handoff exchange files fell from seven to one, and redundant engineering checks on the same baseline fell from two to zero. The experiments did not establish a general wall-clock performance improvement.
- Independent acceptance detects discrepancies such as a successful save that fails actual readback; repaired candidates must provide new evidence.
- Core orchestration works offline. Full native group handoffs, model routing, and automatic activation in hosts such as CodexHost must be validated in the target environment. Synthetic tests cannot substitute for that validation.

See the [2.2 verification report (中文)](https://github.com/zljie/ANS-Project-Workspace/blob/release/v2.2/docs/release-v2.2/VERIFICATION.md) for the experimental conditions, evidence, and limitations.

## Documentation

The detailed reference documentation is currently in Chinese; the English overview and Quickstart above are the primary entry points.

- [Workspace specification and initialization](docs/Project-Workspace.md) · [Project-Control](docs/Project-Control.md) · [Project-Scrum](docs/Project-Scrum.md)
- [Project-Wiki](docs/Project-Wiki.md) · [Project-ANS](docs/Project-ANS.md) · [Project-Evidence](docs/Project-Evidence.md)
- [2.2 awp-goal skill](https://github.com/zljie/ANS-Project-Workspace/blob/release/v2.2/skills/awp-goal/SKILL.md)
- [Agent Collaboration Bus and delivery board](https://github.com/zljie/ANS-Project-Workspace/blob/release/v2.2/docs/release-v2.2/CLI.md)
- [2.2 design and boundaries](https://github.com/zljie/ANS-Project-Workspace/blob/release/v2.2/docs/release-v2.2/DESIGN.md)
- [2.2 release and migration](https://github.com/zljie/ANS-Project-Workspace/blob/release/v2.2/docs/release-v2.2/RELEASE.md)
- [Branch policy](docs/Branch-Policy.md)

The `main` branch is the public introduction, discussion, and specification entry point. Implementation, builds, and regression tests live on independent release branches. The verified 2.2 release commit is [48540f3](https://github.com/zljie/ANS-Project-Workspace/commit/48540f3ba3baab96416adb5ffb6759089a1448b3). Check out the official release branch to run the framework rather than executing engineering commands from main.

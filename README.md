# TestOS

[Vision](VISION.md) · [Roadmap](ROADMAP.md) · [Implementation status](docs/implementation-status.md) (Chinese)

**English** · [简体中文](README.zh-CN.md) · [Website](https://testos.zephastra.com/)

[![CI](https://github.com/zephastra/testos/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/zephastra/testos/actions/workflows/ci.yml) · [MIT](LICENSE) · [GitHub Issues](https://github.com/zephastra/testos/issues)

**AI builds. TestOS verifies.** TestOS is an open-source workspace for checking code changes against independently reviewed business rules. Link a requirement to a test, replay it on a new build, and see which evidence supports a release decision.

![ERP reconciliation replay](docs/images/testos-en.png)

## Would you ship after 88 successful requests?

In the [local reference ERP](examples/erp/README.md), a delayed inventory job ran after a refund. Every k6 request succeeded, yet the candidate deducted nine extra items and overstated sales by ¥891. TestOS connects browser actions, the queue, cache and SQL ledgers by order ID. The corrected control reconciled, but its single-run P95 was higher. The homepage replays recorded local evidence. It does not measure production performance.

## Quick start

Install Git, Python 3.12+ and [uv](https://docs.astral.sh/uv/). Local discovery and syntax checks need no TestOS account, database or model key.

```sh
git clone https://github.com/zephastra/testos.git
cd testos
uv sync --all-packages
uv run testos start
```

Choose **1** for a test run or **2** to watch for changes. The interactive menu is currently in Chinese. On Windows, `./scripts/testos-start.ps1` sets up the checkout and opens the menu. For a read-only check, run `uv run testos check`.

A clean clone reports `CLEAN` because there are no working-tree changes. Try `uv run testos check ../my-project` on another local Git project. For continuous feedback, run `uv run testos watch ../my-project` while you or a coding agent edits files. The default checks cover changed Python and JSON syntax.

[Local CLI and exit codes](docs/local-checks.md) · [Set up the workspace](docs/local-runtime.md) · [Deployment configuration](deploy/compose.production.yaml)

## Try the workflow editor

Open **New test → Custom workflow** in the Web workspace or Windows app. In the UI inspection node, choose the offline example to see how a failure is recorded. For a site running on your own computer, enter its loopback URL, discover pages and controls, and select the interactions you authorize. Web inspections need a paired local runner.

Add a **UI assertion** to require zero findings and a minimum number of verified interactions. Preview the scope before starting. The result applies only to that check. Missing pages or screenshots lead to `INCONCLUSIVE`. Debugging a node also reruns its prerequisites.

Use **Agent** to draft a plan locally or request model planning. Check the text and provider before approving a model call. Review the proposed steps separately before running them. The [workflow guide](docs/workflow-experience.md) and [evidence contract](docs/adr/0026-ui-assertion.md) describe the limits of this preview.

## Choose a workflow

| Goal | How TestOS helps |
| --- | --- |
| Test a requirement | Freeze an approved criterion, draft acceptance cases from its text, and review the expected behavior. |
| Review a pull request | Map changed paths to requirements, inspect affected regressions, and see unmapped files. |
| Check a local service | [Measure latency without a preset target or check browser, API, k6 and SQLite evidence together](docs/professional-testing.md) using the CLI. |
| Reproduce a failure | Replay browser flows with Playwright or measure HTTP operations with k6. Inspect recorded checks, screenshots and metrics. |
| Connect an agent | Use scoped MCP tools to list, submit and inspect approved regressions. Fixed replays do not require another model call. |
| Decide whether to ship | Compare runs under matching conditions, inspect candidate deployment proof and distinguish failures from missing evidence. |

## Scope and trust

A local syntax check cannot establish business correctness. The PR gate requires signed deployment evidence for a passing decision. Only run project tests in a trusted, isolated environment. TestOS runs them with your local privileges when you opt in. Try [experimental project hooks for Codex and WorkBuddy Code](docs/agent-quickstart.md) with `uv run testos agent-trial ../order-trial --agent codex`. Review the hook before enabling it. Automatic GitHub checks and a browser extension are planned.

## Explore and contribute

- [Project structure](docs/testos-repository-structure.md) and [system design](docs/testos-system-design.md)
- [Change impact](docs/change-impact.md), [requirements](docs/test-traceability.md) and [regression / MCP setup](docs/regressions-and-integrations.md)
- [Product roadmap](ROADMAP.md) and [driver model](docs/test-drivers.md)

Most detailed guides are in Chinese. To contribute, include the rule you expected, a minimal reproduction and a test that fails before the fix. Remove private data from evidence before sharing.

Released under the [MIT License](LICENSE).

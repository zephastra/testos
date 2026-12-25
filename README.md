# <img src="packages/ui/testos.svg" width="30" height="30" alt=""> TestOS

**Windows x64 developer preview** · [Download v0.2.0-alpha.3](https://github.com/zephastra/testos/releases/tag/v0.2.0-alpha.3) · [Quick start](docs/alpha.md). Unpack to a fixed directory and run `TestOS-Connect.cmd` to verify a CSV mismatch with your assistant. Experimental build without Windows code signing. Desktop team controls are hidden.

**AI builds. TestOS verifies.** Run browser and load tests locally, check the results against business rules you approve, and give your coding agent a failure it can reproduce.

**English** · [简体中文](README.zh-CN.md) · [Try it locally](#quick-start) · [Interactive replay](https://testos.zephastra.com/#lab) · [Connect an agent](#connect-an-agent) · [Guides](#guides)

[![CI on main](https://github.com/zephastra/testos/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/zephastra/testos/actions/workflows/ci.yml) · [MIT](LICENSE) · [Report an issue](https://github.com/zephastra/testos/issues)

## All 88 requests succeeded. Why did 9 refunded orders still reduce inventory?

In our local order service, a worker processed queued jobs **after** customers got their refunds. Playwright recorded the browser flow. k6 reported 88 successful requests. Matching the orders to inventory and sales records revealed **9 missing units and ¥891 in overstated sales**.

[![30-second TestOS replay. Follow a refunded order to a delayed stock deduction, then compare the corrected ledger and higher P95 latency.](docs/images/testos-replay-en.gif)](https://testos.zephastra.com/#lab)

[Explore the recorded run](https://testos.zephastra.com/#lab) · [Read the trace data](apps/web/src/app/erp-traces.json) · [Run the ERP example yourself](examples/erp/README.md)

The fix brought the books back into balance. P95 latency rose in that single run, so performance still needs a retest. The replay uses a local example with synthetic orders.

## Quick start

**Catch a boundary error, fix it, and keep the original failure.** This smaller exercise needs Git, Python 3.12+ and [uv](https://docs.astral.sh/uv/). You don't need an account, model key, database or browser driver. The sample report is in Chinese.

Run these commands in a directory where `testos` and `testos-order-demo` do not exist yet. The last command creates a separate Git project, writes a project-local Codex hook and runs the first check locally. It does not start Codex.

```sh
git clone https://github.com/zephastra/testos.git
cd testos
uv run --all-packages --locked testos agent-trial ../testos-order-demo --agent codex
```

1. **Open the printed `report` path.** The initial `BLOCK` is intentional. The discount requires **more than ¥100**. At exactly ¥100 (10,000 fen) the function returned `true` when the rule expected `false`.
2. **Fix the example.** In `../testos-order-demo/checkout.py`, change `>= 10000` to `> 10000`.
3. **Retest from the TestOS directory.** Refresh the same report to see the original `BLOCK` and the new `PASS` for this rule.

```sh
uv run --locked testos agent-check ../testos-order-demo
```

Prefer a read-only first step on your own Git project? Run `uv run --locked testos check ../my-project`. It checks changed Python and JSON syntax. `CLEAN` on a fresh checkout means there are no local changes to inspect.

## Connect an agent

| Goal | Where to start |
| --- | --- |
| Run approved checks from Codex, WorkBuddy or OpenClaw | [Connect a local project](docs/agent-kit.md) with `testos setup`. Use `draft-plan` to review regression, API, browser, load or data checks. Approve one run and use `recheck` after a fix. The single-use `agent-kit` path remains available. |
| Get feedback in Codex or WorkBuddy Code | Follow the [project hook exercise](docs/agent-quickstart.md) in a fresh directory. Substitute `--agent workbuddy` for WorkBuddy. Review the generated hook before enabling it. A `manual` report alone does not verify the hook. |
| Call TestOS from an MCP client | [Configure scoped regression tools](docs/regressions-and-integrations.md) to list approved cases, submit a replay and read its result. |
| Keep checks running while you edit | Run `uv run --locked testos watch ../my-project`. See [local check scope and exit codes](docs/local-checks.md). |

Only run project tests in a trusted, isolated environment. They run with your local permissions. A passing check applies to its approved scope. Missing evidence cannot authorize a release.

## Which version should I use?

- **[main](https://github.com/zephastra/testos/tree/main)** is the default branch for the instructions above. TestOS is in alpha. [Tagged versions](https://github.com/zephastra/testos/tags) are fixed snapshots.
- **[dev/next](https://github.com/zephastra/testos/tree/dev/next)** contains work in progress. See the [workflow editor](https://github.com/zephastra/testos/blob/dev/next/docs/workflow-experience.md), [local service tests](https://github.com/zephastra/testos/blob/dev/next/docs/professional-testing.md) and [implementation status](https://github.com/zephastra/testos/blob/dev/next/docs/implementation-status.md) before trying a preview feature.

## Try the workflow editor

Open **New test → Custom workflow** in the Web workspace or Windows app. In the UI inspection node, choose the offline example to see how a failure is recorded. For a site running on your own computer, enter its loopback URL, discover pages and controls, and select the interactions you authorize. Web inspections need a paired local runner.

Add a **UI assertion** to require zero findings and a minimum number of verified interactions. Preview the scope before starting. The result applies only to that check. Missing pages or screenshots lead to `INCONCLUSIVE`. Debugging a node also reruns its prerequisites.

Use **Agent** to draft a plan locally or request model planning. Check the text and provider before approving a model call. Review the proposed steps separately before running them. The [workflow guide](docs/workflow-experience.md) and [evidence contract](docs/adr/0026-ui-assertion.md) describe the limits of this preview.

## Guides

Most detailed guides and the interactive `uv run testos start` menu are in Chinese.

- [Set up the workspace](docs/local-runtime.md) · [Windows setup script](scripts/testos-start.ps1) · [Deployment](deploy/compose.production.yaml)
- [Connect to a running local app](docs/local-form.md#spa-attach) · Inspect one page or review one reversible edit with PostgreSQL checks.
- [Draft a local test policy](docs/local-form.md#spa-policy) · Review suggested paths and read-only column grants before authorizing an edit.
- [Ask a coding agent to map an edit](docs/local-form.md#spa-assist) · Match observed controls and journal columns while keeping expected values local.
- [Requirements and tests](docs/test-traceability.md) · [Change impact and release checks](docs/change-impact.md) · [Drivers](docs/test-drivers.md)
- [Repository layout](docs/testos-repository-structure.md) · [System design](docs/testos-system-design.md) · [Roadmap](https://github.com/zephastra/testos/blob/dev/next/ROADMAP.md)

**Tried the example?** [Tell us where you got stuck](https://github.com/zephastra/testos/issues/new). Include the command, expected behavior and a minimal reproduction. Remove secrets, private paths and business data first.

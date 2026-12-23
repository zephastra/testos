# TestOS engineering guide

Read [the vision](VISION.md), [the roadmap](ROADMAP.md), [architecture](docs/architecture.md) and [implementation status](docs/implementation-status.md) before changing cross-cutting behavior. The roadmap owns delivery order. Treat proposals in feature documents as design context.

- Identify the user entry point, business rule, method, required drivers, metrics and reusable evidence. Keep example-specific rules in their adapters. Reuse contracts, the kernel and driver SDK.
- Preserve approved plan fingerprints and the original failure. Keep observed metrics separate from evaluated criteria. A control result cannot approve a candidate. Never silently weaken an assertion, widen authorization or treat missing evidence as success.
- Use isolated fixtures for automated verification. Never put credentials or private traces in source, prompts or reports. Document compatibility and recovery for protocol or storage changes.
- Run relevant checks and report skipped integrations. Update the status page for changed capabilities. Record substantial design changes in docs/adr and adjust priorities only in ROADMAP.md.

## Professional testing

- Use the model's understanding, reasoning, planning and decision-making to choose among observed, authorized options. TestOS supplies general testing tools, controlled execution environments, reliable observations, independent verification, evidence and reusable project memory. Avoid hardcoding business intelligence the model can provide. Keep permissions, budgets, approved expectations, recovery and final verdicts under deterministic control. A model upgrade must leave prior evidence and approved plans usable.
- Keep customer vocabulary, paths, field mappings, action permissions and business rules in reviewed project assets or isolated adapters. Derive actions from observed structure and declared capabilities. Never branch in the shared engine on a site, label, framework or customer. AI can propose intent and samples. The kernel enforces authorization, execution limits, independent checks, restoration and evidence.

- Build local-first testing infrastructure that coding agents can use. Make the smallest useful path available without requiring the canvas. Reuse the same execution and evidence contracts across entry points.
- Keep load generation bounded and explicitly approved. Separate measurement without a target threshold from acceptance. Record recovery, cleanup and missing evidence. Never infer distinct accounts, capacity or business correctness from request counts.
- Validate general behavior on isolated targets with different business rules. When comparing agents, include a control with the same professional tools and measure setup, interventions, execution cost, reproducibility and reuse as well as defects.

## Delivery discipline

- Before planning or editing, read [TASKS.md](TASKS.md), ROADMAP.md and the current status. Identify the single active phase, task ID, evidence required and stopping condition. Resume that task on “continue”. Never infer a phase change from a new idea, a design discussion, a passing fixture or an unrelated edit in the working tree.
- Preserve existing user changes. Check for an existing adapter, test, plan and evidence store before proposing another. Keep maintenance and regression fixes narrow. Record unrelated ideas against their existing phase in TASKS.md without starting them. Do not create competing roadmaps or renumber phases in feature documents.
- On a blocker, complete independent checks within the same scope. Record the missing input, responsible role and resumption condition. Do not manufacture independent samples, approvals or evidence. Do not start another phase to fill the wait.
- Distinguish proposal, prototype, implementation, scoped verification and accepted delivery. Keep original failures, controls, unknowns, skipped integrations and negative results visible. Link reproducible evidence with date and environment. Never infer real client, customer or production readiness from protocol tests.
- Close tasks in TASKS.md and update docs/implementation-status.md together. Advance only after checking every roadmap criterion and recording the acceptance decision. If the user explicitly changes priorities, record why, what moves and how work resumes in ROADMAP.md.
- End updates with what was verified, what remains blocked and the next open task. Do not propose a new development program after each change.

## Shared Web and desktop UI

- Read docs/adr/0013-shared-ui.md before changing cross-platform UI. Edit shared visuals and controls in packages/ui, workflows in packages/features, translations in packages/i18n and capability contracts in packages/platform. Keep HTTP, credentials, native IPC and routing in the application adapters.
- Reuse existing controls and express platform differences through typed capabilities or slots. Build both clients and run apps/desktop/check_web_models.py for shared model and theme changes. Verify both themes and document any intentionally different behavior.
- For shared pages, use the existing renderers in packages/features/layout.tsx, tasks.tsx, workbench.tsx and catalog.tsx. Run node scripts/check-shared-ui.cjs and the cross-client checks above. Record platform-only behavior and the exact scope of visual checks. Shared headers alone do not qualify as page migration.

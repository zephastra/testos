# 0074 · Bind reversible checks to an observed view

2026-12-23 · Phase 4, W4.P4 / P9 · Local implementation and scoped verification

## Context

[0073](0073-menu-prerequisites.md) identified controls that stayed hidden or disabled
after an opener succeeded. The same control structure can behave differently with a
different column set, an empty cell or an empty list. A working opener gives no
permission to follow its links. An enabled button gives no permission to submit.

## Decision

* Use the existing local discovery, approved root `paths` checks and evidence reader.
  A reviewer can enable `view_context` for one isolated loopback page with one display
  profile, `control_context` and a declared `data_revision`. Role sessions, navigation,
  field trials, screenshots, arbitrary commands and follow-up paths are excluded.
* A page normally has no query. For public fixture presentation only, a reviewer may
  pin the SHA-256 of a single short ASCII key/value pair in `view_query_sha256`.
  Resolve it locally from `TESTOS_PUBLIC_VIEW_QUERY` for each fresh page load.
  Missing or different values fail closed. Match the exact main document GET.
  Continue enforcing reviewed asset paths and resource pins. Never infer parameters
  from links. The digest binds a value and provides no confidentiality. Use only
  disposable data and public parameters reviewed as read-only by the owner.
* Measure bounded counts in the browser. Native multi-selects expose option count,
  selection count and empty peers in the same form. A simple table header icon
  exposes header width in columns, visible body cell count and blank count.
  Omit private or ambiguous regions. An omitted observation cannot authorize a
  gesture. No cell text, option labels, values or query text belong in these clues.
* Send the relevant `context_counts` to the anonymous agent beside each offered
  action. Include them in the offline receipt for an operated target. The client
  can choose among the reviewed IDs. It cannot change the source, parameter,
  gesture, budget or expected result. A fixture can choose IDs deterministically
  to test this boundary without measuring model intelligence.
* Bind the complete count snapshot to the approved action with `view_guard`.
  Recheck on load, immediately before the offline gesture, after restoration and
  in the fresh context. Preserve a changed inventory as an untested observation.
  Reject incomplete evidence and recompute the approved choices during replay.
  Equal counts alone cannot establish identity or correctness. The existing
  structural, candidate, effect and recovery checks still apply.
* Compare repeated observations only under identical plans and environments.
  Fixture-specific comparisons between views use separately inspected controls.
  Never merge control positions across pages. Keep enabled commands and visible
  destinations in the unverified inventory until independently exercised under
  an appropriate grant. Visibility reveals no business outcome.

## Compatibility and rollback

The optional fields are omitted from plans when unused. Existing query-free plans
retain their fingerprints. The parameter is unnecessary for offline review.
Older readers reject the new fields. Retain this reader for archived runs, omit
the view fields and clear the fixture environment variable for future ordinary
discoveries. Generate a fresh approval for each changed plan. Preserve all earlier
failures and receipts. No stored plan or customer data needs migration.

[Local replay and limits](../../scripts/oss_ui/README.md#verify-view-conditions)

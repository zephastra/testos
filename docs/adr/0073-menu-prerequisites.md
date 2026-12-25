# 0073 · Verify an opener separately from its menu entries

2026-12-23 · Phase 4, W4.P4 / P9 · Local implementation and scoped verification

## Context

The control inventory can contain links hidden inside a shared container. A page can open
that container with an icon outside the ordinary inventory. The browser cannot infer a
safe destination, a business expectation or permission to invoke the links from their
appearance. [0072](0072-guided-ui-and-form-checks.md) already separates clues from measured effects.

## Decision

* Keep the original control selector, ordinals and denominator. An isolated state discovery
  may opt into `control_context` and `icon_menus`. Both default to false and are omitted
  when false. The existing discovery fingerprint covers the flags. No role session is allowed.
* Consider only visible standalone pointer SVGs in column headers on a page with one eligible
  hidden group of 2–30 anchors. Skip ambiguous or oversized candidates. Bind the header,
  group, icon position and original anchor positions by digest. CSS and DOM structure are
  clues. Do not infer a business operation or use site names, labels or framework selectors.
* Only a separately approved root `paths` action may try one icon. This is a reversible
  gesture comprising a click and a synthetic body click for dismissal. Use the existing
  offline browser after the reviewed page loads. Keep references in that page. Require
  a stable visible subset of the original links, a distinct observed state, dismissal,
  restoration of the observed state and a successful independent fresh-context check
  with the original candidate digest. Reject identity swaps, selection or disabled-state
  changes, network attempts and missing recovery. Discard the test context.
* Restoration covers the measured state and a fresh copy. The application can change
  hidden markup or generate destinations during expansion. This check does not prove that
  every DOM attribute reverted, or that a business transaction could be reversed.
* The action uses the existing `expand` transition. Its SVG index has its own namespace.
  Report `supplemental_verified` separately. Revealed links are observations with
  `excluded=link_effect`. They grant no follow-up action or coverage. A disabled form
  command can have an observed enabling path and still require independent write review.
* Compare two independently verified archives offline only when the plans and environments
  match. Compare first-level effects on original controls with the same trigger identity
  and inventory. Changed inventory, contradictory attempts, missing replay and failed
  recovery require review. Matching observations do not establish business correctness
  or transfer coverage or permissions. No raw page labels or form values are needed.
* If a browser exercise raises an exception, record a bounded category, the last confirmed
  phase of the outer gesture and the observed path depth in the local check. Never save the
  exception message. A timeout does not prove whether the browser delivered the click.
  Do not retry the gesture or count an interrupted check as passed.

## Compatibility and rollback

Existing discovery plans and sealed histories retain their original signatures. The new
optional discovery flag and action require a reader that understands them. Keep that reader
for saved runs. To stop using the feature, omit `icon_menus` on new discoveries and review
a fresh plan. Omit the comparison arguments to report only the current archive. No migration,
permission changes, edits to prior reports or new execution service are required.

[Local verification and limits](../implementation-status.md#w4-menu-prerequisites) ·
[Reproduction](../../scripts/oss_ui/README.md#verify-menu-prerequisites)

# Inline orchestration snapshots

Root owns the response. Use one read-only snapshot in the user's language when it makes a decision easier. Prefer plain text for a single obvious result, even at L2/L3. Never delay a task ID, blocker or approval request for rendering. Do not emit a view on every poll. On a requested refresh, reuse the existing task IDs and authorized status tools. If fresh evidence is unavailable, label the last observation as stale.

## Source and layout

1. Start from the current acceptance ledger, existing [graph record](../assets/graph-record.md) if any, observed tool results and independent checks. No new tracking files, model calls or retro collection for UI. Label a proposed plan as a plan. Do not imply planned actors ran.
2. Label the snapshot by task and observed revision or time when known. Show topology and Root's coordination role once. Each workstream gets its concrete output, owner, prerequisites and observed state. Use short relative paths within scope. For a running external job, keep its full task ID available in the handoff. Distinguish the DSH job ID from a Codex agent ID.
3. Show acceptance separately with criterion, verifier, outcome and evidence. A completed worker does not imply a passed criterion. Keep failed, blocked, unrun and unknown visible. Preserve timed_out, cancelled and unknown job states. Never infer success from exit code alone, a heartbeat or lack of errors. An unknown job needs inspection before any retry.
4. Include only relevant, measured timing or usage. Keep Codex, DSH and JEV separate. Omit missing optional metrics. Never estimate progress from elapsed time or infer a runtime model from a role pin.

## Render

Use the host's installed `visualize` instructions and output location. Use the structure below for a compact view with two tabs when both execution and checks need inspection. Adapt the rows to the evidence. For a dependency-heavy plan show prerequisite → consumer and label verification separately. For an explicitly requested L0 visual show Root and actual evidence only.

Keep the verdict and any blocker visible outside the tabs. Use readable status words, keyboard controls and wrapping labels. Escape all dynamic text as text nodes or HTML entities. Never interpolate untrusted values into attributes, styles or scripts. Exclude prompts, credentials, private paths, raw logs and reasoning. No network calls, live polling, cancel, resume or patch actions inside the snapshot.

If the host cannot render inline, rendering fails, or the user disables UI, keep the same facts in a short response. For example, “Worker finished the parser. Root verified UTF-8. Timeout recovery is unrun because DSH was unavailable.” Never print unsupported host directives or raw HTML as a fallback.

## Layout example

Illustrative data only. Replace every value and localize labels. Use unique IDs per view.

```html
<section id="ao-summary">
  <h3>Parser · L1</h3>
  <p>Acceptance pending · Timeout recovery unrun</p>
  <div class="nav nav-pills" role="tablist" aria-label="Task details">
    <button class="nav-link active" type="button" id="ao-work" role="tab" aria-controls="ao-work-panel" aria-selected="true">Work</button>
    <button class="nav-link" type="button" id="ao-checks" role="tab" aria-controls="ao-check-panel" aria-selected="false">Verification</button>
  </div>
  <div id="ao-work-panel" role="tabpanel" aria-labelledby="ao-work">
    <p>DSH · Parser changes · Completed</p>
    <p>Root · Review and acceptance · Blocked</p>
  </div>
  <div id="ao-check-panel" role="tabpanel" aria-labelledby="ao-checks" hidden>
    <p>UTF-8 · Root · Pass · Encoding test passed</p>
    <p>Recovery · Root · Unrun · DSH unavailable</p>
  </div>
</section>
```

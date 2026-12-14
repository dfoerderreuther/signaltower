# Obsidian My Project Panel: workflow analysis

Date: 2026-12-14

Status: discussion proposal. No workflow or application changes have been approved.

## Summary

Workflow state currently lives in documents and agent instructions, while Signal Tower mainly moves files and starts nodes. Approval, readiness and task completion can disagree without the UI showing that clearly.

The analysis covered the project's configuration, generated reports, recent agent conversations and Signal Tower's routing code. The findings below describe the state observed during that read-only investigation.

## Findings

### Approval happens before publishing eligibility is checked

Seven of the twelve documents in the project's `inbox/approved-change-logs/` explicitly said NOT READY. Several contained zero eligible publication files.

Signal Tower's Approve action moves the document into the configured folder. It does not validate readiness or the publication manifest. The publisher subsequently reads the document and refuses.

This creates a misleading experience: approval succeeds in the interface, although the workflow already knows it cannot proceed.

Source: [`backend/app/inbox.py`, `apply_action`](../backend/app/inbox.py).

### Iterative changes invalidate earlier approvals

The Sessions work illustrates the cycle:

- The original Sessions feature produced a READY snapshot.
- Header changes and later table refinements modified some of the same files before publication.
- The original snapshot became stale. Later refinements were marked NOT READY because they depended on earlier uncommitted changes.

The publisher correctly refuses to include unreviewed changes. However, the process requires each small refinement to be independently committable while all refinements share one working tree. That fits quick iterative changes poorly.

At inspection time, the source repository contained commit `19a9043` (`session list`), with only version files dirty. Earlier overlap reports described previous states. These records should be visibly superseded instead of remaining actionable approvals.

### Authorization rules have accumulated contradictions

Older logs contain `publication_allowed: false`, even when they describe themselves as READY. Current prompts clarify that inbox approval authorizes scoped commit/push, but explicitly require regeneration of contradictory legacy logs.

Changing the instructions did not repair the existing review records. This explains another class of publishing refusal.

### Change is configured to create a file-based handoff

Change's instructions explicitly say:

> Do not implement or create change-request documents or inbox items.
>
> Handoff uses a JSON file watched by the board, not MCP tools.
>
> Never discover agents tools or call run_node.

The resulting route is:

```text
Change conversation
  -> JSON envelope
  -> file watcher
  -> Implementer
  -> implementation report
  -> Summarize Change Log
  -> change-log document
  -> inbox review
  -> Commit and Push Approved Changes
```

Recent history records unavailable MCP tools, a wrong watch location and unresolved `{file}` / `{content}` placeholders during setup. These were actual routing failures.

Signal Tower already has `run_node(..., prompt=...)`, but ordinary nodes are not automatically given the configuration assistant's MCP setup. The file watcher became a workaround for that capability gap.

Sources: the project's `.agentsproject/change/system.md` and `.agentsproject/direct-change-starts-implementer/`; Signal Tower's [`backend/app/mcp_server.py`](../backend/app/mcp_server.py) and [`backend/app/assistant.py`](../backend/app/assistant.py).

### A completed agent turn does not establish completed work

An agent can report that it is blocked and exit normally. Signal Tower still runs downstream `after` triggers.

In this project, implementation reports start both the summarizer and `dev-install.sh`. There is no structured outcome gate preventing a blocked report from continuing along that route.

Sources: [`backend/app/headless.py`](../backend/app/headless.py), [`backend/app/triggers.py`](../backend/app/triggers.py), and the project's `.agentsproject/implementation-report-starts-change-log/config.yaml`.

## Recommended project workflow

### Make quick changes direct

Use this route:

```text
Change conversation
  -> implement and test
  -> review current changes
  -> approve commit/push
```

Change could implement small changes itself. Delegation should be available when useful, with the instruction passed directly to Implementer. Neither route needs a user-facing handoff document.

Keep the formal change-request route for work that benefits from scope approval before implementation. Preserve final publishing approval unless the user explicitly chooses otherwise.

### Combine related refinements into one change set

"Add Sessions", "make it a table" and "animate its status" can accumulate into one reviewable result. Each refinement updates the pending review and supersedes its older snapshot. It should not create another independently publishable request.

Any change to the reviewed snapshot requires renewed approval. Superseding a review must not transfer its approval to changed content.

For unrelated work, initially serialize changes in the shared repository. Separate worktrees are a stronger later option.

## Recommended Signal Tower capabilities

| Capability | Intended behavior |
| --- | --- |
| Native prompt handoff | Provide a restricted dispatch-to-node capability with a durable run ID and delivery acknowledgement. Remove the need for JSON transport files and watcher setup. |
| Structured run outcomes | Represent `completed`, `blocked`, `failed` and `waiting_for_review`. Connections can require a particular outcome before proceeding. |
| First-class change sets | Associate requests, file changes and validation with one evolving unit. Show dependencies and superseded reviews. |
| Validated approval actions | Check readiness and snapshot freshness before enabling **Approve and publish**. Give blocked items an appropriate resolution action. |
| Deterministic publishing | Application code validates the captured patch and performs scoped Git operations. Approval records live in application state; agents explain changes and blockers. |

An approval should record who approved which snapshot and what action that authorizes. These facts should not depend on an agent interpreting paragraphs in Markdown. Markdown can remain an optional export.

Publishing must continue to exclude unrelated edits and reject stale snapshots. Tags and releases retain their separate authorization requirements. A failed operation must report whether staging, a local commit or a push occurred.

## Suggested priority

Start with direct quick-change execution, combined change sets and readiness-aware approval. These address the reported wasted time.

Then introduce durable handoffs and structured outcomes as reusable Signal Tower features. Keep snapshot checks and explicit push authorization; move their enforcement into the application so failures are visible before approval.

The target experience is: request a change, iterate on it, review the final diff once, then publish the exact approved result.

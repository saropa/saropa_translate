# PROPOSAL: Notify the owner when a waiting queued job starts

**Status: Open**

<!-- Status values: Open → Accepted → In Progress → Closed (or Declined) -->

Created: 2026-12-27
Type: Tooling

## Summary

When the owner queues a job in the Activity queue and leaves, there is no signal when that job actually starts. Add a notification that fires when a job the owner was waiting on moves from queued to running.

## Motivation

- A queued click or job can wait behind other jobs in the queue.
- A job can also wait on a PC condition: PC idle, the translation engine being free, or the graphics card being available.
- The owner has to keep returning to the Activity view to see whether the job has started. A job that stays queued for a long time looks the same as one that was never picked up.
- Relevant code: the queue lives in `scripts/.shared/daemon/`; the Activity view is `extension/src/screens/tabs/activity.ts`.

## Behavior

Requested behavior (not built):

- When a job the owner queued transitions from waiting to running, show a notification with the job name and a link to its row in the Activity view.
- Only jobs the owner queued in this way notify. Jobs started by the system do not.
- The notification is shown in the extension's normal notification surface, not a modal.
- Waiting reasons (queue position, idle, engine busy, graphics card busy) stay visible in the Activity row until the job starts. The notification does not replace them.
- Any failure to show the notification is reported in the Activity row where the job is listed, in plain words, with what to do.

## Alternatives Considered

- Keep the Activity view as the only signal. Rejected by the owner's motivation above: the owner must poll it.
- Send an email or desktop push. Not considered: it adds an external channel and a new dependency, which needs separate approval.

## Decision

Filed as a request; not built. The owner decided to file it now rather than build it now. No code changes are part of this report.

## Commits

- none (feature not started)

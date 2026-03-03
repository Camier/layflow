> **Note**: This README is for human developers. For AI agent context, see [AGENTS.md](./AGENTS.md).


# Backend Tools

Canonical Python CLI entrypoints for backend operations.

## Scope

- `run_workflow_headless.py`: validate/run/resume workflow JSON headlessly.
- `workflow_tui.py`: read-only ASCII workflow monitor with live and replay modes.
- `inspect_data_sources.py`: print resolved data/runtime wiring for diagnostics.

---

## Workflow TUI (`workflow_tui.py`)

Read-only ASCII terminal monitor for observing workflow execution state and event streams.

### Prerequisites

- `PYTHONPATH=.` is **required** for correct module resolution.
- Redis must be reachable (task state and event streams are stored in Redis).
- The target `task_id` must exist in the workflow event system.

### Live Mode

Real-time monitoring of an active workflow run.

```bash
PYTHONPATH=. python tools/workflow_tui.py --task-id <TASK_ID> --mode live
```

**Behavior:**
- Polls Redis for new events at configurable intervals (default: 1.0s).
- Displays node status, attempt count, duration, error messages, result excerpts, and sequence context.
- Auto-exits when workflow reaches terminal status (`completed`, `failed`, `canceled`, `cancelled`).
- Terminal is cleared and refreshed each poll cycle.

**Options:**
- `--task-id <TASK_ID>` (required): The workflow task ID to monitor.
- `--mode live`: Explicit live mode (default if omitted).
- `--poll-interval <SECONDS>`: Polling frequency (default: 1.0).
- `--from-seq <N>`: Start monitoring from sequence number N (for reconnect).

### Replay Mode

Step-through replay of completed or in-progress workflow event history.

```bash
PYTHONPATH=. python tools/workflow_tui.py --task-id <TASK_ID> --mode replay
```

**Behavior:**
- Reads all events from Redis stream and replays them sequentially.
- Each event step is rendered with configurable delay (default: 0.1s).
- Useful for post-mortem analysis and debugging event sequences.

**Options:**
- `--task-id <TASK_ID>` (required): The workflow task ID to replay.
- `--mode replay`: Enable replay mode.
- `--step-delay <SECONDS>`: Delay between event steps (default: 0.1).
- `--from-seq <N>`: Start replay from sequence boundary (skip events with seq <= N).

### Reconnect Option (`--from-seq`)

Resume monitoring or replay from a specific sequence number. Useful when:
- TUI was disconnected mid-run and you want to skip already-seen events.
- You want to analyze events starting from a known checkpoint.

```bash
# Reconnect live monitoring from seq 42
PYTHONPATH=. python tools/workflow_tui.py --task-id <TASK_ID> --mode live --from-seq 42

# Replay from seq 42 onwards
PYTHONPATH=. python tools/workflow_tui.py --task-id <TASK_ID> --mode replay --from-seq 42
```

### Read-Only Guardrail

The TUI is **strictly read-only**. It does **not** support workflow control actions.

```bash
# This command will FAIL with exit code 2
PYTHONPATH=. python tools/workflow_tui.py --task-id <TASK_ID> --mode live --control pause
```

**Output:**
```
read-only monitor: control actions are disabled in this TUI
```

**Exit code:** `2`

**Rationale:** The TUI is designed for observation only. Control actions (pause, resume, cancel) must be performed through the canonical API or CLI control paths, not through the TUI.

---

## Troubleshooting

### `ModuleNotFoundError: No module named 'app'`

**Cause:** `PYTHONPATH` is not set.

**Fix:**
```bash
PYTHONPATH=. python tools/workflow_tui.py --task-id <TASK_ID> --mode live
```

### Sequence Continuity Issues

**Symptom:** Events appear out of order or gaps in sequence numbers.

**Cause:** Events are written concurrently; sequence numbers may have gaps.

**Resolution:** The TUI handles sequence gaps gracefully. Use `--from-seq` to skip to a known boundary.

### Reconnect Shows Stale State

**Symptom:** After reconnect, old events are re-displayed.

**Cause:** `--from-seq` was not provided or set too low.

**Fix:** Use the last known sequence number from the previous TUI session's header line (`seq=N`).

### Resume Fingerprint Mismatch

**Symptom:** Workflow resume is rejected.

**Cause:** The workflow state fingerprint does not match the resume payload.

**Resolution:** This is expected behavior for invalid resume attempts. Use the correct resume payload with matching fingerprint. See `app/api/endpoints/workflow.py:89` for resume contract.

### TUI Hangs on Start

**Symptom:** TUI starts but shows no output.

**Cause:** Redis connection issue or task_id does not exist.

**Fix:**
1. Verify Redis is running: `redis-cli -p 6383 ping`
2. Verify task_id exists: `scripts/workflow_ctl.sh inspect <TASK_ID>`

---

## Related Documentation

- **Operator Flow:** `.sisyphus/drafts/workflow-canonical-operator-flow.md`
- **Verification Pack:** `.sisyphus/drafts/workflow-canonical-final-verification-pack.md`
- **Headless Wrapper:** `scripts/headless.sh`
- **Control Script:** `scripts/workflow_ctl.sh`
- **API Endpoints:** `app/api/endpoints/workflow.py`

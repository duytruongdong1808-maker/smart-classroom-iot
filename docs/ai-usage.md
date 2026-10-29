# AI Usage Declaration

Mandatory for the report. Every AI-written change was reviewed, built/tested and committed by a team member; commits carry `Co-Authored-By` trailers naming the tool.

| Tool / model | Used for | Files / sections affected | Human verification | Member |
|---|---|---|---|---|
| Claude Opus 5.5 (Claude Code) | Orchestration, API contract v1, board definition and pin map, review of all agent branches, Gateway UI (T10), Streamlit view (N06), staleness fix, docs | `docs/api-contract.md`, `docs/database-schema.md`, `docs/hardware.md`, `firmware/common/`, `gateway/ui/`, `dashboard/streamlit/` | firmware builds re-run, pytest re-run, UI exercised against gateway + simulator in a browser | |
| GPT-6.1 Terra (Codex CLI) | UNO #2 firmware (T06/T07/T08/T14) | `firmware/uno-control/` | `pio run -e dev -e ota` | |
| GPT-6.1 Terra (Codex CLI) | UNO #1 firmware, TinyML inference, low-power strategies (T04/T06, Topic 10) | `firmware/uno-sensor/` | `pio run` for dev/lowpower/collect | |
| GPT-6.1 Terra (Codex CLI) | Gateway backend, MQTT bridge, alerts, simulator (T08/T12/T13/N07) | `gateway/app/`, `tools/`, `tests/gateway/` | pytest, live run with simulator | |
| GPT-6.1 Terra (Codex CLI) | TinyML data/training/export, Isolation Forest worker (T05/T09) | `ai/`, `tests/ai/` | pytest, pipeline run (synthetic data only) | |
| GPT-6.1 Terra (Codex CLI) | Event detector, query helpers, CoreIOT/ThingsBoard configs (N06/T11-T13/N07) | `dashboard/event-detector/`, `coreiot/`, `thingsboard/`, `tests/dashboard/` | pytest, demo seeder | |
| GPT-6.1 Terra (Codex CLI) | Topic 10 research report and calculation tools | `research/topic10-low-power/` | pytest, manual review of sources | |

Not verified by anyone yet: behaviour on the real Yolo UNO boards, CoreIOT import, Telegram/SMTP delivery, Docker ThingsBoard. TinyML and anomaly scores are on SYNTHETIC data.

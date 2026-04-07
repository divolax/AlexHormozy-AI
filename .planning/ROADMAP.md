# Roadmap: Hormozi Advisor

**Defined:** 2026-04-06
**Granularity:** Standard
**Execution Mode:** Parallel where safe

## Phase Overview

| # | Phase | Goal | Requirements |
|---|-------|------|--------------|
| 1 | Foundation & Catalog | Create runnable project skeleton and video catalog pipeline | SRC-01, SRC-02, SRC-03, DEV-01, DEV-02 |
| 2 | Transcript Pipeline | Ingest transcripts with status tracking and retries | TRN-01, TRN-02, TRN-03, TRN-04 |
| 3 | Index Build | Chunk transcripts and persist searchable vector index | IDX-01, IDX-02, IDX-03, IDX-04 |
| 4 | Advisor Runtime | Build retrieval + answer generation with strict citations | AST-01, AST-02, AST-03, AST-04 |
| 5 | Validation & Delivery | Add smoke tests, optimize prompts/cost, finalize runbook | DEV-03 |
| 6 | Browser UI | Add reusable advisor core and local browser chat UI | UI-01, UI-02, UI-03, UI-04, DEV-04 |
| 7 | Telegram Bot | Add Telegram delivery channel over the same advisor core | TLG-01, TLG-02, TLG-03, DEV-05 |
| 8 | VPS Deployment & Memory | Deploy Telegram bot on a cheap VPS with durable user memory and repeatable ops | OPS-01, OPS-02, OPS-03, OPS-04, TLG-04 |
| 9 | Retrieval Foundations | Improve chunking and metadata so later quality upgrades have a stronger evidence layer | QLT-01, QLT-02, QLT-03 |
| 10 | Answer Protocol Upgrade | Make answers more operator-style, personalized, and clarification-aware without changing channel adapters | QLT-04, QLT-05 |
| 11 | Smarter Retrieval | Add hybrid retrieval, routing, and reranking on top of the richer index | QLT-06, QLT-07 |

## Phase Details

### Phase 1: Foundation & Catalog
Goal: Reach first deterministic data artifact (`videos.jsonl`) and repeatable local setup.

Success Criteria:
1. User can configure API keys via `.env`.
2. Running catalog script outputs latest 100 videos.
3. Output is deduplicated and stable between runs.
4. README setup steps work on Windows/Powershell.

### Phase 2: Transcript Pipeline
Goal: Convert video catalog into structured transcript corpus with reliability metadata.

Success Criteria:
1. Transcript pull works for videos with available subtitles.
2. Each transcript is persisted with timestamps.
3. Failures are logged with reason and status.
4. Retry/backoff reduces transient API failures.

### Phase 3: Index Build
Goal: Turn transcript corpus into high-quality retrieval index.

Success Criteria:
1. Chunking uses overlap and preserves source boundaries.
2. Metadata is attached to every chunk.
3. Chroma index is persisted locally and reloadable.
4. Rebuild process avoids duplicate chunk records.

### Phase 4: Advisor Runtime
Goal: Provide useful business answers backed by sources.

Success Criteria:
1. Query retrieves top-k relevant chunks with metadata.
2. Response style is concise, direct, metric-oriented.
3. Response includes at least 2 citations when available.
4. Low-confidence questions trigger explicit uncertainty message.

### Phase 5: Validation & Delivery
Goal: Ensure MVP is usable in real workflow tonight.

Success Criteria:
1. Smoke test covers ingest -> index -> ask path.
2. Runtime and cost metrics are visible in logs.
3. Known limitations are documented clearly.
4. Next-step backlog for v2 is captured.

### Phase 6: Browser UI
Goal: Expose the advisor through a local desktop browser UI without duplicating runtime logic.

Success Criteria:
1. Shared Q&A module can be used by CLI and browser UI.
2. Browser UI supports ask, mode switching, history, and source display.
3. UI runs locally from one PowerShell command.
4. Existing CLI behavior remains intact.
5. README documents the new launch path.

### Phase 7: Telegram Bot
Goal: Expose the same advisor through Telegram without forking retrieval or prompt logic.

Success Criteria:
1. Telegram bot runs locally in long polling mode.
2. Plain text messages and `/ask` both produce answers.
3. Per-chat mode switching works for `quick / standard / deep`.
4. Last-answer sources can be recalled with `/sources`.
5. CLI and browser UI keep working unchanged.

### Phase 8: VPS Deployment & Memory
Goal: Run the bot 24/7 on a cheap VPS with Postgres-backed memory and simple restoreable operations.

Success Criteria:
1. Bot runs from Docker Compose on a Linux VPS.
2. Telegram chat mode and last-session state survive restart/redeploy.
3. Postgres and Chroma data persist through container replacement.
4. Backup and restore steps are documented and testable.
5. Server layout can support additional small apps later.

Status:
- Completed on 2026-04-07.
- Live deploy verified on VPS `204.168.220.178`.
- Telegram bot runs in long polling mode from Docker.
- Russian Telegram UX, voice/audio transcription, Postgres-backed chat memory, and compact per-user profile memory are live.
- Deploy/runbook flow now explicitly requires Docker container verification, not only host file verification.

### Phase 9: Retrieval Foundations
Goal: Improve evidence quality with tighter chunking and richer metadata before adding more expensive retrieval or model logic.

Success Criteria:
1. Index build produces smaller, cleaner chunks by default.
2. Chunk metadata includes topic, source type, duration, publish date, and chunk-level signals.
3. Existing answer surfaces keep working after re-indexing.
4. The retrieval layer is ready for curated corpus expansion and smarter candidate selection.

Status:
- Started on 2026-04-07 from the live VPS baseline.
- Indexing work now includes richer chunk metadata and smaller default chunk targets.

### Phase 10: Answer Protocol Upgrade
Goal: Improve answer specificity with a stronger operator-style answer shape, targeted clarification behavior, and better use of saved user context.

Success Criteria:
1. `quick / standard / deep` answers follow stronger structured protocols.
2. Underspecified questions can trigger one targeted clarification instead of a generic answer.
3. Personalization uses saved business context without forking logic across adapters.
4. CLI, UI, and Telegram all keep using the same advisor core contract.

Status:
- Implemented on 2026-04-07 in the shared runtime layer.
- CLI, UI, and Telegram were updated only as thin adapters for clarification-aware responses.

### Phase 11: Smarter Retrieval
Goal: Improve evidence precision by combining dense retrieval with keyword retrieval, topic routing, and lightweight reranking.

Success Criteria:
1. Runtime retrieval is no longer dense-only.
2. Topic-aware routing can bias candidate selection toward the right business domain.
3. Final prompt context is assembled from reranked candidates, not raw dense top-k alone.
4. Retrieval precision improves without breaking the shared advisor core contract.

Status:
- Implemented on 2026-04-07 in `src/advisor_core.py`.
- Hybrid retrieval is live, but curated corpus expansion is currently blocked by YouTube `HTTP 429` on caption fetches for most new videos.
- Current focus is precision tuning and validation on the already successful transcript corpus.

## Dependency Order

1. Phase 1 -> required by all.
2. Phase 2 -> required by Phase 3.
3. Phase 3 -> required by Phase 4.
4. Phase 4 -> required by Phase 5.
5. Phase 4 -> required by Phase 6.
6. Phase 6 -> optional for Phase 7, but shared core from Phase 4 is required.
7. Phase 7 -> required by Phase 8.
8. Phase 9 -> required by Phases 10 and 11.
9. Phase 10 -> complements Phase 11 but does not block ingestion/index improvements.

---
*Last updated: 2026-04-07 after Phase 11 retrieval upgrades and validation updates*

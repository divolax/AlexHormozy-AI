# Requirements: Hormozi Advisor

**Defined:** 2026-04-06
**Core Value:** For any business question, return a practical answer grounded in real Hormozi video evidence (with citations) in under 10 seconds.

## v1 Requirements

### Source Catalog

- [ ] **SRC-01**: System can resolve channel identifier (handle/url/channel_id) to canonical channel_id.
- [ ] **SRC-02**: System can fetch latest 100 videos with title, publish date, and video URL.
- [ ] **SRC-03**: System stores deduplicated video catalog as JSONL.

### Transcript Ingestion

- [ ] **TRN-01**: System can fetch transcript via `youtube-transcript-api` for each cataloged video.
- [ ] **TRN-02**: System stores transcript segments with timestamps.
- [ ] **TRN-03**: System marks per-video ingest status (`ok`, `missing`, `failed`) with error reason.
- [ ] **TRN-04**: System supports retry/backoff for transient failures.

### Knowledge Index

- [ ] **IDX-01**: System chunks transcript text by token-like window (`~500`) with overlap (`~100`).
- [ ] **IDX-02**: Each chunk stores metadata: `video_id`, `title`, `url`, `start_sec`, `chunk_id`.
- [ ] **IDX-03**: System generates embeddings and persists local Chroma index.
- [ ] **IDX-04**: System can rebuild index incrementally without duplicate chunks.

### Assistant Runtime

- [ ] **AST-01**: System retrieves top relevant chunks for a user question.
- [ ] **AST-02**: System generates concise answer in “Hormozi-style” guidance tone without impersonation.
- [ ] **AST-03**: Every answer includes citations (`title + URL + timestamp`).
- [ ] **AST-04**: If context confidence is low, assistant explicitly says evidence is insufficient.

### Developer Experience

- [ ] **DEV-01**: Project has `.env.example` and clear setup instructions.
- [ ] **DEV-02**: Single-command scripts exist for ingest, index, and ask.
- [ ] **DEV-03**: Basic smoke test verifies retrieval and response path works.

## v2 Requirements

### Ingestion Enhancements

- **TRN-05**: Optional Whisper fallback pipeline for videos without transcript.
- **SRC-04**: Scheduled incremental sync for new channel uploads.

### Productization

- **UI-01**: Web chat UI with conversation history.
- **UI-02**: Telegram bot adapter.
- **OPS-01**: Usage analytics and cost tracking dashboard.

## Out of Scope

| Feature | Reason |
|---------|--------|
| Full model fine-tuning on all transcripts | Not needed for MVP; high time/cost |
| Realtime streaming transcription | Adds infrastructure complexity for low initial value |
| Paid multi-tenant SaaS auth/billing | Not needed before advisor quality validation |

## Traceability

| Requirement | Phase | Status |
|-------------|-------|--------|
| SRC-01 | Phase 1 | Pending |
| SRC-02 | Phase 1 | Pending |
| SRC-03 | Phase 1 | Pending |
| TRN-01 | Phase 2 | Pending |
| TRN-02 | Phase 2 | Pending |
| TRN-03 | Phase 2 | Pending |
| TRN-04 | Phase 2 | Pending |
| IDX-01 | Phase 3 | Pending |
| IDX-02 | Phase 3 | Pending |
| IDX-03 | Phase 3 | Pending |
| IDX-04 | Phase 3 | Pending |
| AST-01 | Phase 4 | Pending |
| AST-02 | Phase 4 | Pending |
| AST-03 | Phase 4 | Pending |
| AST-04 | Phase 4 | Pending |
| DEV-01 | Phase 1 | Pending |
| DEV-02 | Phase 1 | Pending |
| DEV-03 | Phase 5 | Pending |

**Coverage:**
- v1 requirements: 18 total
- Mapped to phases: 18
- Unmapped: 0

---
*Requirements defined: 2026-04-06*
*Last updated: 2026-04-06 after initial definition*

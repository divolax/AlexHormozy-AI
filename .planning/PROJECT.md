# Hormozi Advisor

## What This Is

Personal AI business advisor trained on Alex Hormozi public YouTube content via RAG (not model fine-tune).
The system ingests video metadata and transcripts, indexes knowledge, and answers business questions with source citations.
Primary user: founder/operator who wants direct, metric-focused business guidance.

## Core Value

For any business question, return a practical answer grounded in real Hormozi video evidence (with citations) in under 10 seconds.

## Requirements

### Validated

- [x] Acquire and normalize channel video catalog
- [x] Ingest transcripts with robust fallback handling
- [x] Build local vector index with metadata-rich chunks
- [x] Provide chat endpoint/CLI with retrieval + generation
- [x] Add local browser chat UI over the same advisor core
- [x] Add Telegram bot adapter over the same advisor core
- [x] Add cheap 24/7 VPS deployment with Postgres-backed Telegram memory
- [x] Enforce citation-first responses and uncertainty behavior
- [x] Keep first working version deployable in one evening
- [x] Add Russian-first Telegram UX with text, voice, and audio support
- [x] Add compact per-user memory with low token overhead

### Active

(No active requirements. Next work should start as a new scoped phase from the deployed baseline.)

### Out of Scope

- Full voice clone or deepfake persona - legal/reputation risk for MVP
- 100% channel backfill on day one - too slow/costly; start with last 100 videos
- Multi-user SaaS billing/admin - defer until assistant quality is validated

## Context

- Source domain: Alex Hormozi YouTube channel (public videos/transcripts).
- Execution mode: fast MVP first, then hardening.
- Preferred stack: Python, Chroma local, OpenAI API for embeddings + response.
- UI delivery: local browser app for desktop, no backend split for MVP.
- Bot delivery: Telegram long polling for fastest MVP.
- Language of use: RU/EN mixed queries.
- Key quality concern: avoid hallucinations and style-only imitation without evidence.
- Current deployment: live on one Ubuntu VPS with Docker Compose, Postgres, and persistent Chroma storage.
- Telegram UX state: Russian-first, supports text, voice messages, and audio files, responds in text.
- Memory strategy: rolling recent-history window plus heuristic structured user facts to keep token cost low.

## Constraints

- **Timeline**: MVP in one evening - strict scope control required.
- **Budget**: Low initial cost - use lightweight embedding model and transcript-first ingestion.
- **Compliance**: Use public data and provide source attribution; do not claim identity as Alex Hormozi.
- **Operations**: Must run locally on Windows/Powershell first.

## Key Decisions

| Decision | Rationale | Outcome |
|----------|-----------|---------|
| RAG over fine-tuning | Faster, cheaper, and easier to update with new videos | - Pending |
| Start with latest 100 videos | Reduces ingest time and cost for first usable version | - Pending |
| Transcript API first, Whisper fallback later | Minimum cost and complexity for MVP | - Pending |
| Citation-required answer format | Controls hallucinations and improves trust | - Pending |
| Shared advisor core for CLI/UI | Fastest path to browser UI and future Telegram adapter | Accepted |
| Gradio for local MVP | Faster local delivery than custom web stack and reliable enough for desktop chat | Accepted |
| Telegram via long polling | Simplest local bot runtime with minimal infra | Accepted |
| Docker Compose on single VPS | Lowest-ops way to host bot + Postgres + future demo services | Accepted |
| Postgres for Telegram memory | Durable per-user state with simple backups and future extensibility | Accepted |
| Heuristic user-fact extraction instead of extra LLM pass | Keeps per-message memory cost low while preserving useful continuity | Accepted |
| Verify deploys inside Docker, not only on the VPS filesystem | Prevents stale-image confusion and false-positive deploy checks | Accepted |

## Evolution

This document evolves at phase transitions and milestone boundaries.

After each phase transition:
1. Requirements invalidated? -> Move to Out of Scope with reason.
2. Requirements validated? -> Move to Validated with phase reference.
3. New requirements emerged? -> Add to Active.
4. Decisions to log? -> Add to Key Decisions.
5. "What This Is" still accurate? -> Update if drifted.

After each milestone:
1. Full review of all sections.
2. Core Value check - still the right priority?
3. Audit Out of Scope - reasons still valid?
4. Update Context with current state.

---
*Last updated: 2026-04-07 after completing deploy, Russian Telegram UX, voice input, and compact memory*

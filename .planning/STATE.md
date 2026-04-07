# STATE

## Project Reference

See: `.planning/PROJECT.md` (updated 2026-04-07)

**Core value:** For any business question, return practical, source-grounded business guidance quickly.
**Current focus:** Phase 11 retrieval precision upgrade on top of the deployed VPS baseline, after Phase 9 foundations and Phase 10 answer protocol changes.

## Current Status

- Initialized: yes
- Active phase: 11 - Smarter Retrieval
- Active milestone: MVP Tonight
- Blockers: curated transcript expansion is blocked by YouTube caption rate limits (`HTTP 429`) until a fresh `YOUTUBE_COOKIES_FILE` is provided or a paid fallback transcript path is used
- VPS status: deployed on `204.168.220.178`
- Telegram status: live in long polling with Russian UX and voice transcription
- Memory status: Postgres-backed session memory plus compact per-user profile facts are working
- Deployment status: Docker-based bot and Postgres verified both on host and inside container
- Validation status: live Telegram checks passed for text, voice, mode switching, sources, and persistent memory
- Retrieval upgrade status: Phase 9 foundations are wired in, Phase 10 answer protocol and clarification flow are implemented, and Phase 11 hybrid retrieval plus lightweight reranking are now wired into `src/advisor_core.py`

## Next Commands

1. Rebuild the Chroma index from the current successful transcript corpus after the latest topic-priority and reranking changes.
2. Validate that hybrid retrieval improves chunk precision and that citations remain stable across CLI, UI, and Telegram flows.
3. Resume curated transcript expansion only after restoring browser cookies or explicitly choosing a paid fallback path.
4. Keep deploy verification standard: host file, rebuilt container, in-container file, runtime logs.

---
*Last updated: 2026-04-07 after runtime smoke checks surfaced a YouTube 429 blocker on curated transcript expansion*

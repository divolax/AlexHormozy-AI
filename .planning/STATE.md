# STATE

## Project Reference

See: `.planning/PROJECT.md` (updated 2026-04-07)

**Core value:** For any business question, return practical, source-grounded business guidance quickly.
**Current focus:** Phase 8 completed. Project is deployed and stable on VPS; next work starts from new product requirements.

## Current Status

- Initialized: yes
- Active phase: none
- Active milestone: MVP Tonight
- Blockers: none
- VPS status: deployed on `204.168.220.178`
- Telegram status: live in long polling with Russian UX and voice transcription
- Memory status: Postgres-backed session memory plus compact per-user profile facts are working
- Deployment status: Docker-based bot and Postgres verified both on host and inside container
- Validation status: live Telegram checks passed for text, voice, mode switching, sources, and persistent memory

## Next Commands

1. Start the next feature phase from current deployed baseline.
2. Tune fact extraction heuristics only if low-value facts start accumulating in real usage.
3. Keep deploy verification standard: host file, rebuilt container, in-container file, runtime logs.

---
*Last updated: 2026-04-07 after deploying compact Telegram memory to VPS*

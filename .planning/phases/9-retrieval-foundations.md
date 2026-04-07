# Phase 9: Retrieval Foundations

## Goal

Improve answer specificity by strengthening the retrieval layer before any selective model upgrade.

## Scope

- tighten chunk sizing toward smaller, cleaner semantic windows
- enrich chunk metadata with topic, source, duration, and publish signals
- preserve timestamped citations and existing delivery channels
- keep runtime cost close to the current production baseline

## Success Criteria

1. Index build emits richer chunk metadata suitable for routing and filtering.
2. Default chunking moves from coarse windows toward cleaner idea-sized chunks.
3. CLI, UI, and Telegram continue to work against the rebuilt index without prompt-layer regressions.
4. The project is ready for the next Phase 9 steps: curated corpus expansion and smarter retrieval selection.

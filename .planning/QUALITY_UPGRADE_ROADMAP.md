# Quality Upgrade Roadmap

## Purpose

This document captures the next-stage quality upgrade plan for Hormozi Advisor after the initial VPS deployment, Telegram launch, voice input, and persistent memory work.

Use this as the canonical context file for future chats focused on improving answer quality, Hormozi-style specificity, and personalization.

Current deployed baseline:

- browser UI is implemented
- Telegram bot is implemented and live on VPS
- Russian-first Telegram UX is live
- voice and audio transcription are live
- Postgres-backed session memory is live
- compact per-user fact memory is live
- current RAG quality is acceptable but still often feels too generic

## Core Diagnosis

The main quality problem is not just the model.

Current bottlenecks:

1. Corpus coverage is too small.
   - `src/ingest_videos.py` defaults to only the latest `100` videos.
   - Many useful Hormozi frameworks likely never enter the index.

2. Retrieval is too simple.
   - Current runtime is dense-only Chroma retrieval.
   - No hybrid retrieval.
   - No reranking.
   - No query decomposition.
   - No domain routing.

3. Prompt protocol is too general.
   - The assistant is asked to be practical and metric-oriented.
   - It is not strongly forced to reason through Hormozi-style business frameworks.
   - This makes answers feel like strong generic ChatGPT answers with citations rather than a specialized operator-marketer advisor.

4. Personalization is still shallow.
   - Memory stores user facts and recent history.
   - But the answer strategy is not yet deeply adapted by business type, stage, bottleneck, or acquisition model.

## Strategic Principle

Quality should be improved in this order:

1. retrieval quality
2. answer protocol
3. curated corpus expansion
4. selective model upgrade

Do not start by indexing all `4000` videos or switching every mode to an expensive model.

That would increase cost and noise before fixing the higher-leverage bottlenecks.

## Upgrade Tracks

### Track A: Minimal Cost Growth

Goal:
Improve quality significantly while keeping per-message runtime cost close to the current baseline.

Main changes:

1. Expand the corpus from `100` to roughly `500-1000` strong long-form videos.
   - Prefer high-signal long videos, podcasts, key lectures, strategy-heavy content.
   - Exclude shorts, duplicates, low-information clips, and recycled highlights.

2. Improve chunking.
   - Replace the current coarse chunking strategy with smaller, more semantically coherent chunks.
   - Target range: roughly `220-320` tokens per chunk.
   - Keep overlap, but optimize for idea boundaries instead of only token budget.

3. Enrich metadata during indexing.
   - Add topic/domain labels when possible.
   - Candidate taxonomy:
     - `offer`
     - `pricing`
     - `lead_gen`
     - `sales`
     - `retention`
     - `fulfillment`
     - `hiring`
     - `incentives`
     - `cash_flow`
     - `service_business`
     - `saas`
     - `local_business`
   - Also capture:
     - source type
     - publish date if available
     - duration bucket if available

4. Rewrite the answer protocol.
   - Force a more operator-style structure:
     1. identify the bottleneck
     2. choose the relevant framework
     3. explain the reasoning
     4. provide prioritized actions
     5. define metrics / what to watch
     6. cite sources

5. Add controlled clarification behavior.
   - If the user question is too underspecified, the bot should ask one targeted clarifying question instead of producing a generic answer.
   - Only do this when missing context materially affects answer quality.

Expected outcome:

- noticeably more specific and useful answers
- stronger connection to real Hormozi thinking
- low incremental runtime cost

### Track B: Medium Cost Growth

Goal:
Make retrieval materially smarter and improve the precision of evidence selection.

Main changes:

1. Add hybrid retrieval.
   - Combine dense retrieval with keyword or BM25-style retrieval.
   - Merge candidate sets before final selection.

2. Add reranking.
   - Retrieve a broader candidate set, for example `20-40` chunks.
   - Rerank those candidates.
   - Send only the best final evidence into the answer prompt.

3. Add query decomposition for deeper mode.
   - In `deep`, split broad questions into subquestions.
   - Retrieve evidence for each subquestion.
   - Synthesize one structured answer from the combined evidence.

4. Add domain routing.
   - Route question classes toward topic-specific retrieval.
   - Example:
     - pricing questions prioritize pricing/offer materials
     - acquisition questions prioritize lead gen and sales materials
     - retention questions prioritize fulfillment/retention materials

5. Improve personalization logic.
   - Use memory not just for continuity.
   - Adapt answer framing to:
     - business model
     - stage
     - audience
     - current bottleneck

Expected outcome:

- better evidence quality
- less irrelevant context
- stronger feeling of talking to a specialized advisor

### Track C: Maximum Cost Growth

Goal:
Approach a premium, highly specialized advisor experience.

Main changes:

1. Expand corpus more aggressively.
   - Move beyond `1000` and potentially toward the full available corpus.
   - Only after taxonomy, filtering, and deduplication are mature enough.

2. Add a multi-stage answer pipeline.
   - retrieval
   - rerank
   - strategist draft
   - critic or reviewer pass
   - final answer

3. Add a canonical principles layer.
   - Build a structured internal knowledge layer for recurring Hormozi frameworks.
   - Candidate principle groups:
     - offer creation
     - value equation
     - acquisition systems
     - sales process
     - pricing logic
     - retention and ascension
     - hiring and incentives
     - operator metrics

4. Add hierarchical retrieval.
   - topic selection
   - source selection
   - chunk selection

5. Add evaluation harness.
   - Create a benchmark set of real user questions.
   - Score answer quality, specificity, usefulness, and citation quality over time.

Expected outcome:

- maximum quality potential
- much stronger Hormozi-like reasoning style
- highest complexity and runtime cost

## Recommended Execution Order

This is the recommended sequence for implementation.

### Phase 9: Retrieval Foundations

Priority: highest ROI

Scope:

- expand corpus to `500-1000` curated long-form videos
- improve chunking quality
- enrich chunk metadata
- keep current runtime model for now

Why first:

- better retrieval gives the biggest quality lift per dollar
- it improves every answer mode

### Phase 10: Answer Protocol and Personalization

Priority: highest UX impact after retrieval

Scope:

- redesign the answer prompt/protocol
- add explicit bottleneck + framework + metrics structure
- add clarification behavior for underspecified questions
- make personalization depend on stored business facts

Why second:

- this is what turns evidence into a more distinctive advisor voice
- it reduces generic answers without requiring expensive model changes

### Phase 11: Smarter Retrieval

Priority: medium-to-high ROI

Scope:

- hybrid retrieval
- reranking
- query decomposition for `deep`
- domain routing

Why third:

- this is the biggest precision upgrade after the corpus and protocol are improved

### Phase 12: Selective Model Upgrade

Priority: only after retrieval upgrades

Scope:

- keep `quick` and likely `standard` on a cheaper model
- consider upgrading `deep` only to a stronger model
- use the stronger model as a synthesis layer, not as a fix for weak retrieval

Why fourth:

- model upgrades help most once the evidence pipeline is already strong

## Concrete Implementation Ideas

### Retrieval / Indexing

- update `src/ingest_videos.py` to support broader curated ingest workflows
- update `src/build_index.py` to produce richer metadata and better chunks
- consider adding a separate preprocessing step that classifies transcript chunks into topic buckets
- preserve timestamped citations as a hard requirement

### Advisor Runtime

- refactor `src/advisor_core.py` so retrieval and synthesis can evolve independently
- separate:
  - query preparation
  - candidate retrieval
  - reranking
  - prompt assembly
  - final synthesis
- keep CLI, browser UI, and Telegram bot as thin clients over the shared core

### Personalization

- use structured user facts to adapt answer framing
- decide when to ask a clarifying question instead of forcing a broad answer
- preserve source-grounding as the authority layer

## Cost Guidance

### Minimal growth

- cheapest high-impact path
- corpus expansion cost increases mainly during ingestion/indexing, not every chat message
- runtime cost stays near current baseline

### Medium growth

- adds reranking and extra retrieval logic
- per-query cost rises moderately
- often the best quality/cost tradeoff

### Maximum growth

- highest quality ceiling
- highest engineering complexity
- highest runtime cost

## Non-Goals

These should not be the first move:

- indexing all `4000` videos immediately
- replacing every mode with an expensive frontier model
- relying on style prompting alone to imitate Hormozi thinking

## Recommended Starting Point For The Next Chat

When resuming this work in a future chat, reference this file and start with:

1. Phase 9 planning
2. curated corpus expansion strategy
3. chunking and metadata redesign
4. retrieval quality improvements before model upgrades

Suggested resume note:

`Use .planning/QUALITY_UPGRADE_ROADMAP.md as the canonical context for the next quality-improvement phase. Start from Phase 9.`

# Phase 11: Smarter Retrieval

## Goal

Improve evidence precision by combining dense retrieval with lightweight keyword retrieval, domain routing, and reranking inside the shared advisor core.

## Scope

- add hybrid candidate retrieval: Chroma dense + local keyword overlap over chunk catalog
- route retrieval toward topic metadata when the question implies a clear business domain
- add lightweight reranking before prompt assembly
- preserve the same advisor core contract for CLI, UI, and Telegram

## Success Criteria

1. Retrieval is no longer dense-only at runtime.
2. Topic-aware routing can bias candidate selection toward pricing, offers, lead gen, sales, retention, fulfillment, and cash flow.
3. Final prompt context is built from reranked candidates rather than raw dense top-k only.
4. Existing delivery channels keep working without adapter-level retrieval duplication.

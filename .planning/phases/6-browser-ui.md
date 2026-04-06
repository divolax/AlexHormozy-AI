# Phase 6: Browser UI

## Goal

Ship a local browser chat UI on top of the existing advisor runtime without breaking CLI usage.

## Scope

- Extract reusable Q&A core from `src.ask`.
- Add desktop-friendly local browser chat.
- Keep `quick / standard / deep`.
- Show cited sources with timestamped links.
- Add one-command local UI launcher.
- Update docs and project guidance.

## Success Criteria

1. CLI still works via `python -m src.ask`.
2. Browser UI starts locally from one PowerShell command.
3. User can ask questions, switch mode, and see conversation history.
4. Sources are visible with timestamps and clickable links.
5. Architecture is ready for another adapter like Telegram.

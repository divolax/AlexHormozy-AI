from __future__ import annotations

import argparse
from functools import lru_cache

import gradio as gr

from src.advisor_core import AskResult, HormoziAdvisor, MODE_CONFIG, SourceRef


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run local browser UI for Hormozi Advisor.")
    parser.add_argument("--host", default="127.0.0.1", help="Host to bind.")
    parser.add_argument("--port", type=int, default=7860, help="Port to bind.")
    parser.add_argument("--collection", default="hormozi", help="Chroma collection name.")
    parser.add_argument("--persist-dir", default=".chroma", help="Chroma persist directory.")
    parser.add_argument("--share", action="store_true", help="Expose via Gradio share link.")
    return parser.parse_args()


@lru_cache(maxsize=4)
def get_advisor(collection: str, persist_dir: str) -> HormoziAdvisor:
    return HormoziAdvisor(collection_name=collection, persist_dir=persist_dir)


def render_sources_markdown(sources: list[SourceRef], needs_clarification: bool = False) -> str:
    if needs_clarification:
        return "_No sources yet. Waiting for one clarifying detail before retrieval._"
    if not sources:
        return "_Sources will appear here after the first answer._"
    return "\n".join(
        f"- [{source.title} @ {source.timestamp}]({source.url})"
        + (f"  `distance {source.distance:.4f}`" if source.distance is not None else "")
        for source in sources
    )


def build_reply(result: AskResult, source_markdown: str) -> str:
    if result.needs_clarification:
        return f"{result.answer}\n\nMode: `{result.mode}`\n\nWaiting for one detail before pulling sources."

    confidence_note = (
        "\n\nLow-confidence retrieval. Treat this as directional and verify against the cited clips."
        if result.low_confidence
        else ""
    )
    return f"{result.answer}\n\nMode: `{result.mode}`{confidence_note}\n\nSources:\n{source_markdown}"


def submit_question(
    question: str,
    mode: str,
    history: list[dict[str, str]] | None,
    collection: str,
    persist_dir: str,
) -> tuple[list[dict[str, str]], str, list[dict[str, str]], str]:
    if not question.strip():
        raise gr.Error("Enter a question first.")

    advisor = get_advisor(collection, persist_dir)
    result = advisor.ask(question=question, mode_name=mode)
    source_markdown = render_sources_markdown(result.sources, needs_clarification=result.needs_clarification)
    reply = build_reply(result, source_markdown)

    updated_history = list(history or [])
    updated_history.append({"role": "user", "content": question.strip()})
    updated_history.append({"role": "assistant", "content": reply})

    return updated_history, "", updated_history, source_markdown


def clear_chat() -> tuple[list[dict[str, str]], list[dict[str, str]], str]:
    empty: list[dict[str, str]] = []
    return empty, empty, render_sources_markdown([])


APP_THEME = gr.themes.Soft(
    primary_hue="slate",
    secondary_hue="blue",
    neutral_hue="zinc",
)

APP_CSS = """
    .app-shell { max-width: 1280px; margin: 0 auto; }
    .title-block { margin-bottom: 0.25rem; }
    .chat-panel { min-height: 70vh; }
    .sources-panel { border-left: 1px solid #d4d4d8; padding-left: 12px; }
    .mode-note { color: #52525b; font-size: 0.95rem; }
    footer { display: none !important; }
    """

def build_app(collection: str, persist_dir: str) -> gr.Blocks:
    with gr.Blocks(title="Hormozi Advisor") as app:
        history_state = gr.State([])
        collection_state = gr.State(collection)
        persist_dir_state = gr.State(persist_dir)

        with gr.Column(elem_classes=["app-shell"]):
            gr.Markdown(
                """
                # Hormozi Advisor
                Local RAG chat over Alex Hormozi transcripts with an optional clearly labeled model-knowledge layer.
                """,
                elem_classes=["title-block"],
            )
            gr.Markdown(
                "Modes: `quick` for cheapest answers, `standard` for default use, `deep` for more retrieval depth.",
                elem_classes=["mode-note"],
            )

            with gr.Row():
                with gr.Column(scale=7, elem_classes=["chat-panel"]):
                    chatbot = gr.Chatbot(
                        label="Dialog",
                        height=680,
                        placeholder="Ask a question to start the dialog.",
                    )
                    with gr.Row():
                        question = gr.Textbox(
                            label="Question",
                            placeholder="Ask a business question...",
                            lines=3,
                            scale=6,
                        )
                        mode = gr.Radio(
                            label="Mode",
                            choices=list(MODE_CONFIG.keys()),
                            value="standard",
                            scale=2,
                        )
                    with gr.Row():
                        ask_button = gr.Button("Ask", variant="primary")
                        clear_button = gr.Button("Clear")
                with gr.Column(scale=4, elem_classes=["sources-panel"]):
                    sources = gr.Markdown(value=render_sources_markdown([]))
                    gr.Markdown("Each source links directly to the cited video timestamp.")

        ask_button.click(
            fn=submit_question,
            inputs=[question, mode, history_state, collection_state, persist_dir_state],
            outputs=[chatbot, question, history_state, sources],
        )
        question.submit(
            fn=submit_question,
            inputs=[question, mode, history_state, collection_state, persist_dir_state],
            outputs=[chatbot, question, history_state, sources],
        )
        clear_button.click(
            fn=clear_chat,
            outputs=[chatbot, history_state, sources],
        )

    return app


def main() -> None:
    args = parse_args()
    app = build_app(collection=args.collection, persist_dir=args.persist_dir)
    app.launch(
        server_name=args.host,
        server_port=args.port,
        share=args.share,
        inbrowser=True,
        theme=APP_THEME,
        css=APP_CSS,
    )


if __name__ == "__main__":
    main()

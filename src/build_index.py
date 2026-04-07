from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import chromadb
import tiktoken
from openai import OpenAI

from src.common import read_jsonl, write_jsonl
from src.content_taxonomy import classify_topics, duration_bucket, infer_source_type, rank_topics
from src.settings import get_optional_env, get_required_env


@dataclass
class Chunk:
    id: str
    text: str
    metadata: dict[str, Any]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build local Chroma index from transcripts.")
    parser.add_argument("--input", default="data/transcripts.jsonl", help="Input transcripts JSONL.")
    parser.add_argument("--chunks-output", default="data/chunks.jsonl", help="Output chunks JSONL.")
    parser.add_argument("--persist-dir", default=".chroma", help="Chroma persist directory.")
    parser.add_argument("--collection", default="hormozi", help="Chroma collection name.")
    parser.add_argument("--chunk-size", type=int, default=260, help="Target chunk size in tokens.")
    parser.add_argument("--min-chunk-size", type=int, default=220, help="Minimum chunk size in tokens.")
    parser.add_argument("--max-chunk-size", type=int, default=320, help="Maximum chunk size in tokens.")
    parser.add_argument("--overlap", type=int, default=60, help="Chunk overlap in tokens.")
    parser.add_argument("--embedding-batch", type=int, default=64, help="Embedding batch size.")
    parser.add_argument("--reset", action="store_true", help="Reset collection before indexing.")
    return parser.parse_args()


def token_count(encoding: tiktoken.Encoding, text: str) -> int:
    return len(encoding.encode(text))


def is_sentence_boundary(text: str) -> bool:
    return text.rstrip().endswith((".", "!", "?", '"', "'"))


def serialize_topics(topics: list[str]) -> str:
    return ",".join(topics)


def normalize_topics(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    if isinstance(value, str):
        return [item.strip() for item in value.split(",") if item.strip()]
    return []


def merge_topics(*topic_lists: list[str], limit: int = 6) -> list[str]:
    merged: list[str] = []
    seen: set[str] = set()
    for topic_list in topic_lists:
        for topic in topic_list:
            normalized = str(topic).strip()
            if not normalized or normalized in seen:
                continue
            merged.append(normalized)
            seen.add(normalized)
            if len(merged) >= limit:
                return merged
    return merged


def build_chunk_metadata(
    record: dict[str, Any],
    selected: list[dict[str, Any]],
    chunk_id: str,
    chunk_index: int,
    chunk_text: str,
    chunk_token_count: int,
) -> dict[str, Any]:
    start_sec = float(selected[0].get("start", 0.0))
    last_segment = selected[-1]
    end_sec = float(last_segment.get("start", 0.0)) + float(last_segment.get("duration", 0.0))
    duration_sec = int(record.get("duration_sec", 0) or 0)
    title = str(record.get("title", ""))
    description = str(record.get("description", ""))
    record_topics = normalize_topics(record.get("topic_labels")) or rank_topics(
        title,
        description,
        str(record.get("text", "")),
        limit=6,
    )
    chunk_topics = rank_topics(chunk_text, title, description, limit=6)
    topics = merge_topics(chunk_topics, record_topics)
    topic_primary = chunk_topics[0] if chunk_topics else (record_topics[0] if record_topics else "")

    return {
        "video_id": record["video_id"],
        "title": title,
        "url": record.get("url", ""),
        "published_at": record.get("published_at", ""),
        "channel_title": record.get("channel_title", ""),
        "start_sec": start_sec,
        "end_sec": end_sec,
        "chunk_id": chunk_id,
        "chunk_index": chunk_index,
        "chunk_token_count": chunk_token_count,
        "segment_count": len(selected),
        "duration_sec": duration_sec,
        "duration_bucket": record.get("duration_bucket", "") or duration_bucket(duration_sec),
        "source_type": record.get("source_type", "") or infer_source_type(title, description, duration_sec),
        "topic_labels": serialize_topics(topics),
        "topic_primary": topic_primary,
        "record_topic_labels": serialize_topics(record_topics),
        "chunk_topic_labels": serialize_topics(chunk_topics),
        "provider": record.get("provider", ""),
        "transcript_source": record.get("transcript_source", ""),
        "corpus_source": record.get("corpus_source", ""),
        "merge_policy": record.get("merge_policy", ""),
        "merge_overlap": bool(record.get("merge_overlap", False)),
        "merge_reason": record.get("merge_reason", ""),
    }


def chunk_segments(
    record: dict[str, Any],
    encoding: tiktoken.Encoding,
    chunk_size: int,
    min_chunk_size: int,
    max_chunk_size: int,
    overlap: int,
) -> list[Chunk]:
    segments: list[dict[str, Any]] = record.get("segments", [])
    if not segments:
        return []

    tokens_per_segment = [max(1, token_count(encoding, seg.get("text", ""))) for seg in segments]

    chunks: list[Chunk] = []
    start_index = 0
    chunk_index = 0

    while start_index < len(segments):
        end_index = start_index
        running_tokens = 0

        while end_index < len(segments):
            next_tokens = tokens_per_segment[end_index]
            projected_tokens = running_tokens + next_tokens
            if end_index > start_index and projected_tokens > max_chunk_size:
                break

            running_tokens = projected_tokens
            end_index += 1
            segment_text = str(segments[end_index - 1].get("text", ""))

            if running_tokens >= chunk_size and is_sentence_boundary(segment_text):
                break
            if running_tokens >= max_chunk_size:
                break
            if running_tokens >= min_chunk_size and end_index < len(segments):
                next_segment_text = str(segments[end_index].get("text", ""))
                if is_sentence_boundary(segment_text) and next_segment_text[:1].isupper():
                    break
            if running_tokens >= chunk_size and end_index >= len(segments):
                break

        selected = segments[start_index:end_index]
        text = " ".join(seg.get("text", "") for seg in selected).strip()
        if text:
            video_id = record["video_id"]
            chunk_id = f"{video_id}:{chunk_index:05d}"
            chunk_token_count = sum(tokens_per_segment[start_index:end_index])
            chunks.append(
                Chunk(
                    id=chunk_id,
                    text=text,
                    metadata=build_chunk_metadata(
                        record,
                        selected,
                        chunk_id,
                        chunk_index,
                        text,
                        chunk_token_count,
                    ),
                )
            )
            chunk_index += 1

        if end_index >= len(segments):
            break

        backtrack_tokens = 0
        next_start = end_index
        while next_start > start_index and backtrack_tokens < overlap:
            next_start -= 1
            backtrack_tokens += tokens_per_segment[next_start]

        start_index = end_index if next_start == start_index else next_start

    return chunks


def batched(items: list[Any], size: int) -> list[list[Any]]:
    return [items[index : index + size] for index in range(0, len(items), size)]


def main() -> None:
    args = parse_args()
    if args.min_chunk_size > args.chunk_size:
        raise ValueError("--min-chunk-size must be <= --chunk-size")
    if args.chunk_size > args.max_chunk_size:
        raise ValueError("--chunk-size must be <= --max-chunk-size")

    transcripts = read_jsonl(args.input)
    ok_records = [row for row in transcripts if row.get("status") == "ok" and row.get("segments")]
    if not ok_records:
        raise ValueError("No transcript records with status=ok found.")

    encoding = tiktoken.get_encoding("cl100k_base")

    all_chunks: list[Chunk] = []
    for record in ok_records:
        all_chunks.extend(
            chunk_segments(
                record,
                encoding,
                args.chunk_size,
                args.min_chunk_size,
                args.max_chunk_size,
                args.overlap,
            )
        )

    if not all_chunks:
        raise ValueError("No chunks generated from transcripts.")

    write_jsonl(
        args.chunks_output,
        [{"id": chunk.id, "text": chunk.text, **chunk.metadata} for chunk in all_chunks],
    )

    chroma_client = chromadb.PersistentClient(path=args.persist_dir)
    if args.reset:
        try:
            chroma_client.delete_collection(args.collection)
        except Exception:
            pass

    collection = chroma_client.get_or_create_collection(
        name=args.collection,
        metadata={"hnsw:space": "cosine"},
    )

    openai_client = OpenAI(api_key=get_required_env("OPENAI_API_KEY"))
    embedding_model = get_optional_env("EMBEDDING_MODEL", "text-embedding-3-small")

    for batch in batched(all_chunks, args.embedding_batch):
        texts = [item.text for item in batch]
        ids = [item.id for item in batch]
        metadatas = [item.metadata for item in batch]

        embedding_resp = openai_client.embeddings.create(model=embedding_model, input=texts)
        vectors = [row.embedding for row in embedding_resp.data]

        collection.upsert(
            ids=ids,
            embeddings=vectors,
            documents=texts,
            metadatas=metadatas,
        )

    print(f"Indexed chunks: {len(all_chunks)}")
    print(f"Collection: {args.collection}")
    print(f"Persist dir: {Path(args.persist_dir).resolve()}")


if __name__ == "__main__":
    main()

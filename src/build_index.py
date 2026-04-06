from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import chromadb
import tiktoken
from openai import OpenAI

from src.common import read_jsonl, write_jsonl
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
    parser.add_argument("--chunk-size", type=int, default=500, help="Chunk size in tokens.")
    parser.add_argument("--overlap", type=int, default=100, help="Chunk overlap in tokens.")
    parser.add_argument("--embedding-batch", type=int, default=64, help="Embedding batch size.")
    parser.add_argument("--reset", action="store_true", help="Reset collection before indexing.")
    return parser.parse_args()


def token_count(encoding: tiktoken.Encoding, text: str) -> int:
    return len(encoding.encode(text))


def chunk_segments(record: dict[str, Any], encoding: tiktoken.Encoding, chunk_size: int, overlap: int) -> list[Chunk]:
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
            if end_index > start_index and running_tokens + next_tokens > chunk_size:
                break
            running_tokens += next_tokens
            end_index += 1
            if running_tokens >= chunk_size:
                break

        selected = segments[start_index:end_index]
        text = " ".join(seg.get("text", "") for seg in selected).strip()
        if text:
            start_sec = float(selected[0].get("start", 0.0))
            video_id = record["video_id"]
            chunk_id = f"{video_id}:{chunk_index:05d}"
            chunks.append(
                Chunk(
                    id=chunk_id,
                    text=text,
                    metadata={
                        "video_id": video_id,
                        "title": record.get("title", ""),
                        "url": record.get("url", ""),
                        "start_sec": start_sec,
                        "chunk_id": chunk_id,
                    },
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

    transcripts = read_jsonl(args.input)
    ok_records = [row for row in transcripts if row.get("status") == "ok" and row.get("segments")]
    if not ok_records:
        raise ValueError("No transcript records with status=ok found.")

    encoding = tiktoken.get_encoding("cl100k_base")

    all_chunks: list[Chunk] = []
    for record in ok_records:
        all_chunks.extend(chunk_segments(record, encoding, args.chunk_size, args.overlap))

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

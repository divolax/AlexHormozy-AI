from __future__ import annotations

from copy import deepcopy
from dataclasses import asdict
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import stat
from typing import Any

import chromadb

from src.advisor_core import HormoziAdvisor, MODE_CONFIG
from src.common import ensure_parent_dir, read_jsonl, write_jsonl

DEFAULT_ACTIVE_COLLECTION = "hormozi"
DEFAULT_MIXED_COLLECTION = "hormozi_mixed_trial"
DEFAULT_PAID_INPUT = "data/transcripts.jsonl"
DEFAULT_FREE_INPUT = "data/transcripts.free1000.jsonl"
DEFAULT_MERGED_OUTPUT = "data/transcripts.merged.jsonl"
DEFAULT_BASELINE_CHUNKS = "data/chunks.jsonl"
DEFAULT_MERGED_CHUNKS = "data/chunks.merged.jsonl"
DEFAULT_SNAPSHOT_ROOT = "data/snapshots"
DEFAULT_EVAL_OUTPUT = "data/evals/hormozi_mixed_trial.report.json"
DEFAULT_BENCHMARK_PATH = "benchmarks/hormozi_manual_eval.jsonl"
CANONICAL_POLICY_FREE_FIRST = "free_first"


def utc_timestamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%SZ")


def utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def path_text(path: str | Path) -> str:
    return str(Path(path).resolve())


def make_read_only(path: Path) -> None:
    try:
        current_mode = path.stat().st_mode
        path.chmod(current_mode & ~stat.S_IWRITE)
    except OSError:
        pass


def load_json(path: str | Path) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def dump_json(path: str | Path, payload: Any, *, read_only: bool = False) -> None:
    file_path = Path(path)
    ensure_parent_dir(file_path)
    file_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if read_only:
        make_read_only(file_path)


def copy_snapshot_file(source: str | Path, destination: str | Path) -> Path:
    source_path = Path(source)
    destination_path = Path(destination)
    ensure_parent_dir(destination_path)
    shutil.copy2(source_path, destination_path)
    make_read_only(destination_path)
    return destination_path


def transcript_rows_stats(rows: list[dict[str, Any]]) -> dict[str, Any]:
    ok_count = sum(1 for row in rows if row.get("status") == "ok")
    missing_count = sum(1 for row in rows if row.get("status") == "missing")
    failed_count = sum(1 for row in rows if row.get("status") == "failed")
    ok_with_segments = sum(1 for row in rows if has_usable_transcript(row))
    video_ids = [str(row.get("video_id", "")).strip() for row in rows if str(row.get("video_id", "")).strip()]
    return {
        "rows": len(rows),
        "unique_video_ids": len(set(video_ids)),
        "ok": ok_count,
        "missing": missing_count,
        "failed": failed_count,
        "ok_with_segments": ok_with_segments,
    }


def has_usable_transcript(row: dict[str, Any] | None) -> bool:
    if row is None:
        return False
    segments = row.get("segments")
    return row.get("status") == "ok" and isinstance(segments, list) and bool(segments)


def quality_key(row: dict[str, Any] | None, *, preferred_source: str | None = None, source_name: str = "") -> tuple[int, int, int, int]:
    if row is None:
        return (-1, -1, -1, -1)
    status_rank = {"failed": 0, "missing": 1, "ok": 2}.get(str(row.get("status", "") or "failed"), -1)
    segments = row.get("segments")
    segment_count = len(segments) if isinstance(segments, list) else 0
    usable_rank = 1 if has_usable_transcript(row) else 0
    preference_rank = 1 if preferred_source and source_name == preferred_source else 0
    return (status_rank, usable_rank, segment_count, preference_rank)


def annotate_merged_row(
    row: dict[str, Any],
    *,
    corpus_source: str,
    policy: str,
    overlap: bool,
    merge_reason: str,
    alternate_sources: list[str],
) -> dict[str, Any]:
    annotated = deepcopy(row)
    annotated["corpus_source"] = corpus_source
    annotated["merge_policy"] = policy
    annotated["merge_overlap"] = overlap
    annotated["merge_reason"] = merge_reason
    annotated["merge_alternate_sources"] = alternate_sources
    return annotated


def choose_canonical_row(
    paid_row: dict[str, Any] | None,
    free_row: dict[str, Any] | None,
    *,
    policy: str = CANONICAL_POLICY_FREE_FIRST,
) -> dict[str, Any]:
    if policy != CANONICAL_POLICY_FREE_FIRST:
        raise ValueError(f"Unsupported canonical policy: {policy}")

    if free_row and paid_row:
        if has_usable_transcript(free_row):
            return annotate_merged_row(
                free_row,
                corpus_source="free",
                policy=policy,
                overlap=True,
                merge_reason="free_preferred_usable",
                alternate_sources=["paid"],
            )
        if has_usable_transcript(paid_row):
            return annotate_merged_row(
                paid_row,
                corpus_source="paid",
                policy=policy,
                overlap=True,
                merge_reason="paid_fallback_free_unusable",
                alternate_sources=["free"],
            )
        best_row = free_row
        best_source = "free"
        if quality_key(paid_row, preferred_source="free", source_name="paid") > quality_key(
            free_row,
            preferred_source="free",
            source_name="free",
        ):
            best_row = paid_row
            best_source = "paid"
        return annotate_merged_row(
            best_row,
            corpus_source=best_source,
            policy=policy,
            overlap=True,
            merge_reason="best_available_without_usable_transcript",
            alternate_sources=["paid" if best_source == "free" else "free"],
        )

    if free_row:
        return annotate_merged_row(
            free_row,
            corpus_source="free",
            policy=policy,
            overlap=False,
            merge_reason="free_only",
            alternate_sources=[],
        )

    if paid_row:
        return annotate_merged_row(
            paid_row,
            corpus_source="paid",
            policy=policy,
            overlap=False,
            merge_reason="paid_only",
            alternate_sources=[],
        )

    raise ValueError("At least one transcript row is required.")


def merge_corpora(
    paid_rows: list[dict[str, Any]],
    free_rows: list[dict[str, Any]],
    *,
    policy: str = CANONICAL_POLICY_FREE_FIRST,
) -> list[dict[str, Any]]:
    paid_by_video_id: dict[str, dict[str, Any]] = {}
    free_by_video_id: dict[str, dict[str, Any]] = {}
    merged_rows: list[dict[str, Any]] = []
    seen_video_ids: set[str] = set()

    for row in paid_rows:
        video_id = str(row.get("video_id", "")).strip()
        if video_id and video_id not in paid_by_video_id:
            paid_by_video_id[video_id] = row

    for row in free_rows:
        video_id = str(row.get("video_id", "")).strip()
        if video_id and video_id not in free_by_video_id:
            free_by_video_id[video_id] = row

    for row in paid_rows:
        video_id = str(row.get("video_id", "")).strip()
        if not video_id or video_id in seen_video_ids:
            continue
        merged_rows.append(choose_canonical_row(paid_by_video_id.get(video_id), free_by_video_id.get(video_id), policy=policy))
        seen_video_ids.add(video_id)

    for row in free_rows:
        video_id = str(row.get("video_id", "")).strip()
        if not video_id or video_id in seen_video_ids:
            continue
        merged_rows.append(choose_canonical_row(None, free_by_video_id.get(video_id), policy=policy))
        seen_video_ids.add(video_id)

    return merged_rows


def collection_exists(client: Any, name: str) -> bool:
    try:
        client.get_collection(name)
        return True
    except Exception:
        return False


def delete_collection_if_exists(client: Any, name: str) -> None:
    try:
        client.delete_collection(name)
    except Exception:
        pass


def clone_collection(
    *,
    persist_dir: str,
    source_name: str,
    target_name: str,
    batch_size: int = 128,
    replace_target: bool = True,
) -> dict[str, Any]:
    client = chromadb.PersistentClient(path=persist_dir)
    source = client.get_collection(source_name)
    if replace_target and collection_exists(client, target_name):
        delete_collection_if_exists(client, target_name)

    target = client.get_or_create_collection(
        name=target_name,
        metadata=source.metadata or {"hnsw:space": "cosine"},
    )

    total = source.count()
    for offset in range(0, total, max(1, batch_size)):
        batch = source.get(
            limit=max(1, batch_size),
            offset=offset,
            include=["documents", "metadatas", "embeddings"],
        )
        ids = batch.get("ids") or []
        if not ids:
            continue
        target.upsert(
            ids=ids,
            documents=batch.get("documents"),
            metadatas=batch.get("metadatas"),
            embeddings=batch.get("embeddings"),
        )

    return {
        "source_collection": source_name,
        "target_collection": target_name,
        "source_count": total,
        "target_count": target.count(),
    }


def create_snapshot_manifest(
    *,
    snapshot_dir: Path,
    paid_source: Path,
    free_source: Path,
    chunks_source: Path,
    paid_snapshot: Path,
    free_snapshot: Path,
    chunks_snapshot: Path,
    paid_rows: list[dict[str, Any]],
    free_rows: list[dict[str, Any]],
    active_collection: str,
    baseline_collection_snapshot: str,
    mixed_collection: str,
    persist_dir: str,
    clone_summary: dict[str, Any],
) -> dict[str, Any]:
    paid_ids = {str(row.get("video_id", "")).strip() for row in paid_rows if str(row.get("video_id", "")).strip()}
    free_ids = {str(row.get("video_id", "")).strip() for row in free_rows if str(row.get("video_id", "")).strip()}
    overlap_ids = sorted(paid_ids & free_ids)
    return {
        "created_at": utc_iso(),
        "snapshot_dir": path_text(snapshot_dir),
        "trial_name": snapshot_dir.name,
        "paths": {
            "paid_source": path_text(paid_source),
            "free_source": path_text(free_source),
            "chunks_source": path_text(chunks_source),
            "paid_snapshot": path_text(paid_snapshot),
            "free_snapshot": path_text(free_snapshot),
            "chunks_snapshot": path_text(chunks_snapshot),
            "persist_dir": path_text(persist_dir),
        },
        "collections": {
            "active_collection": active_collection,
            "baseline_snapshot_collection": baseline_collection_snapshot,
            "mixed_trial_collection": mixed_collection,
            "clone_summary": clone_summary,
        },
        "stats": {
            "paid": transcript_rows_stats(paid_rows),
            "free": transcript_rows_stats(free_rows),
            "overlap_video_ids": len(overlap_ids),
            "overlap_sample": overlap_ids[:20],
        },
        "restore": {
            "restore_files_to": {
                path_text(paid_source): path_text(paid_snapshot),
                path_text(free_source): path_text(free_snapshot),
                path_text(chunks_source): path_text(chunks_snapshot),
            },
            "restore_collection_to": active_collection,
            "restore_collection_from": baseline_collection_snapshot,
        },
        "defaults": {
            "canonical_policy": CANONICAL_POLICY_FREE_FIRST,
            "merged_output": path_text(DEFAULT_MERGED_OUTPUT),
            "merged_chunks_output": path_text(DEFAULT_MERGED_CHUNKS),
            "evaluation_output": path_text(DEFAULT_EVAL_OUTPUT),
        },
    }


def snapshot_trial(
    *,
    paid_input: str = DEFAULT_PAID_INPUT,
    free_input: str = DEFAULT_FREE_INPUT,
    chunks_input: str = DEFAULT_BASELINE_CHUNKS,
    snapshot_root: str = DEFAULT_SNAPSHOT_ROOT,
    persist_dir: str = ".chroma",
    active_collection: str = DEFAULT_ACTIVE_COLLECTION,
    baseline_collection: str = "",
    mixed_collection: str = DEFAULT_MIXED_COLLECTION,
    batch_size: int = 128,
) -> dict[str, Any]:
    paid_source = Path(paid_input)
    free_source = Path(free_input)
    chunks_source = Path(chunks_input)
    if not paid_source.exists():
        raise FileNotFoundError(f"Paid transcripts file not found: {paid_source}")
    if not free_source.exists():
        raise FileNotFoundError(f"Free transcripts file not found: {free_source}")
    if not chunks_source.exists():
        raise FileNotFoundError(f"Baseline chunks file not found: {chunks_source}")

    snapshot_dir = Path(snapshot_root) / f"merge-trial-{utc_timestamp()}"
    snapshot_dir.mkdir(parents=True, exist_ok=False)

    paid_rows = read_jsonl(paid_source)
    free_rows = read_jsonl(free_source)

    paid_snapshot = copy_snapshot_file(paid_source, snapshot_dir / paid_source.name)
    free_snapshot = copy_snapshot_file(free_source, snapshot_dir / free_source.name)
    chunks_snapshot = copy_snapshot_file(chunks_source, snapshot_dir / chunks_source.name)

    baseline_collection_name = baseline_collection.strip() or f"{active_collection}_paid_baseline_{utc_timestamp().lower()}"
    clone_summary = clone_collection(
        persist_dir=persist_dir,
        source_name=active_collection,
        target_name=baseline_collection_name,
        batch_size=batch_size,
        replace_target=False,
    )

    manifest = create_snapshot_manifest(
        snapshot_dir=snapshot_dir,
        paid_source=paid_source,
        free_source=free_source,
        chunks_source=chunks_source,
        paid_snapshot=paid_snapshot,
        free_snapshot=free_snapshot,
        chunks_snapshot=chunks_snapshot,
        paid_rows=paid_rows,
        free_rows=free_rows,
        active_collection=active_collection,
        baseline_collection_snapshot=baseline_collection_name,
        mixed_collection=mixed_collection,
        persist_dir=persist_dir,
        clone_summary=clone_summary,
    )
    manifest_path = snapshot_dir / "manifest.json"
    dump_json(manifest_path, manifest, read_only=True)

    return {
        "snapshot_dir": path_text(snapshot_dir),
        "manifest_path": path_text(manifest_path),
        "baseline_snapshot_collection": baseline_collection_name,
        "clone_summary": clone_summary,
        "stats": manifest["stats"],
    }


def restore_snapshot_files(manifest: dict[str, Any]) -> list[dict[str, str]]:
    restored: list[dict[str, str]] = []
    restore_map = manifest.get("restore", {}).get("restore_files_to", {})
    for target_text, snapshot_text in restore_map.items():
        target = Path(target_text)
        snapshot = Path(snapshot_text)
        rows = read_jsonl(snapshot)
        write_jsonl(target, rows)
        restored.append({"target": path_text(target), "restored_from": path_text(snapshot)})
    return restored


def rollback_trial(
    *,
    manifest_path: str,
    batch_size: int = 128,
) -> dict[str, Any]:
    manifest = load_json(manifest_path)
    persist_dir = str(manifest["paths"]["persist_dir"])
    active_collection = str(manifest["restore"]["restore_collection_to"])
    baseline_collection = str(manifest["restore"]["restore_collection_from"])
    timestamp = utc_timestamp().lower()
    backup_collection = f"{active_collection}_pre_restore_{timestamp}"

    client = chromadb.PersistentClient(path=persist_dir)
    backup_summary: dict[str, Any] | None = None
    if collection_exists(client, active_collection):
        backup_summary = clone_collection(
            persist_dir=persist_dir,
            source_name=active_collection,
            target_name=backup_collection,
            batch_size=batch_size,
            replace_target=False,
        )

    restored_files = restore_snapshot_files(manifest)
    restore_collection_summary = clone_collection(
        persist_dir=persist_dir,
        source_name=baseline_collection,
        target_name=active_collection,
        batch_size=batch_size,
        replace_target=True,
    )

    return {
        "manifest_path": path_text(manifest_path),
        "restored_files": restored_files,
        "pre_restore_collection_backup": backup_summary,
        "collection_restore": restore_collection_summary,
    }


def merge_trial_corpora(
    *,
    paid_input: str = DEFAULT_PAID_INPUT,
    free_input: str = DEFAULT_FREE_INPUT,
    output: str = DEFAULT_MERGED_OUTPUT,
    policy: str = CANONICAL_POLICY_FREE_FIRST,
) -> dict[str, Any]:
    paid_rows = read_jsonl(paid_input)
    free_rows = read_jsonl(free_input)
    merged_rows = merge_corpora(paid_rows, free_rows, policy=policy)
    write_jsonl(output, merged_rows)

    corpus_source_counts: dict[str, int] = {}
    overlap_count = 0
    for row in merged_rows:
        corpus_source = str(row.get("corpus_source", "") or "unknown")
        corpus_source_counts[corpus_source] = corpus_source_counts.get(corpus_source, 0) + 1
        if bool(row.get("merge_overlap")):
            overlap_count += 1

    return {
        "output": path_text(output),
        "policy": policy,
        "stats": transcript_rows_stats(merged_rows),
        "corpus_source_counts": corpus_source_counts,
        "overlap_rows": overlap_count,
    }


def load_benchmark_questions(path: str | Path) -> list[dict[str, Any]]:
    benchmark_path = Path(path)
    if not benchmark_path.exists():
        raise FileNotFoundError(f"Benchmark file not found: {benchmark_path}")

    if benchmark_path.suffix.lower() == ".json":
        payload = json.loads(benchmark_path.read_text(encoding="utf-8"))
        if isinstance(payload, dict):
            raw_items = payload.get("questions", [])
        elif isinstance(payload, list):
            raw_items = payload
        else:
            raise ValueError("JSON benchmark file must be a list or {\"questions\": [...]} object.")
    elif benchmark_path.suffix.lower() == ".jsonl":
        raw_items = read_jsonl(benchmark_path)
    else:
        raw_items = []
        counter = 1
        for line in benchmark_path.read_text(encoding="utf-8").splitlines():
            question = line.strip()
            if not question:
                continue
            raw_items.append({"id": f"q{counter:02d}", "question": question})
            counter += 1

    questions: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for index, item in enumerate(raw_items, start=1):
        if isinstance(item, str):
            question = item.strip()
            question_id = f"q{index:02d}"
        else:
            question = str(item.get("question", "")).strip()
            question_id = str(item.get("id", f"q{index:02d}")).strip() or f"q{index:02d}"
        if not question:
            continue
        if question_id in seen_ids:
            raise ValueError(f"Duplicate benchmark question id: {question_id}")
        seen_ids.add(question_id)
        topic = item.get("topic", "") if isinstance(item, dict) else ""
        questions.append({"id": question_id, "question": question, "topic": str(topic).strip()})
    if not questions:
        raise ValueError("No benchmark questions found.")
    return questions


def answer_payload(result: Any) -> dict[str, Any]:
    return {
        "answer": result.answer,
        "low_confidence": result.low_confidence,
        "needs_clarification": result.needs_clarification,
        "source_count": len(result.sources),
        "sources": [asdict(source) for source in result.sources],
    }


def manual_review_template(existing: dict[str, Any] | None = None) -> dict[str, Any]:
    manual = deepcopy(existing) if isinstance(existing, dict) else {}
    for side in ("baseline", "mixed"):
        side_review = manual.get(side)
        if not isinstance(side_review, dict):
            side_review = {}
        side_review.setdefault("acceptable", None)
        side_review.setdefault("citation_accuracy", None)
        side_review.setdefault("usefulness", None)
        side_review.setdefault("notes", "")
        manual[side] = side_review
    manual.setdefault("winner", "")
    manual.setdefault("notes", "")
    return manual


def preserve_manual_reviews(existing_report: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    if not isinstance(existing_report, dict):
        return {}
    indexed: dict[str, dict[str, Any]] = {}
    for entry in existing_report.get("questions", []):
        question_id = str(entry.get("id", "")).strip()
        if not question_id:
            continue
        indexed[question_id] = manual_review_template(entry.get("manual_review"))
    return indexed


def summarize_report(questions: list[dict[str, Any]], *, promotion_threshold_pp: float = 10.0) -> dict[str, Any]:
    baseline_accept = 0
    mixed_accept = 0
    accept_scored = 0
    baseline_citation = 0
    mixed_citation = 0
    citation_scored = 0

    for entry in questions:
        manual = entry.get("manual_review", {})
        baseline_review = manual.get("baseline", {})
        mixed_review = manual.get("mixed", {})

        baseline_acceptable = baseline_review.get("acceptable")
        mixed_acceptable = mixed_review.get("acceptable")
        if baseline_acceptable is not None and mixed_acceptable is not None:
            accept_scored += 1
            baseline_accept += 1 if bool(baseline_acceptable) else 0
            mixed_accept += 1 if bool(mixed_acceptable) else 0

        baseline_citation_accuracy = baseline_review.get("citation_accuracy")
        mixed_citation_accuracy = mixed_review.get("citation_accuracy")
        if baseline_citation_accuracy is not None and mixed_citation_accuracy is not None:
            citation_scored += 1
            baseline_citation += 1 if bool(baseline_citation_accuracy) else 0
            mixed_citation += 1 if bool(mixed_citation_accuracy) else 0

    baseline_accept_rate = (baseline_accept / accept_scored) if accept_scored else None
    mixed_accept_rate = (mixed_accept / accept_scored) if accept_scored else None
    baseline_citation_rate = (baseline_citation / citation_scored) if citation_scored else None
    mixed_citation_rate = (mixed_citation / citation_scored) if citation_scored else None
    delta_pp = None
    if baseline_accept_rate is not None and mixed_accept_rate is not None:
        delta_pp = round((mixed_accept_rate - baseline_accept_rate) * 100.0, 2)

    promotion = {
        "status": "pending_manual_review",
        "threshold_percentage_points": promotion_threshold_pp,
        "reason": "Manual acceptable/citation scores are incomplete.",
    }
    if (
        delta_pp is not None
        and baseline_citation_rate is not None
        and mixed_citation_rate is not None
    ):
        if delta_pp >= promotion_threshold_pp and mixed_citation_rate >= baseline_citation_rate:
            promotion = {
                "status": "pass",
                "threshold_percentage_points": promotion_threshold_pp,
                "reason": "Mixed collection clears the improvement threshold without hurting citation accuracy.",
            }
        else:
            promotion = {
                "status": "fail",
                "threshold_percentage_points": promotion_threshold_pp,
                "reason": "Mixed collection does not clear the improvement threshold or citation guardrail.",
            }

    return {
        "questions_total": len(questions),
        "questions_scored_for_acceptability": accept_scored,
        "questions_scored_for_citation_accuracy": citation_scored,
        "baseline_acceptable_rate": baseline_accept_rate,
        "mixed_acceptable_rate": mixed_accept_rate,
        "baseline_citation_accuracy_rate": baseline_citation_rate,
        "mixed_citation_accuracy_rate": mixed_citation_rate,
        "delta_acceptable_percentage_points": delta_pp,
        "promotion_gate": promotion,
    }


def evaluate_collections(
    *,
    benchmark_path: str = DEFAULT_BENCHMARK_PATH,
    baseline_collection: str = DEFAULT_ACTIVE_COLLECTION,
    baseline_chunks: str = DEFAULT_BASELINE_CHUNKS,
    mixed_collection: str = DEFAULT_MIXED_COLLECTION,
    mixed_chunks: str = DEFAULT_MERGED_CHUNKS,
    persist_dir: str = ".chroma",
    mode: str = "standard",
    output: str = DEFAULT_EVAL_OUTPUT,
    promotion_threshold_pp: float = 10.0,
) -> dict[str, Any]:
    if mode not in MODE_CONFIG:
        raise ValueError(f"Unsupported mode: {mode}")

    questions = load_benchmark_questions(benchmark_path)
    existing_report = load_json(output) if Path(output).exists() else None
    preserved_reviews = preserve_manual_reviews(existing_report)

    baseline_advisor = HormoziAdvisor(
        collection_name=baseline_collection,
        persist_dir=persist_dir,
        chunks_path=baseline_chunks,
    )
    mixed_advisor = HormoziAdvisor(
        collection_name=mixed_collection,
        persist_dir=persist_dir,
        chunks_path=mixed_chunks,
    )

    evaluated_questions: list[dict[str, Any]] = []
    for question_entry in questions:
        question_text = question_entry["question"]
        baseline_result = baseline_advisor.ask(question=question_text, mode_name=mode)
        mixed_result = mixed_advisor.ask(question=question_text, mode_name=mode)
        evaluated_questions.append(
            {
                "id": question_entry["id"],
                "topic": question_entry.get("topic", ""),
                "question": question_text,
                "baseline": answer_payload(baseline_result),
                "mixed": answer_payload(mixed_result),
                "manual_review": manual_review_template(preserved_reviews.get(question_entry["id"])),
            }
        )

    report = {
        "generated_at": utc_iso(),
        "mode": mode,
        "benchmark_path": path_text(benchmark_path),
        "persist_dir": path_text(persist_dir),
        "baseline": {
            "collection": baseline_collection,
            "chunks_path": path_text(baseline_chunks),
        },
        "mixed": {
            "collection": mixed_collection,
            "chunks_path": path_text(mixed_chunks),
        },
        "summary": summarize_report(evaluated_questions, promotion_threshold_pp=promotion_threshold_pp),
        "questions": evaluated_questions,
    }
    dump_json(output, report)
    return {
        "output": path_text(output),
        "summary": report["summary"],
        "questions": len(evaluated_questions),
    }

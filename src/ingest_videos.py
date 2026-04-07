from __future__ import annotations

import argparse
import re
from typing import Any

import requests

from src.common import write_jsonl
from src.content_taxonomy import classify_topics, duration_bucket, infer_source_type
from src.settings import get_required_env

YOUTUBE_API_BASE = "https://www.googleapis.com/youtube/v3"
CHANNEL_ID_PATTERN = re.compile(r"^UC[a-zA-Z0-9_-]{22}$")
ISO_DURATION_RE = re.compile(
    r"^P"
    r"(?:(?P<days>\d+)D)?"
    r"(?:T"
    r"(?:(?P<hours>\d+)H)?"
    r"(?:(?P<minutes>\d+)M)?"
    r"(?:(?P<seconds>\d+)S)?"
    r")?$"
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Fetch latest videos for a YouTube channel.")
    parser.add_argument("--channel", required=True, help="Channel handle, URL, name, or channel ID.")
    parser.add_argument("--limit", type=int, default=100, help="How many latest videos to fetch.")
    parser.add_argument(
        "--catalog-factor",
        type=int,
        default=3,
        help="How many raw videos to scan per requested output item before filtering.",
    )
    parser.add_argument(
        "--curated",
        action="store_true",
        help="Prefer long-form, strategy-heavy videos and filter likely shorts/clips.",
    )
    parser.add_argument(
        "--min-duration-minutes",
        type=int,
        default=8,
        help="Minimum duration for curated ingest. Ignored unless --curated is set.",
    )
    parser.add_argument(
        "--exclude-title-keywords",
        default="shorts,clip,highlight,compilation",
        help="Comma-separated title keywords to exclude in curated mode.",
    )
    parser.add_argument("--output", default="data/videos.jsonl", help="Output JSONL path.")
    return parser.parse_args()


def extract_handle(channel_input: str) -> str | None:
    channel_input = channel_input.strip()
    if channel_input.startswith("@"):
        return channel_input[1:]

    match = re.search(r"youtube\.com/@([a-zA-Z0-9._-]+)", channel_input)
    if match:
        return match.group(1)
    return None


def extract_channel_id(channel_input: str) -> str | None:
    channel_input = channel_input.strip()

    if CHANNEL_ID_PATTERN.match(channel_input):
        return channel_input

    match = re.search(r"youtube\.com/channel/(UC[a-zA-Z0-9_-]{22})", channel_input)
    if match:
        return match.group(1)

    return None


def youtube_get(path: str, params: dict[str, Any]) -> dict[str, Any]:
    response = requests.get(f"{YOUTUBE_API_BASE}/{path}", params=params, timeout=30)
    response.raise_for_status()
    payload = response.json()
    if "error" in payload:
        raise RuntimeError(f"YouTube API error: {payload['error']}")
    return payload


def parse_iso8601_duration(value: str) -> int:
    match = ISO_DURATION_RE.match(value)
    if not match:
        return 0
    days = int(match.group("days") or 0)
    hours = int(match.group("hours") or 0)
    minutes = int(match.group("minutes") or 0)
    seconds = int(match.group("seconds") or 0)
    return (days * 86400) + (hours * 3600) + (minutes * 60) + seconds


def resolve_channel_id(channel_input: str, api_key: str) -> str:
    direct_channel_id = extract_channel_id(channel_input)
    if direct_channel_id:
        return direct_channel_id

    handle = extract_handle(channel_input)
    if handle:
        data = youtube_get(
            "channels",
            {
                "part": "id",
                "forHandle": handle,
                "key": api_key,
            },
        )
        items = data.get("items", [])
        if items:
            return items[0]["id"]

    data = youtube_get(
        "search",
        {
            "part": "snippet",
            "type": "channel",
            "maxResults": 1,
            "q": channel_input,
            "key": api_key,
        },
    )
    items = data.get("items", [])
    if not items:
        raise ValueError(f"Could not resolve channel from input: {channel_input}")
    return items[0]["snippet"]["channelId"]


def get_uploads_playlist_id(channel_id: str, api_key: str) -> str:
    data = youtube_get(
        "channels",
        {
            "part": "contentDetails,snippet",
            "id": channel_id,
            "key": api_key,
        },
    )
    items = data.get("items", [])
    if not items:
        raise ValueError(f"Channel not found: {channel_id}")

    return items[0]["contentDetails"]["relatedPlaylists"]["uploads"]


def fetch_playlist_video_ids(playlist_id: str, api_key: str, limit: int) -> list[str]:
    video_ids: list[str] = []
    page_token: str | None = None
    seen_ids: set[str] = set()

    while len(video_ids) < limit:
        params: dict[str, Any] = {
            "part": "snippet",
            "playlistId": playlist_id,
            "maxResults": min(50, limit - len(video_ids)),
            "key": api_key,
        }
        if page_token:
            params["pageToken"] = page_token

        data = youtube_get("playlistItems", params)

        for item in data.get("items", []):
            snippet = item.get("snippet", {})
            resource = snippet.get("resourceId", {})
            video_id = resource.get("videoId")
            if not video_id or video_id in seen_ids:
                continue

            seen_ids.add(video_id)
            video_ids.append(video_id)
            if len(video_ids) >= limit:
                break

        page_token = data.get("nextPageToken")
        if not page_token:
            break

    return video_ids


def batched(items: list[str], size: int) -> list[list[str]]:
    return [items[index : index + size] for index in range(0, len(items), size)]


def fetch_video_details(video_ids: list[str], api_key: str) -> list[dict[str, Any]]:
    videos: list[dict[str, Any]] = []
    for batch in batched(video_ids, 50):
        data = youtube_get(
            "videos",
            {
                "part": "snippet,contentDetails",
                "id": ",".join(batch),
                "maxResults": len(batch),
                "key": api_key,
            },
        )
        videos.extend(data.get("items", []))
    return videos


def build_video_record(item: dict[str, Any]) -> dict[str, Any]:
    snippet = item.get("snippet", {})
    content_details = item.get("contentDetails", {})
    video_id = str(item.get("id", "")).strip()
    title = str(snippet.get("title", "")).strip()
    description = str(snippet.get("description", "")).strip()
    duration_sec = parse_iso8601_duration(str(content_details.get("duration", "")))
    topics = classify_topics(title, description)
    source_type = infer_source_type(title, description, duration_sec)

    return {
        "video_id": video_id,
        "title": title,
        "description": description,
        "published_at": snippet.get("publishedAt", ""),
        "channel_title": snippet.get("channelTitle", ""),
        "url": f"https://www.youtube.com/watch?v={video_id}",
        "duration_sec": duration_sec,
        "duration_bucket": duration_bucket(duration_sec),
        "source_type": source_type,
        "topic_labels": topics,
    }


def is_curated_candidate(record: dict[str, Any], min_duration_seconds: int, excluded_keywords: list[str]) -> bool:
    if int(record.get("duration_sec", 0)) < min_duration_seconds:
        return False

    if str(record.get("source_type", "")) == "short":
        return False

    title = str(record.get("title", "")).lower()
    return not any(keyword in title for keyword in excluded_keywords)


def main() -> None:
    args = parse_args()
    api_key = get_required_env("YOUTUBE_API_KEY")

    channel_id = resolve_channel_id(args.channel, api_key)
    uploads_playlist_id = get_uploads_playlist_id(channel_id, api_key)
    raw_limit = args.limit if not args.curated else max(args.limit, args.limit * max(1, args.catalog_factor))
    video_ids = fetch_playlist_video_ids(uploads_playlist_id, api_key, raw_limit)
    detailed_videos = fetch_video_details(video_ids, api_key)
    details_by_id = {str(item.get("id", "")).strip(): item for item in detailed_videos if item.get("id")}
    videos = [build_video_record(details_by_id[video_id]) for video_id in video_ids if video_id in details_by_id]

    if args.curated:
        excluded_keywords = [item.strip().lower() for item in args.exclude_title_keywords.split(",") if item.strip()]
        min_duration_seconds = max(0, args.min_duration_minutes) * 60
        videos = [
            video
            for video in videos
            if is_curated_candidate(video, min_duration_seconds=min_duration_seconds, excluded_keywords=excluded_keywords)
        ]

    videos = videos[: args.limit]

    write_jsonl(args.output, videos)

    print(f"Resolved channel_id: {channel_id}")
    print(f"Scanned candidate videos: {len(video_ids)}")
    print(f"Fetched videos: {len(videos)}")
    print(f"Saved to: {args.output}")


if __name__ == "__main__":
    main()

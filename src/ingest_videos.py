from __future__ import annotations

import argparse
import re
from typing import Any

import requests

from src.common import write_jsonl
from src.settings import get_required_env

YOUTUBE_API_BASE = "https://www.googleapis.com/youtube/v3"
CHANNEL_ID_PATTERN = re.compile(r"^UC[a-zA-Z0-9_-]{22}$")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Fetch latest videos for a YouTube channel.")
    parser.add_argument("--channel", required=True, help="Channel handle, URL, name, or channel ID.")
    parser.add_argument("--limit", type=int, default=100, help="How many latest videos to fetch.")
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


def fetch_videos_from_playlist(playlist_id: str, api_key: str, limit: int) -> list[dict[str, Any]]:
    videos: list[dict[str, Any]] = []
    page_token: str | None = None
    seen_ids: set[str] = set()

    while len(videos) < limit:
        params: dict[str, Any] = {
            "part": "snippet",
            "playlistId": playlist_id,
            "maxResults": min(50, limit - len(videos)),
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
            videos.append(
                {
                    "video_id": video_id,
                    "title": snippet.get("title", ""),
                    "published_at": snippet.get("publishedAt", ""),
                    "channel_title": snippet.get("channelTitle", ""),
                    "url": f"https://www.youtube.com/watch?v={video_id}",
                }
            )
            if len(videos) >= limit:
                break

        page_token = data.get("nextPageToken")
        if not page_token:
            break

    return videos


def main() -> None:
    args = parse_args()
    api_key = get_required_env("YOUTUBE_API_KEY")

    channel_id = resolve_channel_id(args.channel, api_key)
    uploads_playlist_id = get_uploads_playlist_id(channel_id, api_key)
    videos = fetch_videos_from_playlist(uploads_playlist_id, api_key, args.limit)

    write_jsonl(args.output, videos)

    print(f"Resolved channel_id: {channel_id}")
    print(f"Fetched videos: {len(videos)}")
    print(f"Saved to: {args.output}")


if __name__ == "__main__":
    main()

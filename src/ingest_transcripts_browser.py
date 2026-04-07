from __future__ import annotations

import argparse
import json
import random
import re
import time
from pathlib import Path
from typing import Any

from src.common import ensure_parent_dir, read_jsonl, write_jsonl

DEFAULT_PROFILE_DIR = ".browser-profiles/youtube-harvester"
DEFAULT_INPUT = "data/videos.free1000.jsonl"
DEFAULT_OUTPUT = "data/transcripts.free1000.jsonl"
TRANSCRIPT_BUTTON_LABELS = (
    "Show transcript",
    "Transcript",
    "Показать текст видео",
    "Расшифровка видео",
)
SIGN_IN_LABELS = ("Sign in", "Войти")
MORE_ACTIONS_LABELS = ("More actions", "Ещё", "...ещё", "... ещё")
DESCRIPTION_MORE_LABELS = ("...more", "... more", "more", "...ещё", "... ещё", "ещё")
TIMESTAMP_RE = re.compile(r"^(?:(?P<hours>\d+):)?(?P<minutes>\d{1,2}):(?P<seconds>\d{2})$")
DURATION_LINE_RE = re.compile(
    r"^\d+\s+(?:second|seconds|minute|minutes|hour|hours)"
    r"(?:\s*,\s*\d+\s+(?:second|seconds|minute|minutes|hour|hours))*$",
    re.IGNORECASE,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Harvest YouTube transcripts through a dedicated local browser session.")
    parser.add_argument("--login", action="store_true", help="Open the dedicated browser profile so you can sign into YouTube.")
    parser.add_argument("--input", default=DEFAULT_INPUT, help="Input free-only videos JSONL.")
    parser.add_argument("--output", default=DEFAULT_OUTPUT, help="Output free-only transcripts JSONL.")
    parser.add_argument("--profile-dir", default=DEFAULT_PROFILE_DIR, help="Persistent browser profile directory.")
    parser.add_argument("--resume", action="store_true", help="Reuse rows with status=ok from the output file.")
    parser.add_argument(
        "--only-failed",
        action="store_true",
        help="Reuse existing ok rows and retry videos with failed or missing status only.",
    )
    parser.add_argument(
        "--refresh-existing",
        action="store_true",
        help="Ignore reusable rows and fetch transcripts again for every input video.",
    )
    parser.add_argument("--limit", type=int, default=0, help="Optional number of videos to process.")
    parser.add_argument("--batch-size", type=int, default=25, help="Restart the browser after this many fetched videos.")
    parser.add_argument(
        "--cooldown-every",
        type=int,
        default=10,
        help="Sleep for a short cooldown after every N fetched videos. Set 0 to disable.",
    )
    return parser.parse_args()


def get_playwright_api() -> tuple[Any, Any]:
    try:
        from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
        from playwright.sync_api import sync_playwright
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError(
            "Playwright is required for browser transcript harvesting. "
            "Run `pip install -r requirements.txt` and `python -m playwright install chrome`."
        ) from exc
    return sync_playwright, PlaywrightTimeoutError


def parse_timestamp(value: str) -> float | None:
    match = TIMESTAMP_RE.match(value.strip())
    if not match:
        return None
    hours = int(match.group("hours") or 0)
    minutes = int(match.group("minutes") or 0)
    seconds = int(match.group("seconds") or 0)
    return float((hours * 3600) + (minutes * 60) + seconds)


def extract_text_value(value: Any) -> str:
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, dict):
        if "simpleText" in value and isinstance(value["simpleText"], str):
            return value["simpleText"].strip()
        if "text" in value and isinstance(value["text"], str):
            return value["text"].strip()
        if "runs" in value and isinstance(value["runs"], list):
            parts = [extract_text_value(item) for item in value["runs"]]
            return " ".join(part for part in parts if part).strip()
    if isinstance(value, list):
        parts = [extract_text_value(item) for item in value]
        return " ".join(part for part in parts if part).strip()
    return ""


def is_plausible_transcript_segments(segments: list[dict[str, Any]]) -> bool:
    if len(segments) < 5:
        return False

    combined_text = " ".join(str(segment.get("text", "")) for segment in segments)
    lowered = combined_text.lower()
    banned_markers = (
        "add a comment",
        "sort by",
        "sponsored",
        "views •",
        "watch full video",
        "from alex hormozi",
    )
    if any(marker in lowered for marker in banned_markers):
        return False

    max_segment_length = max(len(str(segment.get("text", ""))) for segment in segments)
    if max_segment_length > 360:
        return False

    unique_starts = {float(segment.get("start", 0.0) or 0.0) for segment in segments}
    return len(unique_starts) >= 5


def parse_youtubei_transcript_response(payload: dict[str, Any]) -> list[dict[str, Any]]:
    segments: list[dict[str, Any]] = []
    seen: set[tuple[float, str]] = set()

    def visit(node: Any) -> None:
        if isinstance(node, dict):
            cue_renderer = node.get("transcriptCueRenderer")
            if isinstance(cue_renderer, dict):
                text = extract_text_value(cue_renderer.get("cue"))
                if not text:
                    text = extract_text_value(cue_renderer.get("cueSimpleText"))
                start_raw = str(cue_renderer.get("startOffsetMs", "0") or "0")
                duration_raw = str(cue_renderer.get("durationMs", "0") or "0")
                try:
                    start = max(0.0, int(start_raw) / 1000.0)
                except ValueError:
                    start = parse_timestamp(extract_text_value(cue_renderer.get("formattedStartOffset"))) or 0.0
                try:
                    duration = max(0.0, int(duration_raw) / 1000.0)
                except ValueError:
                    duration = 0.0
                normalized_text = " ".join(text.split())
                key = (start, normalized_text)
                if normalized_text and key not in seen:
                    seen.add(key)
                    segments.append({"start": start, "duration": duration, "text": normalized_text})

            segment_renderer = node.get("transcriptSegmentRenderer")
            if isinstance(segment_renderer, dict):
                text = extract_text_value(segment_renderer.get("snippet"))
                start_raw = str(segment_renderer.get("startMs", "0") or "0")
                end_raw = str(segment_renderer.get("endMs", start_raw) or start_raw)
                try:
                    start = max(0.0, int(start_raw) / 1000.0)
                except ValueError:
                    start = parse_timestamp(extract_text_value(segment_renderer.get("startTimeText"))) or 0.0
                try:
                    end_value = max(start, int(end_raw) / 1000.0)
                except ValueError:
                    end_value = start
                duration = max(0.0, end_value - start)
                normalized_text = " ".join(text.split())
                key = (start, normalized_text)
                if normalized_text and key not in seen:
                    seen.add(key)
                    segments.append({"start": start, "duration": duration, "text": normalized_text})

            for value in node.values():
                visit(value)
        elif isinstance(node, list):
            for item in node:
                visit(item)

    visit(payload)
    return sorted(segments, key=lambda item: (item["start"], item["text"]))


def parse_transcript_panel_text(text: str) -> list[dict[str, Any]]:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    segments: list[dict[str, Any]] = []
    current_start: float | None = None
    current_text_lines: list[str] = []

    def flush() -> None:
        nonlocal current_start, current_text_lines
        if current_start is None or not current_text_lines:
            current_start = None
            current_text_lines = []
            return
        text_value = " ".join(current_text_lines).strip()
        if text_value:
            segments.append({"start": current_start, "duration": 0.0, "text": text_value})
        current_start = None
        current_text_lines = []

    for line in lines:
        timestamp = parse_timestamp(line)
        if timestamp is not None:
            flush()
            current_start = timestamp
            continue

        if DURATION_LINE_RE.match(line):
            continue

        lowered = line.lower()
        if lowered in {"show transcript", "transcript", "показать текст видео", "расшифровка видео"}:
            continue
        current_text_lines.append(line)

    flush()
    return segments


def is_long_form_video(video: dict[str, Any]) -> bool:
    source_type = str(video.get("source_type", "") or "").strip().lower()
    duration_bucket = str(video.get("duration_bucket", "") or "").strip().lower()
    duration_sec = int(video.get("duration_sec", 0) or 0)
    if source_type == "short" or duration_bucket == "short":
        return False
    if duration_sec and duration_sec < 180:
        return False
    return True


def should_fetch_video(existing: dict[str, Any] | None, *, refresh_existing: bool, resume: bool, only_failed: bool) -> bool:
    if refresh_existing or existing is None:
        return True

    status = str(existing.get("status", "") or "")
    if only_failed:
        return status in {"failed", "missing"}
    if resume:
        return status != "ok"
    return False


def build_transcript_row(
    video: dict[str, Any],
    status: str,
    segments: list[dict[str, Any]],
    error: str | None,
    transcript_source: str | None,
    attempt_count: int,
    browser_profile: str,
) -> dict[str, Any]:
    combined_text = " ".join(segment["text"] for segment in segments)
    return {
        "video_id": video["video_id"],
        "title": video.get("title", ""),
        "description": video.get("description", ""),
        "url": video.get("url", ""),
        "published_at": video.get("published_at", ""),
        "channel_title": video.get("channel_title", ""),
        "duration_sec": video.get("duration_sec", 0),
        "duration_bucket": video.get("duration_bucket", ""),
        "source_type": video.get("source_type", ""),
        "topic_labels": video.get("topic_labels", []),
        "status": status,
        "provider": "youtube_browser",
        "transcript_source": transcript_source,
        "segments": segments,
        "text": combined_text,
        "error": error,
        "attempt_count": attempt_count,
        "browser_profile": browser_profile,
    }


def normalize_reused_row(video: dict[str, Any], existing: dict[str, Any], browser_profile: str) -> dict[str, Any]:
    segments = existing.get("segments", [])
    safe_segments = segments if isinstance(segments, list) else []
    return build_transcript_row(
        video=video,
        status=str(existing.get("status", "failed") or "failed"),
        segments=safe_segments,
        error=existing.get("error"),
        transcript_source=existing.get("transcript_source"),
        attempt_count=int(existing.get("attempt_count", 1) or 1),
        browser_profile=browser_profile,
    )


def inspect_page_state(page: Any) -> dict[str, Any]:
    return page.evaluate(
        """(labels) => {
            const serialized = JSON.stringify(window.ytInitialData || {});
            const endpointMatch = serialized.match(/\\"getTranscriptEndpoint\\":\\{\\"params\\":\\"([^\\"]+)/);
            const bodyText = document.body ? document.body.innerText : "";
            const nodes = Array.from(document.querySelectorAll("button, [role='button'], tp-yt-paper-item, ytd-menu-service-item-renderer"));
            const isVisible = (node) => {
                if (!node || !node.isConnected) return false;
                const style = window.getComputedStyle(node);
                if (style.display === "none" || style.visibility === "hidden") return false;
                const rect = node.getBoundingClientRect();
                return rect.width > 0 && rect.height > 0;
            };
            const matchedLabel = labels.transcript.find((label) =>
                nodes.some((node) => isVisible(node) && ((node.innerText || node.textContent || "").trim() === label))
            ) || null;
            let hasTranscriptSection = false;
            const visit = (node) => {
                if (hasTranscriptSection) {
                    return;
                }
                if (Array.isArray(node)) {
                    node.forEach(visit);
                    return;
                }
                if (!node || typeof node !== "object") {
                    return;
                }
                const renderer = node.videoDescriptionTranscriptSectionRenderer;
                if (renderer && renderer.primaryButton && renderer.primaryButton.buttonRenderer && renderer.primaryButton.buttonRenderer.command) {
                    hasTranscriptSection = true;
                    return;
                }
                Object.values(node).forEach(visit);
            };
            visit(window.ytInitialData || {});
            return {
                signed_out: labels.signIn.some((label) => bodyText.includes(label)),
                has_captions: !!(window.ytInitialPlayerResponse && window.ytInitialPlayerResponse.captions),
                has_get_transcript_endpoint: !!endpointMatch,
                has_transcript_section: hasTranscriptSection,
                transcript_button_label: matchedLabel,
                api_key: window.ytcfg && window.ytcfg.get ? window.ytcfg.get("INNERTUBE_API_KEY") : null,
                context: window.ytcfg && window.ytcfg.get ? window.ytcfg.get("INNERTUBE_CONTEXT") : null,
                params: endpointMatch ? endpointMatch[1] : null
            };
        }""",
        {"transcript": list(TRANSCRIPT_BUTTON_LABELS), "signIn": list(SIGN_IN_LABELS)},
    )


def click_label_candidates(page: Any, labels: tuple[str, ...], selectors: tuple[str, ...]) -> str | None:
    selector_value = ", ".join(selectors)
    for label in labels:
        trigger_label = page.evaluate(
            """({ targetLabel, selectorValue }) => {
                const isVisible = (node) => {
                    if (!node || !node.isConnected) return false;
                    const style = window.getComputedStyle(node);
                    if (style.display === "none" || style.visibility === "hidden") return false;
                    const rect = node.getBoundingClientRect();
                    return rect.width > 0 && rect.height > 0;
                };
                const isMatch = (value) => (value || "").trim().toLowerCase() === targetLabel.toLowerCase();
                const candidates = Array.from(document.querySelectorAll(selectorValue));
                for (const node of candidates) {
                    if (!isVisible(node)) {
                        continue;
                    }
                    const text = (node.innerText || node.textContent || "").trim();
                    if (!isMatch(text)) {
                        continue;
                    }
                    if (typeof node.click === "function") {
                        node.click();
                        return text;
                    }
                    let current = node.parentElement;
                    while (current && current !== document.body) {
                        if (typeof current.click === "function" && isVisible(current)) {
                            current.click();
                            return text;
                        }
                        current = current.parentElement;
                    }
                }
                return null;
            }""",
            {"targetLabel": label, "selectorValue": selector_value},
        )
        if trigger_label:
            return str(trigger_label)
    return None


def click_transcript_trigger(page: Any) -> str | None:
    direct_selectors = ("button", "[role='button']", "tp-yt-paper-item", "ytd-menu-service-item-renderer")
    trigger_label = click_label_candidates(page, TRANSCRIPT_BUTTON_LABELS, direct_selectors)
    if trigger_label:
        return trigger_label

    if click_label_candidates(page, DESCRIPTION_MORE_LABELS, ("button", "[role='button']")):
        page.wait_for_timeout(500)
        trigger_label = click_label_candidates(page, TRANSCRIPT_BUTTON_LABELS, direct_selectors)
        if trigger_label:
            return trigger_label

    if click_label_candidates(page, MORE_ACTIONS_LABELS, ("button", "[role='button']")):
        page.wait_for_timeout(500)
        trigger_label = click_label_candidates(page, TRANSCRIPT_BUTTON_LABELS, direct_selectors)
        if trigger_label:
            return trigger_label
    return None


def capture_transcript_network(page: Any, timeout_ms: int = 8000) -> tuple[int | None, str | None]:
    transcript_responses: list[Any] = []

    def handle_response(response: Any) -> None:
        if "youtubei/v1/get_transcript" in response.url:
            transcript_responses.append(response)

    page.on("response", handle_response)
    try:
        clicked_label = click_transcript_trigger(page)
        if not clicked_label:
            return None, None

        deadline = time.time() + (timeout_ms / 1000.0)
        while time.time() < deadline:
            if transcript_responses:
                response = transcript_responses[-1]
                try:
                    return int(response.status), response.text()
                except Exception:
                    return int(response.status), None
            page.wait_for_timeout(250)
        return None, None
    finally:
        page.remove_listener("response", handle_response)


def invoke_get_transcript_request(page: Any, page_state: dict[str, Any]) -> tuple[int | None, str | None]:
    if not page_state.get("api_key") or not page_state.get("context") or not page_state.get("params"):
        return None, None
    payload = {
        "apiKey": page_state["api_key"],
        "context": page_state["context"],
        "params": page_state["params"],
    }
    result = page.evaluate(
        """async ({ apiKey, context, params }) => {
            const response = await fetch(`/youtubei/v1/get_transcript?key=${encodeURIComponent(apiKey)}`, {
                method: "POST",
                credentials: "same-origin",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ context, params })
            });
            return { status: response.status, body: await response.text() };
        }""",
        payload,
    )
    if not isinstance(result, dict):
        return None, None
    return int(result.get("status", 0) or 0), result.get("body")


def resolve_transcript_panel_command(page: Any) -> bool:
    result = page.evaluate(
        """() => {
            let transcriptSection = null;
            const visit = (node) => {
                if (transcriptSection) {
                    return;
                }
                if (Array.isArray(node)) {
                    node.forEach(visit);
                    return;
                }
                if (!node || typeof node !== "object") {
                    return;
                }
                const renderer = node.videoDescriptionTranscriptSectionRenderer;
                if (renderer && renderer.primaryButton && renderer.primaryButton.buttonRenderer && renderer.primaryButton.buttonRenderer.command) {
                    transcriptSection = renderer;
                    return;
                }
                Object.values(node).forEach(visit);
            };
            visit(window.ytInitialData || {});

            const command = transcriptSection?.primaryButton?.buttonRenderer?.command;
            if (!command) {
                return false;
            }

            const candidates = [
                document.querySelector("ytd-watch-flexy")?.polymerController,
                document.querySelector("ytd-app")?.polymerController,
            ].filter(Boolean);

            for (const controller of candidates) {
                if (typeof controller.resolveCommand !== "function") {
                    continue;
                }
                try {
                    controller.resolveCommand(command);
                    return true;
                } catch (error) {
                    continue;
                }
            }
            return false;
        }"""
    )
    if result:
        page.wait_for_timeout(1500)
        return True
    return False


def extract_dom_transcript_segments(page: Any) -> list[dict[str, Any]]:
    structured_segments = page.evaluate(
        """() => {
            const modernItems = Array.from(document.querySelectorAll("transcript-segment-view-model"));
            const modernSegments = modernItems.map((item) => {
                const timestampNode = item.querySelector(".ytwTranscriptSegmentViewModelTimestamp");
                const textNodes = Array.from(item.querySelectorAll("span, yt-formatted-string"));
                const timestamp = timestampNode ? (timestampNode.innerText || timestampNode.textContent || "").trim() : "";
                const text = textNodes
                    .map((node) => (node.innerText || node.textContent || "").trim())
                    .filter(Boolean)
                    .join(" ")
                    .trim();
                return { timestamp, text };
            }).filter((item) => item.timestamp && item.text);
            if (modernSegments.length) {
                return modernSegments.map((item) => `${item.timestamp}\n${item.text}`);
            }

            const visiblePanels = Array.from(
                document.querySelectorAll(
                    'ytd-engagement-panel-section-list-renderer[target-id="engagement-panel-searchable-transcript"]:not([hidden]), '
                    + 'ytd-engagement-panel-section-list-renderer[target-id="PAmodern_transcript_view"]:not([hidden])'
                )
            );
            const roots = visiblePanels.length ? visiblePanels : Array.from(document.querySelectorAll("ytd-transcript-search-panel-renderer"));
            const items = [];
            for (const root of roots) {
                for (const item of Array.from(root.querySelectorAll("ytd-transcript-segment-renderer"))) {
                    const text = (item.innerText || item.textContent || "").trim();
                    if (text) {
                        items.push(text);
                    }
                }
            }
            return items;
        }"""
    )
    if isinstance(structured_segments, list) and structured_segments:
        parsed = parse_transcript_panel_text("\n".join(str(item) for item in structured_segments))
        if parsed and is_plausible_transcript_segments(parsed):
            return parsed

    panel_candidates = page.evaluate(
        """() => {
            const selectors = [
                'ytd-engagement-panel-section-list-renderer[target-id="engagement-panel-searchable-transcript"]:not([hidden])',
                'ytd-engagement-panel-section-list-renderer[target-id="PAmodern_transcript_view"]:not([hidden])',
                'ytd-transcript-search-panel-renderer',
                'ytd-transcript-renderer',
                'ytd-transcript-body-renderer'
            ];
            const texts = [];
            for (const selector of selectors) {
                const root = document.querySelector(selector);
                if (!root) {
                    continue;
                }
                const text = (root.innerText || "").trim();
                if (text.split("\\n").length >= 6) {
                    texts.push(text);
                }
            }
            for (const root of Array.from(document.querySelectorAll("ytd-engagement-panel-section-list-renderer:not([hidden])"))) {
                const text = (root.innerText || "").trim();
                if (text.split("\\n").length >= 6) {
                    texts.push(text);
                }
            }
            return texts;
        }""",
    )
    if not isinstance(panel_candidates, list):
        return []

    best_segments: list[dict[str, Any]] = []
    for candidate in panel_candidates:
        if not isinstance(candidate, str) or not candidate.strip():
            continue
        parsed = parse_transcript_panel_text(candidate)
        if is_plausible_transcript_segments(parsed) and len(parsed) > len(best_segments):
            best_segments = parsed
    return best_segments


def format_transcript_error(page_state: dict[str, Any], response_status: int | None, response_body: str | None) -> str:
    if page_state.get("signed_out"):
        return "Browser session is signed out or not trusted. Run --login on the dedicated browser profile."
    if response_status in {400, 401, 403}:
        error_suffix = ""
        if response_body:
            try:
                payload = json.loads(response_body)
                message = payload.get("error", {}).get("message")
                if message:
                    error_suffix = f" ({message})"
            except Exception:
                pass
        return f"Browser session lost trust or transcript request failed: HTTP {response_status}{error_suffix}"
    if response_status:
        return f"Transcript request failed with HTTP {response_status}."
    if not page_state.get("has_get_transcript_endpoint") and not page_state.get("transcript_button_label"):
        return "Transcript trigger not found on the watch page."
    return "Transcript panel did not render usable segments."


def open_watch_page(page: Any, url: str) -> dict[str, Any]:
    page.goto(url, wait_until="domcontentloaded")
    try:
        page.wait_for_load_state("networkidle", timeout=5000)
    except Exception:
        # YouTube keeps background requests alive; DOM + player data are enough for transcript extraction.
        page.wait_for_timeout(1000)
    page.wait_for_function("() => !!window.ytInitialPlayerResponse || !!window.ytInitialData", timeout=15000)
    return inspect_page_state(page)


def harvest_video(page: Any, video: dict[str, Any], browser_profile: str) -> dict[str, Any]:
    if not is_long_form_video(video):
        return build_transcript_row(
            video=video,
            status="missing",
            segments=[],
            error="Skipped short-form video in browser harvester.",
            transcript_source=None,
            attempt_count=0,
            browser_profile=browser_profile,
        )

    page_state = open_watch_page(page, video["url"])
    if (
        not page_state.get("has_get_transcript_endpoint")
        and not page_state.get("transcript_button_label")
        and not page_state.get("has_transcript_section")
    ):
        return build_transcript_row(
            video=video,
            status="missing",
            segments=[],
            error="Transcript not available on the watch page.",
            transcript_source=None,
            attempt_count=1,
            browser_profile=browser_profile,
        )

    attempt_count = 1
    response_status, response_body = capture_transcript_network(page)
    if response_status == 200 and response_body:
        try:
            segments = parse_youtubei_transcript_response(json.loads(response_body))
        except json.JSONDecodeError:
            segments = []
        if segments:
            return build_transcript_row(
                video=video,
                status="ok",
                segments=segments,
                error=None,
                transcript_source="youtubei_get_transcript",
                attempt_count=attempt_count,
                browser_profile=browser_profile,
            )

    if response_status is None:
        response_status, response_body = invoke_get_transcript_request(page, page_state)
        if response_status is not None:
            attempt_count += 1
        if response_status == 200 and response_body:
            try:
                segments = parse_youtubei_transcript_response(json.loads(response_body))
            except json.JSONDecodeError:
                segments = []
            if segments:
                return build_transcript_row(
                    video=video,
                    status="ok",
                    segments=segments,
                    error=None,
                    transcript_source="youtubei_get_transcript",
                    attempt_count=attempt_count,
                    browser_profile=browser_profile,
                )

    dom_segments = extract_dom_transcript_segments(page)
    if dom_segments:
        attempt_count += 1
        return build_transcript_row(
            video=video,
            status="ok",
            segments=dom_segments,
            error=None,
            transcript_source="dom_panel",
            attempt_count=attempt_count,
            browser_profile=browser_profile,
        )

    if resolve_transcript_panel_command(page):
        dom_segments = extract_dom_transcript_segments(page)
        if dom_segments:
            attempt_count += 1
            return build_transcript_row(
                video=video,
                status="ok",
                segments=dom_segments,
                error=None,
                transcript_source="dom_panel",
                attempt_count=attempt_count,
                browser_profile=browser_profile,
            )

    return build_transcript_row(
        video=video,
        status="failed",
        segments=[],
        error=format_transcript_error(page_state, response_status, response_body),
        transcript_source=None,
        attempt_count=attempt_count,
        browser_profile=browser_profile,
    )


def launch_browser(profile_dir: Path) -> tuple[Any, Any, Any]:
    sync_playwright, _ = get_playwright_api()
    profile_dir.mkdir(parents=True, exist_ok=True)
    playwright = sync_playwright().start()
    try:
        context = playwright.chromium.launch_persistent_context(
            user_data_dir=str(profile_dir),
            channel="chrome",
            headless=False,
            viewport={"width": 1440, "height": 900},
            args=[
                "--disable-blink-features=AutomationControlled",
                "--no-first-run",
                "--no-default-browser-check",
            ],
        )
    except Exception as exc:
        playwright.stop()
        raise RuntimeError(
            "Could not open the dedicated Chrome profile. Close all Chrome windows that use "
            f"`{profile_dir}` and retry."
        ) from exc
    page = context.pages[0] if context.pages else context.new_page()
    page.set_default_timeout(15000)
    return playwright, context, page


def run_login_mode(profile_dir: Path) -> None:
    playwright, context, page = launch_browser(profile_dir)
    try:
        page.goto("https://www.youtube.com", wait_until="domcontentloaded")
        page.wait_for_load_state("networkidle")
        print(f"Opened dedicated YouTube harvester profile at: {profile_dir}")
        print("Sign into YouTube in the opened Chrome window, then press Enter here to save the profile and exit.")
        input()
    finally:
        context.close()
        playwright.stop()


def maybe_sleep_between_videos(processed_count: int, cooldown_every: int) -> None:
    time.sleep(random.uniform(1.2, 3.0))
    if cooldown_every > 0 and processed_count > 0 and processed_count % cooldown_every == 0:
        time.sleep(random.uniform(12.0, 20.0))


def close_browser_session(playwright: Any | None, context: Any | None) -> None:
    if context is not None:
        try:
            context.close()
        except Exception:
            pass
    if playwright is not None:
        try:
            playwright.stop()
        except Exception:
            pass


def build_final_rows(results: list[dict[str, Any]], existing_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    processed_video_ids = {
        str(item.get("video_id", "")).strip()
        for item in results
        if str(item.get("video_id", "")).strip()
    }
    preserved_rows = [
        row
        for row in existing_rows
        if str(row.get("video_id", "")).strip() not in processed_video_ids
    ]
    return results + preserved_rows


def checkpoint_progress(output_path: str, results: list[dict[str, Any]], existing_rows: list[dict[str, Any]]) -> None:
    ensure_parent_dir(output_path)
    write_jsonl(output_path, build_final_rows(results, existing_rows))


def main() -> None:
    args = parse_args()
    profile_dir = Path(args.profile_dir).expanduser().resolve()

    if args.login:
        run_login_mode(profile_dir)
        return

    videos = read_jsonl(args.input)
    if args.limit > 0:
        videos = videos[: args.limit]

    browser_profile = str(profile_dir)
    existing_rows = read_jsonl(args.output) if Path(args.output).exists() else []
    existing_by_video_id = {str(row.get("video_id", "")).strip(): row for row in existing_rows if row.get("video_id")}

    results: list[dict[str, Any]] = []
    processed_count = 0
    fetched_since_launch = 0
    total = len(videos)

    playwright: Any | None = None
    context: Any | None = None
    page: Any | None = None

    try:
        for index, video in enumerate(videos, start=1):
            video_id = str(video.get("video_id", "")).strip()
            existing = existing_by_video_id.get(video_id)

            if not should_fetch_video(
                existing,
                refresh_existing=args.refresh_existing,
                resume=args.resume,
                only_failed=args.only_failed,
            ):
                if existing is not None:
                    row = normalize_reused_row(video, existing, browser_profile=browser_profile)
                    results.append(row)
                    print(f"[{index}/{total}] {video_id} -> reused via youtube_browser")
                    continue

            if context is None or page is None or fetched_since_launch >= max(1, args.batch_size):
                close_browser_session(playwright, context)
                context = None
                page = None
                playwright = None
                playwright, context, page = launch_browser(profile_dir)
                fetched_since_launch = 0

            browser_error: Exception | None = None
            for attempt_index in range(2):
                try:
                    row = harvest_video(page, video, browser_profile=browser_profile)
                    break
                except Exception as exc:
                    browser_error = exc
                    close_browser_session(playwright, context)
                    context = None
                    page = None
                    playwright = None
                    fetched_since_launch = 0
                    if attempt_index == 0:
                        print(f"[{index}/{total}] {video_id} -> browser error ({exc}); relaunching and retrying once")
                        playwright, context, page = launch_browser(profile_dir)
                        continue
                    row = build_transcript_row(
                        video=video,
                        status="failed",
                        segments=[],
                        error=f"Browser session crashed during transcript harvest: {browser_error}",
                        transcript_source=None,
                        attempt_count=attempt_index + 1,
                        browser_profile=browser_profile,
                    )
                    break
            results.append(row)
            processed_count += 1
            fetched_since_launch += 1
            checkpoint_progress(args.output, results, existing_rows)

            print(f"[{index}/{total}] {video_id} -> {row['status']} via youtube_browser/{row['transcript_source'] or 'none'}")
            maybe_sleep_between_videos(processed_count, args.cooldown_every)
    finally:
        close_browser_session(playwright, context)

    final_rows = build_final_rows(results, existing_rows)

    checkpoint_progress(args.output, results, existing_rows)

    ok_count = sum(1 for item in final_rows if item["status"] == "ok")
    missing_count = sum(1 for item in final_rows if item["status"] == "missing")
    failed_count = sum(1 for item in final_rows if item["status"] == "failed")

    print(f"Saved to: {args.output}")
    print(f"ok={ok_count}, missing={missing_count}, failed={failed_count}")


if __name__ == "__main__":
    main()

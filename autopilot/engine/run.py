#!/usr/bin/env python3
"""Free-first cloud producer. Never switches to a paid service."""
import argparse, base64, hashlib, json, os, re, shutil, subprocess, sys, tempfile, textwrap, time, uuid, wave
from io import BytesIO
from concurrent.futures import ThreadPoolExecutor, as_completed
from html.parser import HTMLParser
from html import unescape as html_unescape
import xml.etree.ElementTree as ET
from datetime import date, datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import quote, unquote, urlparse, parse_qs, urljoin
import requests
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps
from audio_mix import VOICE_PRIORITY_MIX, bed_volume_for, sidechain_music_filter, voice_processing_filter

try:
    from .seo_intelligence import build_topic_queries, discover as seo_discover, load_profile as seo_load_profile
    from .seo_intelligence.storage import load_learning_signals
    from .creative_direction import (
        CHANNEL_BRIEF, CREATIVE_DIRECTION_VERSION, VISUAL_MODE_PROMPTS,
        channel_fit_report, repair_cover_payoff_scene, validate_creative_plan,
    )
    from .motion_graphics import make_motion_graphic_frames, make_ambient_glow_frames
    from .visual_reference import (
        normalize_visual_reference, scene_camera_move, scene_transition,
        scene_visual_prompt_suffix, transition_duration,
    )
except ImportError:  # Direct script execution from the engine directory.
    from seo_intelligence import build_topic_queries, discover as seo_discover, load_profile as seo_load_profile
    from seo_intelligence.storage import load_learning_signals
    from creative_direction import (
        CHANNEL_BRIEF, CREATIVE_DIRECTION_VERSION, VISUAL_MODE_PROMPTS,
        channel_fit_report, repair_cover_payoff_scene, validate_creative_plan,
    )
    from motion_graphics import make_motion_graphic_frames, make_ambient_glow_frames
    from visual_reference import (
        normalize_visual_reference, scene_camera_move, scene_transition,
        scene_visual_prompt_suffix, transition_duration,
    )

RUN_ID = os.environ.get("RUN_ID", str(uuid.uuid4()))
NARRATION_MIN_WORDS = 35
NARRATION_MAX_WORDS = 35
WORK, OUT, IMAGES = Path("work"), Path("work/output"), Path("work/images")
W, H, FPS, SECONDS = 720, 1280, 25, 8
http = requests.Session()
http.headers["User-Agent"] = "ViolinPrinceAutopilot/0.1"
_GDELT_PAUSED_FOR_RUN = False


def reset_gdelt_rate_limit_state() -> None:
    """Reset the GDELT circuit breaker once at the start of a new batch run."""
    global _GDELT_PAUSED_FOR_RUN
    _GDELT_PAUSED_FOR_RUN = False


def _pause_gdelt_for_run() -> None:
    """Disable further GDELT requests for the remainder of this process/run."""
    global _GDELT_PAUSED_FOR_RUN
    _GDELT_PAUSED_FOR_RUN = True


def _gdelt_is_paused_for_run() -> bool:
    return _GDELT_PAUSED_FOR_RUN


class PipelineError(RuntimeError):
    pass


MAX_ARTICLE_EVIDENCE_CHARS = 12_000
MAX_ARTICLE_EVIDENCE_BLOCKS = 80


class ParagraphExtractor(HTMLParser):
    """Extract visible article blocks, including introductions not wrapped in <p>."""
    _BLOCK_TAGS = frozenset({
        "body", "article", "main", "section", "div", "p", "li", "blockquote",
        "h1", "h2", "h3", "h4", "h5", "h6", "dt", "dd", "td", "th", "pre",
    })
    _IGNORED_TAGS = frozenset({
        "script", "style", "noscript", "template", "nav", "footer", "header",
        "aside", "form", "button", "menu",
    })

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self._blocked_tags = []
        self._block_stack = []
        self.paragraphs = []

    def _finish_block(self, frame):
        text_value = re.sub(r"\s+", " ", " ".join(frame[1])).strip()
        if len(text_value) > 50:
            self.paragraphs.append(text_value)

    def handle_starttag(self, tag, attrs):
        tag = tag.casefold()
        if tag in self._IGNORED_TAGS:
            self._blocked_tags.append(tag)
            return
        if self._blocked_tags:
            return
        if tag in self._BLOCK_TAGS:
            self._block_stack.append((tag, []))

    def handle_endtag(self, tag):
        tag = tag.casefold()
        if self._blocked_tags:
            for index in range(len(self._blocked_tags) - 1, -1, -1):
                if self._blocked_tags[index] == tag:
                    del self._blocked_tags[index:]
                    break
            return
        for index in range(len(self._block_stack) - 1, -1, -1):
            if self._block_stack[index][0] == tag:
                for frame in reversed(self._block_stack[index:]):
                    self._finish_block(frame)
                del self._block_stack[index:]
                return

    def handle_data(self, data):
        if not self._blocked_tags and self._block_stack:
            self._block_stack[-1][1].append(data)

    def close(self):
        super().close()
        for frame in reversed(self._block_stack):
            self._finish_block(frame)
        self._block_stack.clear()


def log(message):
    print(f"[{datetime.now(timezone.utc).isoformat()}] {message}", flush=True)


def report(status, message, topic="", title="", key="", url="", metadata=None):
    """Write a concise run status to the GitHub Actions log only."""
    del topic, title, key, url, metadata
    log("Status: " + str(status) + " — " + str(message)[:400])


def claim_run():
    """GitHub Actions is the only scheduler and run controller."""
    log("Run accepted by the GitHub Actions workflow.")


def _validate_creator_violin_recording(path):
    """Accept a real PCM WAV take; never mistake an instrument bank for audio."""
    path = Path(path)
    if path.stat().st_size > 25 * 1024 * 1024:
        raise PipelineError("The violin recording is larger than 25 MB. Export a 24–30 second PCM WAV.")
    try:
        with wave.open(str(path), "rb") as source:
            channels = source.getnchannels()
            sample_rate = source.getframerate()
            sample_width = source.getsampwidth()
            duration = source.getnframes() / max(1, sample_rate)
    except (wave.Error, EOFError, OSError) as exc:
        raise PipelineError(
            "The custom violin asset must be an uncompressed PCM WAV recording. "
            "An SF2/SFZ instrument library is not an audio recording."
        ) from exc
    if channels not in (1, 2):
        raise PipelineError("The violin recording must be mono or stereo.")
    if sample_rate < 22050 or sample_width not in (2, 3, 4):
        raise PipelineError("Export the violin recording as 16-, 24- or 32-bit PCM at 22.05 kHz or higher.")
    if duration < 24.0:
        raise PipelineError(
            f"The violin recording is {duration:.1f} seconds. It must be at least 24 seconds "
            "to avoid abrupt automatic looping."
        )
    return {"duration_seconds": round(duration, 2), "channels": channels, "sample_rate": sample_rate}


def get_audio(
    prefer_creator_assets=True,
    allow_fallback=True,
    allow_sampled_violin=True,
    performance_events=None,
    require_performance_sample=False,
):
    """Load a creator take, a MIDI-synchronized CC0 violin render, or an ambient bed.

    A supplied performance_events map is authoritative: if it cannot be rendered
    from the approved sampled instrument bank, fail instead of substituting a
    different melody or ambient soundtrack.
    """
    configured_path = os.environ.get("VIOLIN_RECORDING_PATH", "").strip()
    recording_path = (
        Path(configured_path) if configured_path
        else Path(__file__).resolve().parent / "assets" / "violin-performance.wav"
    )
    if prefer_creator_assets and recording_path.is_file():
        recording_info = _validate_creator_violin_recording(recording_path)
        log("Using the creator's real violin recording as the music bed.")
        return {
            "filename": recording_path.name,
            "audio_source": "creator_recorded_violin",
            "kind": "uploaded_recording",
            **recording_info,
        }, recording_path.read_bytes()
    if prefer_creator_assets and configured_path:
        log("VIOLIN_RECORDING_PATH was not found; trying the CC0 sampled violin instrument.")
    if not allow_fallback:
        return {"filename": "", "audio_source": "none", "kind": "none"}, b""

    day_seed = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    if allow_sampled_violin:
        # Use a small, checksum-verified CC0 multisample pack only when the
        # caller explicitly permits a sampled violin bed. Educational content
        # can use the ambient bed instead; it must not imply a creator performance.
        try:
            from violin_sampler import create_sampled_violin_bed
            audio_path = WORK / "sampled-violin-background.wav"
            audio_path, sample_info = create_sampled_violin_bed(
                audio_path,
                seed_text=day_seed + ":" + RUN_ID,
                performance_events=performance_events,
            )
            log(
                "Rendered a 24-second solo-violin bed from the CC0 sample pack "
                f"({sample_info.get('zones_used', 0)} sample zones)."
            )
            return {
                **sample_info,
                "filename": audio_path.name,
                "kind": "generated_sampled_instrument",
            }, audio_path.read_bytes()
        except Exception as exc:
            if require_performance_sample:
                raise PipelineError(
                    "The selected MIDI performance could not be rendered from the approved CC0 violin samples; "
                    "refusing to substitute unrelated audio. " + str(exc)[:260]
                ) from exc
            log("CC0 sampled violin unavailable; using the quiet ambient fallback: " + str(exc)[:220])
    else:
        log("CC0 sampled violin disabled for this production; using the ambient bed.")

    from synth_audio import create_ambient_fallback
    audio_path = WORK / "ambient-background-fallback.wav"
    create_ambient_fallback(audio_path, seed_text=day_seed + ":" + RUN_ID)
    audio_asset = {
        "filename": audio_path.name,
        "audio_source": "generated_ambient_fallback",
        "kind": "generated_audio",
    }
    if not allow_sampled_violin:
        # The ambient renderer authors one gentle pulse every 0.5 seconds.
        # Pass that exact generated arrangement (not an inferred beat grid) to
        # audio analysis so every editorial accent is aligned to real score events.
        beat_times = [round(index * 0.5, 4) for index in range(48)]
        audio_asset.update({
            "bpm": 120.0,
            "beat_times": beat_times,
            "downbeats": beat_times[::4],
            "onsets": [],
            "arrangement_event_map": "generated_ambient_120bpm_half_second_pulse_v1",
        })
    return audio_asset, audio_path.read_bytes()

 
MAX_PERFORMANCE_VIDEO_BYTES = 90 * 1024 * 1024
PERFORMANCE_VIDEO_EXTENSIONS = {".mp4", ".mov", ".webm"}


def _validate_performance_video_metadata(filename, size):
    """Validate the identity and size of a private creator video asset."""
    suffix = Path(str(filename or "")).suffix.lower()
    if suffix not in PERFORMANCE_VIDEO_EXTENSIONS:
        raise PipelineError("Creator performance video must be MP4, MOV or WebM.")
    size = int(size or 0)
    if size > MAX_PERFORMANCE_VIDEO_BYTES:
        raise PipelineError("Creator performance video exceeds the 90 MB private-upload limit.")
    if size < 16 * 1024:
        raise PipelineError("Creator performance video is empty or unexpectedly small.")
    return {
        "filename": Path(str(filename)).name,
        "size_bytes": size,
        "content_type": "",
        "available": True,
    }


def _validate_performance_video_asset(filename, media_bytes):
    """Validate supplied video bytes without copying creator media into workflow artifacts."""
    return _validate_performance_video_metadata(filename, len(media_bytes or b""))


def get_creator_performance_video(include_bytes=False, asset_id=None):
    """Load a local creator performance video; no remote media service is used."""
    if asset_id:
        raise PipelineError(
            "This saved package references a remote media asset that is no longer available. "
            "Provide the creator performance video as a local workflow input and prepare the package again."
        )
    configured_path = os.environ.get("VIOLIN_PERFORMANCE_VIDEO_PATH", "").strip()
    video_path = (
        Path(configured_path) if configured_path
        else Path(__file__).resolve().parent / "assets" / "violin-performance.mp4"
    )
    if video_path.is_file():
        checked = _validate_performance_video_metadata(video_path.name, video_path.stat().st_size)
        media_bytes = video_path.read_bytes() if include_bytes else b""
        return {
            **checked,
            "source": "configured_local_file",
            "content_type": "video/mp4" if video_path.suffix.lower() == ".mp4" else "",
        }, media_bytes
    if asset_id:
        raise PipelineError(
            "The prepared private performance-video asset could not be reached. "
            "Supply the creator performance video locally and rerun the Render stage."
        )
    log("No creator performance video is uploaded; Scene 3 will use its prepared visual fallback.")
    return {"available": False, "source": "none"}, b""


def probe_creator_performance_video(path):
    """Inspect a supplied take with ffprobe; do not render unrecognised media."""
    target = Path(path)
    if not target.is_file():
        raise PipelineError("The staged creator performance video is missing.")
    result = subprocess.run(
        [
            "ffprobe", "-v", "error", "-show_entries",
            "format=duration:stream=codec_type,width,height,codec_name",
            "-of", "json", str(target),
        ],
        capture_output=True, text=True,
    )
    if result.returncode:
        raise PipelineError("ffprobe could not inspect the creator performance video: " + result.stderr[-700:])
    try:
        payload = json.loads(result.stdout)
        duration = float(payload.get("format", {}).get("duration", 0))
        streams = payload.get("streams", [])
    except (TypeError, ValueError, json.JSONDecodeError) as exc:
        raise PipelineError("Creator performance video returned invalid media metadata.") from exc
    video = next((item for item in streams if item.get("codec_type") == "video"), None)
    audio = next((item for item in streams if item.get("codec_type") == "audio"), None)
    if not video or duration < 2.0:
        raise PipelineError("Creator performance video must contain at least two seconds of video.")
    if duration > 600:
        raise PipelineError("Creator performance video is longer than the 10-minute input limit.")
    return {
        "duration_seconds": round(duration, 3),
        "has_audio": bool(audio),
        "width": int(video.get("width", 0) or 0),
        "height": int(video.get("height", 0) or 0),
        "video_codec": str(video.get("codec_name") or ""),
        "audio_codec": str(audio.get("codec_name") or "") if audio else "",
    }


def _is_google_host(host):
    host = str(host or "").lower().removeprefix("www.")
    return host == "google.com" or host.endswith(".google.com") or host == "googleusercontent.com" or host.endswith(".googleusercontent.com")


def _is_news_aggregator_host(host):
    """Identify search/news portals that can never serve as final publisher evidence."""
    value = str(host or "").lower().removeprefix("www.").rstrip(".")
    if not value:
        return True
    if _is_google_host(value):
        return True
    blocked_roots = (
        "bing.com", "bing.net", "msn.com", "microsoft.com",
        "duckduckgo.com", "search.yahoo.com", "newsnow.com",
        "flipboard.com", "feedly.com",
    )
    return any(value == root or value.endswith("." + root) for root in blocked_roots)


def _publisher_article_url_from_html(page_text, expected_domain=""):
    """Find a publisher article URL embedded in a news/search interstitial page."""
    expected = _normalized_publisher_domain(expected_domain)
    text_value = html_unescape(str(page_text or "")).replace("\\u003d", "=").replace("\\/", "/")
    candidates = re.findall(r"https?://[^\s\"'<>]+", text_value, flags=re.IGNORECASE)
    expanded = []
    for candidate in candidates:
        candidate = candidate.rstrip("),;\\")
        expanded.append(candidate)
        try:
            parsed = urlparse(candidate)
            for values in parse_qs(parsed.query).values():
                for value in values:
                    decoded = unquote(value)
                    if decoded.startswith(("http://", "https://")):
                        expanded.append(decoded)
        except Exception:
            continue

    ranked = []
    seen_urls = set()
    for candidate in expanded:
        try:
            parsed = urlparse(candidate)
            host = (parsed.hostname or "").lower().removeprefix("www.")
            path = (parsed.path or "").rstrip("/")
            key = source_key(candidate)
            if parsed.scheme not in ("http", "https") or not host or _is_news_aggregator_host(host):
                continue
            if not path or path in ("/rss", "/feed", "/news", "/"):
                continue
            if key in seen_urls:
                continue
            if expected and not (host == expected or host.endswith("." + expected) or expected.endswith("." + host)):
                continue
            seen_urls.add(key)
            ranked.append((3 if expected and host == expected else 1, candidate))
        except Exception:
            continue
    ranked.sort(key=lambda item: item[0], reverse=True)
    return ranked[0][1] if ranked else ""




FRESHNESS_PREFERRED_HOURS = 50
FRESHNESS_MAX_AGE_HOURS = 168


def parse_publication_timestamp(value):
    """Parse an article publication date/time and normalize it to UTC."""
    if isinstance(value, datetime):
        parsed, precision = value, "timestamp"
    elif isinstance(value, date):
        parsed = datetime(value.year, value.month, value.day, tzinfo=timezone.utc)
        precision = "date"
    else:
        raw = str(value or "").strip()
        if not raw:
            return None, "unknown"
        precision = "date" if re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw) else "timestamp"
        try:
            parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            try:
                parsed = parsedate_to_datetime(raw)
            except (TypeError, ValueError, OverflowError):
                return None, "unknown"
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc), precision


def article_freshness(item, as_of=None):
    """Prefer articles <=50h old; accept verified publication dates up to seven days."""
    item = item if isinstance(item, dict) else {}
    published, precision = parse_publication_timestamp(
        item.get("published_at_utc") or item.get("date")
    )
    if published is None:
        return {
            "published_at_utc": "",
            "publication_precision": "unknown",
            "age_hours": None,
            "freshness_status": "unknown",
            "freshness_eligible": False,
        }
    now, _ = parse_publication_timestamp(as_of or datetime.now(timezone.utc))
    if now is None:
        now = datetime.now(timezone.utc)
    age_hours = (now - published).total_seconds() / 3600.0
    if age_hours < -5.0 / 60.0:
        status, eligible = "invalid_future_date", False
    else:
        age_hours = max(0.0, age_hours)
        if age_hours <= FRESHNESS_PREFERRED_HOURS:
            status, eligible = "preferred", True
        elif age_hours <= FRESHNESS_MAX_AGE_HOURS:
            status, eligible = "acceptable", True
        else:
            status, eligible = "stale", False
    return {
        "published_at_utc": published.isoformat().replace("+00:00", "Z"),
        "publication_precision": precision,
        "age_hours": round(age_hours, 2),
        "freshness_status": status,
        "freshness_eligible": eligible,
    }




def _google_news_article_id(url):
    """Return the opaque article token from a Google News RSS/article URL."""
    try:
        parsed = urlparse(str(url or ""))
        if (parsed.hostname or "").lower().removeprefix("www.") != "news.google.com":
            return ""
        match = re.search(r"/(?:rss/)?(?:articles|read)/([A-Za-z0-9_-]+)", parsed.path)
        return match.group(1) if match else ""
    except Exception:
        return ""


def resolve_google_news_article_url(url, interstitial_html, expected_domain=""):
    """Decode a modern Google News wrapper through its article-page RPC."""
    article_id = _google_news_article_id(url)
    if not article_id:
        raise ValueError("Not a Google News article URL.")
    page = str(interstitial_html or "")
    signature_match = re.search(
        r"""data-n-a-sg\s*=\s*(["'])(.*?)\1""", page, flags=re.IGNORECASE | re.DOTALL
    )
    timestamp_match = re.search(
        r"""data-n-a-ts\s*=\s*(["'])(\d+)\1""", page, flags=re.IGNORECASE
    )
    if not signature_match or not timestamp_match:
        raise ValueError("Google News article page did not expose its decoding signature.")
    signature = html_unescape(signature_match.group(2))
    timestamp = int(timestamp_match.group(2))
    try:
        locale = (parse_qs(urlparse(str(url)).query).get("ceid") or ["US:en"])[0]
        if not re.fullmatch(r"[A-Za-z]{2}:[A-Za-z]{2}", locale):
            locale = "US:en"
    except Exception:
        locale = "US:en"

    inner_request = [
        "garturlreq",
        [
            ["X", "X", ["X", "X"], None, None, 1, 1, locale, None, 1,
             None, None, None, None, None, 0, 1],
            "X", "X", 1, [1, 1, 1], 1, 1, None, 0, 0, None, 0,
        ],
        article_id,
        timestamp,
        signature,
    ]
    rpc_request = [[[
        "Fbv4je",
        json.dumps(inner_request, ensure_ascii=False, separators=(",", ":")),
        None,
        "generic",
    ]]]
    body = "f.req=" + quote(
        json.dumps(rpc_request, ensure_ascii=False, separators=(",", ":")),
        safe="",
    )
    response = requests.post(
        "https://news.google.com/_/DotsSplashUi/data/batchexecute",
        data=body,
        headers={
            "User-Agent": "Mozilla/5.0 (compatible; ViolinPrinceAutopilot/0.2)",
            "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8",
            "Origin": "https://news.google.com",
            "Referer": str(url),
            "Accept-Language": "en-US,en;q=0.9",
        },
        timeout=(5, 15),
    )
    response.raise_for_status()

    publisher_url = ""
    for line in str(response.text or "").splitlines():
        candidate_line = line.strip()
        if not candidate_line.startswith("[["):
            continue
        try:
            rows = json.loads(candidate_line)
        except json.JSONDecodeError:
            continue
        for row in rows if isinstance(rows, list) else []:
            if not isinstance(row, list) or len(row) < 3 or row[1] != "Fbv4je":
                continue
            try:
                decoded = json.loads(row[2])
            except (json.JSONDecodeError, TypeError):
                continue
            if isinstance(decoded, list) and len(decoded) > 1:
                value = str(decoded[1] or "").strip()
                if value.startswith(("http://", "https://")):
                    publisher_url = value
                    break
        if publisher_url:
            break

    if not publisher_url:
        raise ValueError("Google News did not return a publisher URL for this article.")
    parsed = urlparse(publisher_url)
    host = (parsed.hostname or "").lower().removeprefix("www.")
    expected = _normalized_publisher_domain(expected_domain)
    if parsed.scheme not in ("http", "https") or not host or _is_news_aggregator_host(host):
        raise ValueError("Google News returned a non-publisher destination.")
    if expected and not (
        host == expected or host.endswith("." + expected) or expected.endswith("." + host)
    ):
        raise ValueError("Google News destination did not match its RSS publisher identity.")
    return publisher_url


def extract_article_page_metadata(html):
    """Read publication date and article identity signals from publisher HTML."""
    text_value = str(html or "")[:1_500_000]
    meta = {}

    def attributes(tag_text):
        return {
            str(key).casefold(): html_unescape(value.strip())
            for key, _quote, value in re.findall(
                r"""([a-zA-Z_:][-a-zA-Z0-9_:.]*)\s*=\s*(["'])(.*?)\2""",
                str(tag_text or ""),
                flags=re.DOTALL,
            )
        }

    for match in re.finditer(r"<meta\b[^>]*>", text_value, flags=re.IGNORECASE | re.DOTALL):
        attrs = attributes(match.group(0))
        key = (attrs.get("property") or attrs.get("name") or attrs.get("itemprop") or "").casefold()
        value = attrs.get("content") or attrs.get("datetime") or ""
        if key and value:
            meta[key] = value.strip()

    page_title = meta.get("og:title") or meta.get("twitter:title") or ""
    headline = meta.get("headline") or meta.get("itemprop:headline") or ""
    if not page_title:
        title_match = re.search(
            r"<title\b[^>]*>(.*?)</title\s*>", text_value,
            flags=re.IGNORECASE | re.DOTALL,
        )
        if title_match:
            page_title = re.sub(
                r"\s+", " ",
                html_unescape(re.sub(r"<[^>]+>", " ", title_match.group(1))),
            ).strip()

    # Specialist reference pages and university course sections often omit
    # Article JSON-LD and use a generic document <title>. Their visible H1/H2
    # still identifies the actual section. Keep these as a separate identity
    # signal; they do not replace direct-page or readable-body checks.
    visible_headings = []
    for match in re.finditer(
        r"<h[1-3]\b[^>]*>(.*?)</h[1-3]\s*>",
        text_value,
        flags=re.IGNORECASE | re.DOTALL,
    ):
        heading = re.sub(
            r"\s+",
            " ",
            html_unescape(re.sub(r"<[^>]+>", " ", match.group(1))),
        ).strip()
        if len(source_tokens(heading)) >= 2 and heading.casefold() not in {
            value.casefold() for value in visible_headings
        }:
            visible_headings.append(heading[:260])
        if len(visible_headings) >= 8:
            break

    og_type_article = str(meta.get("og:type") or "").casefold() == "article"
    published_value = ""
    for key in (
        "article:published_time", "datepublished", "parsely-pub-date",
        "publish-date", "pubdate", "date.created", "dc.date.issued",
    ):
        if meta.get(key):
            published_value = meta[key]
            break

    # Some publishers expose the publication timestamp only in a <time> element.
    if not published_value:
        for match in re.finditer(r"<time\b[^>]*>", text_value, flags=re.IGNORECASE | re.DOTALL):
            attrs = attributes(match.group(0))
            itemprop = str(attrs.get("itemprop") or "").casefold()
            class_or_id = " ".join((str(attrs.get("class") or ""), str(attrs.get("id") or ""))).casefold()
            is_publication_time = (
                "datepublished" in itemprop
                or "date-published" in class_or_id
                or "published" in class_or_id
                or "publish-date" in class_or_id
            )
            if is_publication_time and attrs.get("datetime"):
                published_value = attrs["datetime"]
                break

    article_types = {
        "article", "newsarticle", "reportagenewsarticle", "analysisnewsarticle",
        "opinionnewsarticle", "blogposting", "liveblogposting", "techarticle",
    }
    structured_article = False

    def inspect_jsonld(node):
        nonlocal structured_article, published_value, headline, page_title
        if isinstance(node, dict):
            raw_type = node.get("@type")
            types = raw_type if isinstance(raw_type, list) else [raw_type]
            if any(str(value or "").casefold() in article_types for value in types):
                structured_article = True
                if not published_value:
                    published_value = str(node.get("datePublished") or "")
                if not headline:
                    headline = str(node.get("headline") or "")
                if not page_title:
                    page_title = str(node.get("headline") or node.get("name") or "")
            for value in node.values():
                inspect_jsonld(value)
        elif isinstance(node, list):
            for value in node:
                inspect_jsonld(value)

    for match in re.finditer(
        r"<script\b[^>]*type\s*=\s*['\"]application/ld\+json['\"][^>]*>(.*?)</script\s*>",
        text_value,
        flags=re.IGNORECASE | re.DOTALL,
    ):
        try:
            inspect_jsonld(json.loads(html_unescape(match.group(1)).strip()))
        except (json.JSONDecodeError, TypeError, ValueError):
            continue

    published, _ = parse_publication_timestamp(published_value)
    return {
        "is_article": bool(structured_article or og_type_article),
        "structured_article": structured_article,
        "og_type_article": og_type_article,
        "has_publication_metadata": bool(published),
        "published_at_utc": published.isoformat().replace("+00:00", "Z") if published else "",
        "headline": re.sub(r"\s+", " ", str(headline or "")).strip()[:260],
        "page_title": re.sub(r"\s+", " ", str(page_title or "")).strip()[:260],
        "visible_headings": visible_headings,
    }


def _article_page_url_is_directory(url):
    """Reject category, archive, tag, event-listing and other non-story routes."""
    try:
        parsed = urlparse(str(url or ""))
        segments = [part.casefold() for part in (parsed.path or "").split("/") if part]
        blocked = {
            "category", "categories", "tag", "tags", "tagged", "topic", "topics",
            "archive", "archives", "section", "sections", "search", "latest",
            "directory", "directories", "author", "authors", "page", "all",
            "events", "event", "concerts", "concert", "calendar",
            "programme", "program", "tickets", "schedule", "listings",
            "feed", "rss", "video", "videos",
        }
        if any(segment in blocked for segment in segments):
            return True
        if segments and segments[-1] in {
            "news", "music", "culture", "arts", "features", "articles",
            "latest", "updates", "stories", "violin", "performing-arts",
            "classical", "opera", "film", "science", "technology",
        }:
            return True
        if any(segment.endswith((".tag", ".category", ".archive")) for segment in segments):
            return True
        if segments and segments[0] in {"c", "sections", "topics"}:
            return True
        if len(segments) == 1 and segments[0] in {
            "news", "features", "culture", "arts", "music", "entertainment",
            "research", "science", "technology",
        }:
            return True
        return False
    except Exception:
        return True


def _article_page_verified(item, url, html, metadata):
    """Require a matching story headline; OG article tags alone are not proof."""
    if _article_page_url_is_directory(url):
        return False
    supplied_title = str((item or {}).get("title") or "").strip()
    supplied_tokens = source_tokens(supplied_title)
    if not supplied_tokens:
        return False

    # Some university course pages are genuine, readable subsections whose
    # visible heading is a single meaningful word (for example, "Motive").
    # Do not reject these solely because a page-wide <title> names the whole
    # textbook. A one-token title is accepted only when the exact token is the
    # final word of a short visible heading AND appears in the URL slug. This
    # keeps generic one-word labels from verifying unrelated pages.
    if len(supplied_tokens) == 1:
        token = next(iter(supplied_tokens))
        if token in {
            "home", "welcome", "overview", "contact", "index", "archive",
            "news", "latest", "search", "directory", "articles", "stories",
        }:
            return False
        visible_headings = metadata.get("visible_headings") or []
        path_segments = [
            part for part in (urlparse(str(url or "")).path or "").split("/") if part
        ]
        final_segment = unquote(path_segments[-1]) if path_segments else ""
        final_segment = re.sub(r"([a-z])([A-Z])", r"\1 \2", final_segment)
        slug_tokens = source_tokens(re.sub(r"[-_.]+", " ", final_segment))
        def _ordered_heading_tokens(value):
            words = re.findall(r"[a-z0-9]{3,}", str(value or "").casefold())
            return [word for word in words if word not in SOURCE_MATCH_STOPWORDS]

        exact_section_heading = any(
            2 <= len(heading_tokens) <= 5 and heading_tokens[-1] == token
            for heading_tokens in (
                _ordered_heading_tokens(value) for value in visible_headings
            )
        ) if isinstance(visible_headings, list) else False
        return len(token) >= 4 and token in slug_tokens and exact_section_heading

    title_candidates = [
        str(metadata.get("headline") or "").strip(),
        str(metadata.get("page_title") or "").strip(),
    ]
    visible_headings = metadata.get("visible_headings") or []
    if isinstance(visible_headings, list):
        title_candidates.extend(str(value or "").strip() for value in visible_headings)

    best_overlap = 0.0
    visible_heading_match = False
    for candidate_index, candidate_title in enumerate(title_candidates):
        candidate_tokens = source_tokens(candidate_title)
        if len(candidate_tokens) < 2:
            continue
        overlap = len(supplied_tokens.intersection(candidate_tokens)) / max(
            1, min(len(supplied_tokens), len(candidate_tokens))
        )
        best_overlap = max(best_overlap, overlap)
        # A visible H1/H2/H3 may identify a chapter or subsection even when the
        # publisher omits Article metadata or uses a generic <title>. Require a
        # strong match; a generic heading alone cannot qualify the page.
        if candidate_index >= 2 and overlap >= 0.60:
            visible_heading_match = True

    # A page identity must match either its structured/metadata title or a
    # strongly matching visible heading. The direct URL and readable-body
    # checks remain mandatory in enrich_source_evidence.
    if best_overlap < 0.45:
        return False

    strong_metadata = bool(
        metadata.get("structured_article") or metadata.get("has_publication_metadata")
    )
    if strong_metadata or visible_heading_match:
        return True

    # og:type=article is frequently applied to section/index pages. Without
    # Article JSON-LD or a page publication date, require a multi-segment slug
    # whose text independently matches the discovered article headline.
    segments = [
        part for part in (urlparse(str(url or "")).path or "").split("/") if part
    ]
    if len(segments) < 2:
        return False
    slug_tokens = source_tokens(
        unquote(segments[-1].replace("-", " ").replace("_", " "))
    )
    slug_overlap = len(slug_tokens.intersection(supplied_tokens)) / max(
        1, len(supplied_tokens)
    )
    return slug_overlap >= 0.30


def _story_article_eligibility(item, as_of=None):
    """Return the first auditable reason an article cannot corroborate a story."""
    freshness = article_freshness(item, as_of=as_of)
    if not is_direct_publisher_article(item):
        return False, "not_an_article_specific_publisher_page", freshness
    if item.get("article_page_verified") is not True:
        return False, "article_page_not_verified", freshness
    if len(str(item.get("evidence_text") or "").strip()) < 90:
        return False, "readable_article_evidence_too_short", freshness
    if freshness["freshness_status"] == "unknown":
        return False, "publication_date_missing", freshness
    if freshness["freshness_status"] == "invalid_future_date":
        return False, "publication_date_is_in_the_future", freshness
    if freshness["freshness_status"] == "stale":
        return False, "published_more_than_seven_days_ago", freshness
    return True, "", freshness

def _evergreen_reference_eligibility(item, as_of=None):
    """Validate a stable educational reference without treating it as breaking news."""
    freshness = article_freshness(item, as_of=as_of)
    if not is_direct_publisher_article(item):
        return False, "not_an_article_specific_publisher_page", freshness
    if item.get("article_page_verified") is not True:
        return False, "article_page_not_verified", freshness
    if len(str(item.get("evidence_text") or "").strip()) < 120:
        return False, "readable_reference_evidence_too_short", freshness
    if freshness.get("freshness_status") == "invalid_future_date":
        return False, "reference_publication_date_is_in_the_future", freshness
    return True, "", freshness


EVERGREEN_REFERENCE_HOSTS = frozenset({
    "nature.com", "frontiersin.org", "sciencedirect.com", "springer.com",
    "wiley.com", "aip.org", "physicsworld.com", "soundonsound.com",
    "thestrad.com", "theviolinchannel.com", "violinist.com",
    "openmusictheory.com", "musictheory.net", "khanacademy.org",
    "britannica.com", "libretexts.org", "pressbooks.pub", "euphonics.org",
    # University-authored course content hosted on the UMassCreate teaching platform.
    "fundamentalsofmusictheory.umasscreate.net",
    # McGill University physics course content on bowed-string mechanics.
    "mcgill.ca",
    # Music Theory Online, the scholarly journal of the Society for Music Theory.
    "mtosmt.org",
})


def _is_authoritative_evergreen_reference(value):
    host = _normalized_publisher_domain(value)
    if not host:
        return False
    if host.endswith((".edu", ".gov", ".ac.uk", ".edu.au", ".gov.uk")):
        return True
    return any(host == domain or host.endswith("." + domain) for domain in EVERGREEN_REFERENCE_HOSTS)



def is_direct_publisher_article(item):
    """Reject aggregators, encyclopedia pages, homepages and known directory routes."""
    if isinstance(item, dict):
        url = str(item.get("url") or item.get("publisher_url") or "").strip()
        if item.get("article_page_verified") is False:
            return False
        if str(item.get("article_page_kind") or "").casefold() in {
            "category", "archive", "directory", "event_listing", "homepage",
        }:
            return False
    else:
        url = str(item or "").strip()
    try:
        parsed = urlparse(url)
        host = (parsed.hostname or "").lower().removeprefix("www.")
        path = (parsed.path or "").rstrip("/")
        if parsed.scheme not in ("http", "https") or not host:
            return False
        if _is_news_aggregator_host(host) or host in ("youtube.com", "youtu.be"):
            return False
        if host == "wikipedia.org" or host.endswith(".wikipedia.org") or host == "wikimedia.org" or host.endswith(".wikimedia.org"):
            return False
        if not path or path == "/" or _article_page_url_is_directory(url):
            return False
        return True
    except Exception:
        return False


def _article_recency_priority(item, as_of=None):
    """Rank research leads by verifiable publication recency before expensive resolution."""
    value = ""
    if isinstance(item, dict):
        for field in ("published_at_utc", "date", "published_at", "published"):
            value = str(item.get(field) or "").strip()
            if value:
                break
    published, _precision = parse_publication_timestamp(value)
    if published is None:
        # Unknown dates are lower priority than verified recent items, but are
        # still tried before known-stale material because publisher metadata may
        # provide a date when the article is resolved.
        return (1, 0.0)

    reference = as_of or datetime.now(timezone.utc)
    if reference.tzinfo is None:
        reference = reference.replace(tzinfo=timezone.utc)
    age_hours = (reference.astimezone(timezone.utc) - published).total_seconds() / 3600.0
    if 0.0 <= age_hours <= FRESHNESS_MAX_AGE_HOURS:
        return (3, -age_hours)
    # Future-dated or older-than-policy records are still discovery-only. They
    # must not consume the bounded Google News decode budget ahead of current news.
    return (0, 0.0)


def google_news_decode_allowlist(items, budget=18, as_of=None):
    """Select the newest dated Google News wrappers for the bounded article resolver."""
    candidates = []
    seen = set()
    for item in items:
        if not isinstance(item, dict):
            continue
        url = str(item.get("url") or "").strip()
        if not url or url in seen or not _google_news_article_id(url):
            continue
        seen.add(url)
        candidates.append(item)
    candidates.sort(
        key=lambda item: (
            _article_recency_priority(item, as_of=as_of),
            len(source_tokens(item.get("title", ""))),
        ),
        reverse=True,
    )
    return {
        str(item.get("url") or "").strip()
        for item in candidates[:max(0, int(budget))]
    }


def enrich_source_evidence(items):
    """Resolve discovery URLs, then retain evidence only from a verified article page."""
    request_headers = {"User-Agent": "Mozilla/5.0 (compatible; ViolinPrinceAutopilot/0.3)"}

    def promote_publisher_response(response, item, original_url, resolution_status):
        content_type = response.headers.get("Content-Type", "").lower()
        final_url = str(response.url or original_url)
        final_host = (urlparse(final_url).hostname or "").lower().removeprefix("www.")
        if response.status_code != 200 or "html" not in content_type:
            item["publisher_resolution_status"] = "publisher_response_not_html"
            item["publisher_resolution_error"] = (
                f"Publisher response was not readable HTML (HTTP {response.status_code}, "
                f"content-type {content_type or 'missing'})."
            )[:220]
            return None
        if _is_news_aggregator_host(final_host) or not is_direct_publisher_article(final_url):
            item["publisher_resolution_status"] = "publisher_destination_not_article"
            item["publisher_resolution_error"] = (
                "Resolved destination is an aggregator, homepage, directory, or non-article route: "
                + final_url
            )[:220]
            return None
        metadata = extract_article_page_metadata(response.text)
        if not _article_page_verified(item, final_url, response.text, metadata):
            item["publisher_resolution_status"] = "article_page_identity_mismatch"
            item["publisher_resolution_error"] = (
                "Page identity did not match supplied title "
                + repr(str(item.get("title") or "")[:90])
                + "; page title="
                + repr(str(metadata.get("page_title") or "")[:90])
                + "; headline="
                + repr(str(metadata.get("headline") or "")[:90])
                + "; visible headings="
                + repr([str(value)[:70] for value in metadata.get("visible_headings", [])[:4]])
            )[:220]
            return None
        parser = ParagraphExtractor()
        parser.feed(response.text[:1_500_000])
        parser.close()
        # Keep enough verified body text for exact evidence quotes later in an
        # article, and include visible introductory div/section blocks that
        # some older university reference pages do not wrap in <p> elements.
        excerpt = " ".join(parser.paragraphs[:MAX_ARTICLE_EVIDENCE_BLOCKS])[
            :MAX_ARTICLE_EVIDENCE_CHARS
        ]
        if len(excerpt) < 90:
            item["publisher_resolution_status"] = "publisher_body_too_short"
            item["publisher_resolution_error"] = (
                f"Verified page exposed only {len(excerpt)} readable paragraph characters; at least 90 are required."
            )[:220]
            return None

        item["source_url_original"] = str(original_url or "")
        item["url"] = final_url
        item["publisher_url"] = final_url
        item["publisher_domain"] = final_host
        item["evidence_text"] = excerpt
        item["link_type"] = "publisher_article"
        item["article_page_verified"] = True
        item["article_page_kind"] = (
            "structured_article_title_matched" if metadata.get("structured_article")
            else "og_article_title_matched" if metadata.get("og_type_article")
            else "article_title_matched"
        )
        item["publisher_resolution_status"] = resolution_status
        item.pop("publisher_resolution_error", None)
        if metadata.get("published_at_utc"):
            item["published_at_utc"] = metadata["published_at_utc"]
            item["publication_date_source"] = "publisher_article_metadata"
        elif item.get("date"):
            published, _precision = parse_publication_timestamp(item.get("date"))
            if published:
                # Google/Bing RSS dates remain attached to this exact, publisher-
                # matched article. They are a fallback only when the page has none.
                item["published_at_utc"] = published.isoformat().replace("+00:00", "Z")
                item["publication_date_source"] = "publisher_matched_rss_pubdate"
        return item

    transient_statuses = frozenset({408, 425, 429, 500, 502, 503, 504})

    def request_with_retry(url):
        """Retry one transient publisher-fetch failure without masking permanent errors."""
        for attempt in range(2):
            try:
                response = requests.get(
                    url,
                    headers=request_headers,
                    timeout=(5, 12),
                    allow_redirects=True,
                )
            except requests.RequestException:
                if attempt == 0:
                    time.sleep(0.75)
                    continue
                raise

            if int(response.status_code) in transient_statuses and attempt == 0:
                delay = 0.75
                retry_after = response.headers.get("Retry-After", "")
                try:
                    delay = max(0.0, min(float(retry_after), 2.0))
                except (TypeError, ValueError):
                    pass
                time.sleep(delay)
                continue
            return response
        raise RuntimeError("Publisher request retry loop exhausted unexpectedly.")

    def publisher_page(url, source_item, original_url, resolution_status):
        response = request_with_retry(url)
        return promote_publisher_response(
            response, source_item, original_url, resolution_status
        )

    def fetch_one(item, google_decode_allowed=False):
        original_url = str(item.get("url") or "")
        if not original_url.startswith(("http://", "https://")):
            return item
        try:
            response = request_with_retry(original_url)
            final_url = str(response.url or original_url)
            final_host = (urlparse(final_url).hostname or "").lower().removeprefix("www.")
            content_type = response.headers.get("Content-Type", "").lower()

            if response.status_code != 200 or "html" not in content_type:
                item["publisher_resolution_status"] = "publisher_response_not_html"
                item["publisher_resolution_error"] = (
                    f"HTTP {response.status_code}; content-type {content_type or 'missing'}; "
                    f"final URL {final_url[:100]}."
                )[:220]

            if response.status_code == 200 and "html" in content_type:
                # Direct publisher URLs need only one fetch. Article title matching is
                # still mandatory; Article/OG metadata alone cannot qualify a section page.
                if not _is_news_aggregator_host(final_host) and is_direct_publisher_article(final_url):
                    promoted = promote_publisher_response(
                        response, item, original_url, "direct_publisher_url"
                    )
                    if promoted:
                        return promoted

                # Current Google News RSS IDs are opaque. The article wrapper embeds a
                # signature and timestamp for Google's batchexecute resolver; a plain
                # redirect or URL scrape does not reliably expose the publisher URL.
                if _google_news_article_id(original_url):
                    if google_decode_allowed:
                        try:
                            resolved_url = resolve_google_news_article_url(
                                original_url,
                                response.text,
                                expected_domain=item.get("publisher_domain", ""),
                            )
                            promoted = publisher_page(
                                resolved_url,
                                item,
                                original_url,
                                "resolved_via_google_news_batchexecute",
                            )
                            if promoted:
                                return promoted
                            if not item.get("publisher_resolution_error"):
                                item["publisher_resolution_error"] = (
                                    "Decoded publisher page failed article-title or readable-body verification."
                                )
                        except Exception as exc:
                            item["publisher_resolution_error"] = str(exc)[:220]
                    else:
                        item["publisher_resolution_error"] = (
                            "Google News decode budget reached for this research pass."
                        )
                    # Keep the more specific status and page-identity diagnostic
                    # set by promote_publisher_response when a publisher page was fetched.
                    item.setdefault("publisher_resolution_status", "unresolved_google_news")
                else:
                    # Bing and other discovery pages may expose a direct publisher link
                    # in their HTML; resolve it only when the publisher identity matches.
                    expected_domain = item.get("publisher_domain", "")
                    resolved = _publisher_article_url_from_html(
                        response.text[:1_500_000], expected_domain
                    )
                    if resolved:
                        promoted = publisher_page(
                            resolved, item, original_url, "resolved_from_discovery_interstitial"
                        )
                        if promoted:
                            return promoted
                        # Preserve the precise status and page identity details from the
                        # attempted publisher fetch instead of replacing them with a generic message.
                        if not item.get("publisher_resolution_error"):
                            item["publisher_resolution_error"] = (
                                "Extracted publisher page failed article-title or readable-body verification."
                            )

            item.pop("publisher_url", None)
            item.pop("evidence_text", None)
            item["article_page_verified"] = False
            item["article_page_kind"] = "non_article_or_unverified_page"
            item["link_type"] = "discovery_lead"
            item.setdefault("publisher_resolution_status", "article_page_unverified")
        except Exception as exc:
            item.pop("publisher_url", None)
            item.pop("evidence_text", None)
            item["article_page_verified"] = False
            item["article_page_kind"] = "non_article_or_unverified_page"
            item["link_type"] = "discovery_lead"
            item["publisher_resolution_status"] = "fetch_failed"
            item["publisher_resolution_error"] = str(exc)[:220]
            log("Article evidence unavailable: " + str(exc)[:120])
        return item

    candidates = items[:240]
    if not candidates:
        return items
    # Decoding costs two requests per Google News article. Bound the first pass and
    # prioritize the most relevant (already ranked) Google links to avoid rate bursts.
    google_decode_allowlist = google_news_decode_allowlist(candidates, budget=18)
    completed = {}
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = {
            pool.submit(
                fetch_one,
                dict(item),
                str(item.get("url") or "") in google_decode_allowlist,
            ): item.get("url")
            for item in candidates
        }
        for future in as_completed(futures):
            try:
                result = future.result()
                completed[futures[future]] = result
            except Exception:
                pass
    enriched = [completed.get(item.get("url"), item) for item in candidates]
    enriched_urls = {item.get("url") for item in candidates}
    return enriched + [item for item in items if item.get("url") not in enriched_urls]


def google_news_item_record(item, region, label):
    """Keep the publisher identity exposed by Google News RSS <source> metadata."""
    source_node = item.find("source")
    publisher_name = (source_node.text or "").strip() if source_node is not None else ""
    publisher_home = (source_node.get("url") or "").strip() if source_node is not None else ""
    publisher_domain = urlparse(publisher_home).netloc.lower().removeprefix("www.")
    raw_title = (item.findtext("title") or "").strip()
    if publisher_name and raw_title.casefold().endswith((" - " + publisher_name).casefold()):
        raw_title = raw_title[:-(len(publisher_name) + 3)].strip()
    description = re.sub(r"<[^>]+>", " ", item.findtext("description") or "")
    description = " ".join(description.split())
    return {
        "title": raw_title[:220],
        # Google News descriptions are often headline clusters, not article text.
        "summary": description[:500],
        "url": (item.findtext("link") or "").strip(),
        "date": (item.findtext("pubDate") or "")[:90],
        "source": publisher_name or ("Google News " + region + " - " + label),
        "publisher_name": publisher_name,
        "publisher_home": publisher_home,
        "publisher_domain": publisher_domain,
        "source_feed": "Google News " + region + " - " + label,
    }


def planner_research_items(items):
    """Give the planner topic leads while keeping stable, traceable source IDs."""
    fields = (
        "title", "summary", "evidence_text", "publisher_name",
        "publisher_home", "publisher_domain", "url", "date", "source",
        "published_at_utc", "publication_date_source",
        "article_page_verified", "article_page_kind", "source_url_original",
        "publisher_resolution_status", "publisher_resolution_error"
    )
    selected = []
    for item in items[:350]:
        if not item.get("title") or not item.get("url"):
            continue
        direct = is_direct_publisher_article(item)
        domain = str(item.get("publisher_domain") or urlparse(item.get("url", "")).netloc).lower().removeprefix("www.")
        record = {key: item.get(key, "") for key in fields}
        record["publisher_domain"] = domain
        record["source_eligibility"] = "direct_publisher_article" if direct else "discovery_only"
        record["link_type"] = "publisher_article" if direct else "discovery_lead"
        if not direct:
            record["summary"] = ""
            record["evidence_text"] = ""
        stable_url = source_key(item.get("url"))
        stable_identity = stable_url or (
            str(domain) + "|" + re.sub(r"\s+", " ", str(item.get("title", "")).casefold()).strip()
        )
        digest = hashlib.sha256(stable_identity.encode("utf-8")).hexdigest()[:16].upper()
        record["source_id"] = str(item.get("source_id") or ("SRC_" + digest))
        selected.append(record)
    return selected


SOURCE_MATCH_STOPWORDS = {
    "about", "after", "again", "also", "and", "are", "around", "been", "before",
    "being", "but", "can", "could", "from", "have", "into", "its", "just", "more",
    "most", "new", "now", "one", "our", "out", "over", "she", "some", "than",
    "that", "the", "their", "them", "there", "these", "they", "this", "through",
    "today", "very", "was", "were", "what", "when", "where", "which", "with",
    "would", "you", "your", "music", "song", "songs", "story", "global", "world",
}


def source_key(value):
    """Normalize URLs so tracking queries, fragments, and www do not break matching."""
    parsed = urlparse(str(value or "").strip())
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return ""
    host = (parsed.hostname or "").lower().removeprefix("www.")
    path = unquote(parsed.path or "").rstrip("/")
    return host + path


def source_tokens(value):
    words = re.findall(r"[a-z0-9]{3,}", str(value or "").casefold())
    return {word for word in words if word not in SOURCE_MATCH_STOPWORDS}


def source_relevance_score(plan, item):
    """Measure overlap with the full story claim, not only its short title."""
    core = source_tokens(" ".join(
        str(plan.get(key, ""))
        for key in ("topic", "title", "description")
    ))
    if not core:
        core = source_tokens(plan.get("narration_script", ""))
    article = source_tokens(" ".join(str(item.get(key, "")) for key in (
        "title", "evidence_text"
    )))
    if not core or not article:
        return 0.0
    return len(core.intersection(article)) / len(core)


_GENERIC_ENTITY_WORDS = {
    "about", "advanced", "album", "animation", "animated", "animations",
    "artist", "artists", "classical", "cinema", "cinematic", "computer",
    "concert", "digital", "discovery", "entertainment", "film", "films",
    "future", "industry", "instrument", "instruments", "lullaby", "melancholy",
    "movie", "movies", "music", "musical", "new", "original", "performance",
    "real", "realistic", "release", "released", "score", "scores", "science",
    "scientific", "song", "songs", "sound", "sounds", "soundtrack", "space",
    "technology", "the", "theater", "theaters", "theatre", "theatres",
    "traditional", "tv", "television", "violin", "virtual", "weekly", "world",
}


def story_entity_anchor_groups(plan):
    """Extract named subject anchors that a source must mention to corroborate the story."""
    values = " ".join(
        str(plan.get(key, ""))
        for key in ("topic", "title", "description", "hook", "narration_script")
    )
    groups = []
    seen = set()

    # Acronyms and initialisms are strong, compact identifiers (MIT, NASA, ESA).
    for match in re.findall(r"\b[A-Z]{2,}\b", values):
        token = match.casefold()
        if token not in _GENERIC_ENTITY_WORDS and token not in seen:
            seen.add(token)
            groups.append({token})

    # Multi-word proper names, such as "Roman Space Telescope" or "Alena Baeva".
    for match in re.findall(
        r"\b[A-Z][a-zÀ-ÖØ-öø-ÿ’'-]+(?:\s+[A-Z][a-zÀ-ÖØ-öø-ÿ’'-]+)+\b",
        values,
    ):
        tokens = source_tokens(match)
        tokens = {token for token in tokens if token not in _GENERIC_ENTITY_WORDS}
        if tokens and tokens not in groups:
            groups.append(tokens)

    # Single distinctive title/topic names such as "Mozart" or "Eurovision".
    for field in ("topic", "title"):
        for match in re.findall(r"\b[A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ’'-]{2,}\b", str(plan.get(field, ""))):
            token = match.casefold()
            if token in _GENERIC_ENTITY_WORDS or token in seen:
                continue
            seen.add(token)
            groups.append({token})

    return groups


def source_supports_story(plan, item, minimum_score=0.20):
    """Require both story-level relevance and a named-entity anchor when one exists."""
    score = source_relevance_score(plan, item)
    if score < minimum_score:
        return False
    anchors = story_entity_anchor_groups(plan)
    if not anchors:
        return True
    article = source_tokens(" ".join(
        str(item.get(key, "")) for key in ("title", "evidence_text")
    ))
    return any(group.issubset(article) for group in anchors)

def source_supports_evergreen_reference(plan, item, minimum_score=0.18):
    """Require several topic-specific terms without treating a sentence-case first word as a person."""
    core = source_tokens(" ".join(
        str(plan.get(key, "")) for key in ("topic", "title", "description", "core_claim")
    ))
    article = source_tokens(" ".join(
        str(item.get(key, "")) for key in ("title", "evidence_text")
    ))
    distinctive = core - _GENERIC_ENTITY_WORDS
    shared = distinctive.intersection(article)
    return (
        source_relevance_score(plan, item) >= minimum_score
        and len(shared) >= min(3, len(distinctive))
    )


def _normalized_publisher_domain(value):
    """Normalize a publisher hostname supplied with or without a URL scheme."""
    text_value = str(value or "").strip().lower()
    if not text_value:
        return ""
    parsed = urlparse(text_value if "://" in text_value else "//" + text_value)
    return (parsed.hostname or "").lower().removeprefix("www.").rstrip(".")


_COMMON_SECOND_LEVEL_PUBLIC_SUFFIXES = {
    "ac.uk", "co.uk", "gov.uk", "ltd.uk", "me.uk", "net.uk", "org.uk", "plc.uk",
    "com.au", "net.au", "org.au", "edu.au", "gov.au",
    "co.in", "firm.in", "net.in", "org.in", "gen.in", "ind.in",
    "co.nz", "net.nz", "org.nz", "govt.nz", "ac.nz",
    "com.br", "net.br", "org.br",
    "com.cn", "net.cn", "org.cn", "gov.cn",
    "com.sg", "net.sg", "org.sg", "gov.sg",
    "co.za", "net.za", "org.za",
    "co.jp", "ne.jp", "or.jp", "ac.jp", "go.jp",
}


def publisher_family_domain(value):
    """Collapse subdomains to one publisher family (e.g. news.mit.edu → mit.edu)."""
    host = _normalized_publisher_domain(value)
    if not host:
        return ""
    labels = host.split(".")
    if len(labels) <= 2:
        return host
    last_two = ".".join(labels[-2:])
    if last_two in _COMMON_SECOND_LEVEL_PUBLIC_SUFFIXES and len(labels) >= 3:
        return ".".join(labels[-3:])
    return last_two


def _publisher_domains_match(left, right):
    """Match an exact publisher host or a genuine parent/subdomain relationship."""
    a = _normalized_publisher_domain(left)
    b = _normalized_publisher_domain(right)
    return bool(a and b and (a == b or a.endswith("." + b) or b.endswith("." + a)))


def resolve_plan_sources(plan, research_items):
    """Resolve stable IDs, URLs, titles, and publisher domains to direct articles."""
    candidates = [
        item for item in research_items
        if item.get("title") and is_direct_publisher_article(item)
        and _normalized_publisher_domain(item.get("publisher_domain") or urlparse(item.get("url", "")).netloc)
    ]
    by_id = {str(item.get("source_id", "")).strip().upper(): item for item in candidates}
    by_url = {source_key(item.get("url", "")): item for item in candidates if source_key(item.get("url", ""))}

    references = plan.get("sources") or plan.get("source_reference_hints") or []
    if isinstance(references, (str, dict)):
        references = [references]
    if not isinstance(references, list):
        references = []

    selected = []
    for reference in references[:8]:
        if isinstance(reference, dict):
            hints = [
                reference.get("source_id"), reference.get("id"), reference.get("url"),
                reference.get("title"), reference.get("publisher_domain"),
                reference.get("publisher_name"), reference.get("publisher"),
            ]
        else:
            hints = [reference]

        matched = None
        for raw_hint in hints:
            value = str(raw_hint or "").strip()
            if not value:
                continue
            matched = by_id.get(value.upper())
            if matched:
                break
            normalized_url = source_key(value)
            if normalized_url:
                matched = by_url.get(normalized_url)
                if matched:
                    break

            normalized = " ".join(re.findall(r"[a-z0-9]+", value.casefold()))
            for item in candidates:
                title = " ".join(re.findall(r"[a-z0-9]+", str(item.get("title", "")).casefold()))
                publisher = " ".join(re.findall(r"[a-z0-9]+", str(item.get("publisher_name", "")).casefold()))
                domain = _normalized_publisher_domain(item.get("publisher_domain"))
                if normalized and normalized in (title, publisher):
                    matched = item
                    break
                if _publisher_domains_match(value, domain):
                    matched = item
                    break
            if matched:
                break

        if matched and matched.get("url") not in [item.get("url") for item in selected]:
            selected.append(matched)

    if selected:
        return selected[:5]

    ranked = sorted(
        ((source_relevance_score(plan, item), item) for item in candidates),
        key=lambda pair: pair[0],
        reverse=True,
    )
    if ranked and ranked[0][0] >= 0.16:
        score, item = ranked[0]
        log(
            "Planner source references did not resolve; selected the closest supplied "
            f"direct publisher article by topic overlap ({score:.0%}): "
            f"{item.get('publisher_name') or item.get('publisher_domain')}."
        )
        return [item]
    return []


GDELT_MUSIC_DISCOVERY_QUERY = (
    '(music OR musician OR violin OR viola OR cello OR fiddle OR orchestra OR composer '
    'OR soundtrack OR piano OR guitar OR instrument OR melody OR harmony OR rhythm '
    'OR recording OR acoustics OR "music production" OR "music technology" '
    'OR "music theory" OR "string vibration")'
)


def research():
    """Discover publisher article leads broadly, prioritising music-relevant direct links."""
    items = []
    r = None
    try:
        if not _gdelt_is_paused_for_run():
            r = http.get("https://api.gdeltproject.org/api/v2/doc/doc",
                         params={"query": GDELT_MUSIC_DISCOVERY_QUERY,
                                 "mode": "ArtList", "format": "json", "maxrecords": "40",
                                 "sort": "HybridRel", "timespan": "7d"}, timeout=25)
            if r.status_code == 429:
                _pause_gdelt_for_run()
                log("GDELT returned HTTP 429; pausing it for the entire batch and continuing with RSS and web search.")
            else:
                r.raise_for_status()
        else:
            r = None
        for article in (r.json().get("articles", []) if r is not None and r.status_code < 400 else []):
            if article.get("title") and article.get("url"):
                article_url = str(article["url"])
                article_domain = str(article.get("domain") or urlparse(article_url).netloc).lower().removeprefix("www.")
                items.append({
                    "title": str(article["title"])[:220], "summary": "",
                    "url": article_url, "date": "",
                            "discovered_at": str(article.get("seendate", "")),
                    "source": article_domain or "GDELT",
                    "publisher_name": article_domain,
                    "publisher_domain": article_domain,
                    "source_feed": "GDELT broad research",
                    "link_type": "discovery_lead",
                })
    except Exception as exc:
        if getattr(getattr(exc, "response", None), "status_code", None) == 429:
            _pause_gdelt_for_run()
            log("GDELT returned HTTP 429; pausing it for the entire batch and continuing with RSS and web search.")
        else:
            log("GDELT unavailable: " + str(exc)[:160])

    qs = [
        ("violin acoustics OR string vibration OR bow friction OR instrument design", "Violin science"),
        ("music perception OR melody psychology OR rhythm science OR harmony", "Music perception"),
        ("music production OR recording techniques OR sound design OR timbre", "Music production"),
        ("song structure OR melody analysis OR arrangement OR orchestration", "Song anatomy"),
        ("instrument acoustics OR violin resonance OR sound waves OR musical mechanisms", "Instrument facts"),
    ]
    for region in ("US", "GB", "IN"):
        for query, label in qs:
            try:
                req = requests.Request(
                    "GET",
                    "https://news.google.com/rss/search",
                    params={"q": query, "hl": "en", "gl": region, "ceid": region + ":en"}
                ).prepare()
                r = http.get(req.url, timeout=20)
                r.raise_for_status()
                root = ET.fromstring(r.content)
                for it in root.findall(".//item")[:8]:
                    title, link = (it.findtext("title") or "").strip(), (it.findtext("link") or "").strip()
                    if title and link:
                        items.append(google_news_item_record(it, region, label))
            except Exception as exc:
                log(region + " " + label + " RSS unavailable: " + str(exc)[:140])

    # DuckDuckGo exposes direct outbound publisher URLs. These are still only
    # discovery leads until enrich_source_evidence fetches and reads the article.
    ddg_queries = [
        "violin acoustics string vibration bow friction instrument research",
        "why melodies sound emotional music perception research",
        "how instruments produce sound timbre resonance acoustics",
        "song structure arrangement harmony rhythm music production explanation",
        "music technology sound design recording techniques research",
    ]
    ddg_count = 0
    for query in ddg_queries:
        try:
            request = requests.Request(
                "GET",
                "https://html.duckduckgo.com/html/",
                params={"q": query},
            ).prepare()
            response = http.get(
                request.url,
                headers={"User-Agent": "Mozilla/5.0 (compatible; ViolinPrinceAutopilot/0.2)"},
                timeout=12,
            )
            response.raise_for_status()
            records = duckduckgo_search_records(response.text, label="DuckDuckGo broad publisher discovery")
            items.extend(records[:18])
            ddg_count += len(records[:18])
        except Exception as exc:
            log("DuckDuckGo broad research unavailable for " + query[:55] + ": " + str(exc)[:130])

    unique = {}
    for item in items:
        key = source_key(item.get("url")) or str(item.get("url") or "").split("?")[0].rstrip("/")
        if key:
            unique.setdefault(key, item)

    # Prefer real publisher article URLs over aggregator redirects during the
    # bounded enrichment pass; direct URLs are not trusted until their bodies load.
    def discovery_priority(item):
        direct_url = is_direct_publisher_article(item)
        feed = str(item.get("source_feed") or "")
        feed_priority = 0 if "DuckDuckGo" in feed else (1 if "GDELT" in feed else 2)
        title_quality = min(len(source_tokens(item.get("title", ""))), 20)
        return (
            _article_recency_priority(item),
            1 if direct_url else 0,
            2 - feed_priority,
            title_quality,
        )

    result = sorted(unique.values(), key=discovery_priority, reverse=True)[:120]
    if not result:
        raise PipelineError("All free research feeds were unavailable; no video created.")
    result = enrich_source_evidence(result)
    WORK.mkdir(exist_ok=True)
    (WORK / "research.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    readable = sum(
        1 for item in result
        if is_direct_publisher_article(item) and len(str(item.get("evidence_text") or "").strip()) >= 90
    )
    log(
        f"Broad research collected {len(result)} unique leads, including {ddg_count} DuckDuckGo publisher links; "
        f"{readable} direct publisher pages have readable article evidence."
    )
    return result

def story_search_phrases(plan, existing_items=None):
    """Build searches from the factual description and named story subject first."""
    values = []
    topic = re.sub(r"\s+", " ", str(plan.get("topic") or "")).strip()
    title = re.sub(r"\s+", " ", str(plan.get("title") or "")).strip()
    description = re.sub(r"\s+", " ", str(plan.get("description") or "")).strip()

    def add(value):
        phrase = re.sub(r"\s+", " ", str(value or "")).strip(" -:;,.")
        if len(phrase) >= 6 and len(phrase.split()) >= 2:
            if phrase.casefold() not in {item.casefold() for item in values}:
                values.append(phrase[:160])

    # Search the named subject stated in the factual description before generic
    # topic/title wording. This prevents a broad theme replacing the real story.
    for match in re.findall(
        r"\b[A-Z][A-Za-z’'-]+(?:\s+[A-Z][A-Za-z’'-]+){1,4}\b",
        description,
    ):
        phrase = re.sub(r"\s+", " ", match).strip()
        if phrase.casefold().split()[0] not in {"from", "how", "why", "what", "when", "where", "the", "this"}:
            add(phrase)

    for text_value in (topic, title):
        for match in re.findall(r"\b[A-Z][A-Za-z’'-]+(?:\s+[A-Z][A-Za-z’'-]+){1,3}\b", text_value):
            phrase = re.sub(r"\s+", " ", match).strip()
            if phrase.casefold().split()[0] not in {"from", "how", "why", "what", "when", "where", "the", "this"}:
                add(phrase)

    add(description)
    add(topic)
    add(title)

    stopwords = {
        "about", "after", "also", "and", "are", "from", "how", "into", "its",
        "new", "of", "our", "the", "their", "this", "through", "was", "what",
        "when", "where", "which", "with", "uses", "using", "exploring",
    }
    keywords = [
        word for word in re.findall(r"[a-z0-9]+", (description + " " + topic + " " + title).casefold())
        if len(word) > 2 and word not in stopwords
    ]
    compact_keywords = list(dict.fromkeys(keywords))[:10]
    if len(compact_keywords) >= 2:
        add(" ".join(compact_keywords))

    # Search only strong seed-headline matches. Discovery leads remain untrusted
    # until their publisher article is fetched and its body verified.
    ranked_seed = sorted(
        (
            (source_relevance_score(plan, item), item)
            for item in (existing_items or [])
            if isinstance(item, dict) and item.get("title")
        ),
        key=lambda pair: pair[0],
        reverse=True,
    )
    for score, item in ranked_seed:
        seed_minimum = 0.15 if str(plan.get("description") or "").strip() else 0.30
        if source_supports_story(plan, item, minimum_score=seed_minimum):
            add(item.get("title", ""))
        if len(values) >= 6:
            break

    return values[:6]


def story_primary_entity_groups(plan):
    """Identify the actual named subject from the factual description."""
    description = str(plan.get("description") or "").strip()
    groups = []
    for match in re.findall(
        r"\b[A-Z][A-Za-zÀ-ÖØ-öø-ÿ’'-]+(?:\s+[A-Z][A-Za-zÀ-ÖØ-öø-ÿ’'-]+)+\b",
        description,
    ):
        tokens = source_tokens(match) - _GENERIC_ENTITY_WORDS
        acronyms = {
            token.casefold() for token in re.findall(r"\b[A-Z]{2,}\b", match)
        }
        # A named object such as "Roman Space Telescope" is the primary anchor;
        # the organization acronym (NASA) is useful but should not be mandatory.
        tokens -= acronyms
        if len(tokens) >= 2 and tokens not in groups:
            groups.append(tokens)

    # Prefer the longest named entity, e.g. {"roman", "telescope"}, over a
    # broad acronym such as NASA that could appear in unrelated space coverage.
    groups.sort(key=lambda value: (len(value), len(" ".join(sorted(value)))), reverse=True)
    if groups:
        return groups[:2]

    for match in re.findall(r"\b[A-Z]{2,}\b", description):
        token = match.casefold()
        if token not in _GENERIC_ENTITY_WORDS:
            groups.append({token})
    return groups[:2]


def story_description_claim_tokens(plan):
    """Return the distinctive factual words a source should corroborate."""
    description = source_tokens(plan.get("description", ""))
    generic_verbs = {
        "exploring", "explores", "uses", "using", "use", "helps", "help",
        "shows", "showing", "offers", "provides", "features", "featuring",
        "about", "based", "designed", "describes", "examines",
    }
    entity_tokens = set().union(*story_primary_entity_groups(plan)) if story_primary_entity_groups(plan) else set()
    return description - _GENERIC_ENTITY_WORDS - SOURCE_MATCH_STOPWORDS - generic_verbs - entity_tokens


def source_supports_story(plan, item, minimum_score=0.20):
    """Require the named subject and a substantive match to the factual description."""
    score = source_relevance_score(plan, item)
    if score < minimum_score:
        return False

    article = source_tokens(" ".join(
        str(item.get(key, "")) for key in ("title", "evidence_text")
    ))

    primary_entities = story_primary_entity_groups(plan)
    if not primary_entities:
        # When the factual description is absent (e.g. a seed-search helper),
        # fall back to the story's named entities rather than generic topic words.
        primary_entities = story_entity_anchor_groups(plan)
    if primary_entities and not any(group.issubset(article) for group in primary_entities):
        return False

    claim_tokens = story_description_claim_tokens(plan)
    if len(claim_tokens) >= 2:
        matched = len(claim_tokens.intersection(article))
        required = min(2, len(claim_tokens))
        if matched < required:
            return False
    elif claim_tokens and not claim_tokens.issubset(article):
        return False

    return True


_EDITORIAL_TIMELINE_LABELS = frozenset({
    "hook",
    "curiosity hook",
    "opening hook",
    "opening",
    "setup",
    "context",
    "explanation",
    "mechanism explanation",
    "mechanism reveal",
    "reveal",
    "visual explanation",
    "musical payoff",
    "performance payoff",
    "cover payoff",
    "closing payoff",
    "payoff",
    "outro",
    "conclusion",
})
_TIMECODED_EDITORIAL_SEGMENT = re.compile(
    r"^\s*\d+(?:\.\d+)?\s*(?:-|–|to)\s*\d+(?:\.\d+)?"
    r"\s*(?:s|secs?|seconds?)\s*(?::\s*(.*?)\s*)?$",
    flags=re.IGNORECASE,
)


def is_nonfactual_editorial_timeline_marker(event, event_date="", status="unknown"):
    """Recognize only exact editorial labels or bare time ranges, never factual claims."""
    if str(event_date or "").strip() or str(status or "unknown").strip().casefold() != "unknown":
        return False
    raw_event = re.sub(r"\s+", " ", str(event or "")).strip()
    normalized_event = re.sub(r"[^a-z0-9 ]+", " ", raw_event.casefold())
    normalized_event = re.sub(r"\s+", " ", normalized_event).strip()
    if normalized_event in _EDITORIAL_TIMELINE_LABELS:
        return True
    # A numbered scene/shot/segment/part label is a production instruction,
    # not a factual assertion. Keep the match exact so appended claims are
    # still sent through source verification.
    if re.fullmatch(r"(?:scene|shot|segment|part)\s+\d{1,2}", normalized_event):
        return True

    match = _TIMECODED_EDITORIAL_SEGMENT.match(raw_event)
    if not match:
        return False
    raw_label = match.group(1)
    if raw_label is None or not raw_label.strip():
        return True
    label = re.sub(r"\s+", " ", raw_label).strip(" .:;—–-").casefold()
    label = re.sub(r"[^a-z0-9 ]+", " ", label)
    label = re.sub(r"\s+", " ", label).strip()
    return (
        label in _EDITORIAL_TIMELINE_LABELS
        or re.fullmatch(r"(?:scene|shot|segment|part)\s+\d{1,2}", label) is not None
    )


def validate_and_bind_timeline_sources(plan, verified_sources):
    """Bind each dated/factual timeline event to a verified article supporting it."""
    timeline = plan.get("timeline", [])
    if isinstance(timeline, dict):
        timeline = [timeline]
    if not isinstance(timeline, list) or not timeline:
        plan["timeline"] = []
        return []

    evidence = []
    for index, entry in enumerate(timeline[:20]):
        if isinstance(entry, str):
            event_text = entry.strip()
            if not event_text:
                continue
            # Some planner responses express timeline entries as short strings.
            # Normalize those to event records, then run the same source/date
            # verification as structured events; the text is not treated as evidence.
            entry = {
                "event": event_text,
                "date": "",
                "status": "unknown",
                "source_ids": [],
            }
            timeline[index] = entry
        if not isinstance(entry, dict):
            raise PipelineError(
                "Story quality gate blocked: timeline contains a malformed event without a source record."
            )
        event = str(entry.get("event") or entry.get("description") or "").strip()
        event_date = str(entry.get("date") or entry.get("event_date") or "").strip()
        status = str(entry.get("status") or "unknown").strip().casefold()
        if is_nonfactual_editorial_timeline_marker(event, event_date, status):
            # A pure segment label (for example, "0-5s: curiosity hook") is an
            # editorial instruction, not a factual claim requiring publisher evidence.
            # Labels containing any factual wording still pass through source binding.
            continue
        source_ids = entry.get("source_ids", [])
        if isinstance(source_ids, str):
            source_ids = [source_ids]
        if not isinstance(source_ids, list):
            source_ids = []

        # Undated unknown placeholders are not factual timeline claims.
        if not event and not event_date and status == "unknown":
            continue
        if not event:
            raise PipelineError(
                "Story quality gate blocked: a dated timeline item has no event description."
            )

        event_plan = {"topic": event, "title": event, "description": event}
        matching = []
        for source in verified_sources:
            event_score = source_relevance_score(event_plan, source)
            if event_score < 0.25:
                continue
            if not source_supports_story(plan, source):
                continue
            matching.append((event_score, source))

        if not matching:
            raise PipelineError(
                "Story quality gate blocked: timeline event '" + event[:100] +
                "' cannot be linked to any verified direct publisher article with matching evidence."
            )

        matching.sort(key=lambda pair: pair[0], reverse=True)
        bound_sources = [item for _, item in matching[:2]]
        if event_date:
            validate_timeline_date_against_sources(event_date, bound_sources, event)
        bound_ids = [str(item.get("source_id") or "").strip() for item in bound_sources]
        if not all(bound_ids):
            raise PipelineError(
                "Story quality gate blocked: a timeline event matched an article without a stable source ID."
            )

        # Replace discovery-only or stale source IDs with the verified publisher IDs.
        entry["source_ids"] = bound_ids
        evidence.append({
            "event": event,
            "date": event_date,
            "verified_source_ids": bound_ids,
            "verified_publisher_families": sorted({
                publisher_family_domain(item.get("publisher_domain") or urlparse(item.get("url", "")).netloc)
                for item in bound_sources
            }),
        })

    plan["timeline"] = timeline
    plan["timeline_evidence"] = evidence
    return evidence




def bing_news_item_record(item, label="Bing News story search"):
    """Convert Bing RSS into a discovery record, never final evidence by itself."""
    # Bing's RSS format can namespace News:Source, so find it by local XML name.
    source_node = next(
        (
            child for child in list(item)
            if str(child.tag).split("}")[-1].split(":")[-1].casefold() == "source"
        ),
        None,
    )
    publisher_name = (source_node.text or "").strip() if source_node is not None else ""
    publisher_home = ""
    if source_node is not None:
        publisher_home = next(
            (str(value).strip() for key, value in source_node.attrib.items()
             if str(key).split("}")[-1].casefold() == "url" and str(value).strip()),
            "",
        )
    raw_title = (item.findtext("title") or "").strip()
    if publisher_name and raw_title.casefold().endswith((" - " + publisher_name).casefold()):
        raw_title = raw_title[:-(len(publisher_name) + 3)].strip()
    url = (item.findtext("link") or "").strip()
    publisher_domain = _normalized_publisher_domain(publisher_home)
    if not publisher_domain:
        link_host = _normalized_publisher_domain(url)
        if link_host and not _is_news_aggregator_host(link_host):
            publisher_domain = link_host
    return {
        "title": raw_title[:220],
        "summary": "",
        "url": url,
        "date": (item.findtext("pubDate") or "")[:90],
        "source": publisher_name or publisher_domain or label,
        "publisher_name": publisher_name or publisher_domain,
        "publisher_home": publisher_home,
        "publisher_domain": publisher_domain,
        "source_feed": label,
        "link_type": "discovery_lead",
    }


class SearchResultAnchorParser(HTMLParser):
    """Extract title links from DuckDuckGo's lightweight HTML result page."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.results = []
        self._active = False
        self._depth = 0
        self._href = ""
        self._text = []

    def handle_starttag(self, tag, attrs):
        values = {str(key).casefold(): value for key, value in attrs}
        if tag == "a" and not self._active:
            classes = set(str(values.get("class") or "").casefold().split())
            test_id = str(values.get("data-testid") or "").casefold()
            if "result__a" in classes or test_id == "result-title-a":
                self._active = True
                self._depth = 1
                self._href = str(values.get("href") or "")
                self._text = []
        elif self._active:
            self._depth += 1

    def handle_endtag(self, tag):
        if not self._active:
            return
        self._depth -= 1
        if self._depth <= 0:
            title = re.sub(r"\s+", " ", " ".join(self._text)).strip()
            if self._href and title:
                self.results.append({"href": self._href, "title": title})
            self._active = False
            self._depth = 0
            self._href = ""
            self._text = []

    def handle_data(self, data):
        if self._active:
            self._text.append(data)


def duckduckgo_search_records(page_text, label="DuckDuckGo web search"):
    """Turn search-result anchors into discovery links, never trusted article evidence."""
    parser = SearchResultAnchorParser()
    parser.feed(str(page_text or "")[:2_000_000])
    records = []
    for result in parser.results[:25]:
        href = html_unescape(str(result.get("href") or "")).strip()
        if not href:
            continue
        absolute = urljoin("https://html.duckduckgo.com", href)
        parsed = urlparse(absolute)
        candidate = absolute
        if _is_news_aggregator_host(parsed.hostname or ""):
            query = parse_qs(parsed.query)
            candidate = ""
            for key in ("uddg", "url", "target", "u"):
                values = query.get(key) or []
                for value in values:
                    decoded = unquote(value)
                    if decoded.startswith(("http://", "https://")):
                        candidate = decoded
                        break
                if candidate:
                    break
        candidate = candidate.strip()
        candidate_host = _normalized_publisher_domain(candidate)
        if not candidate or not candidate_host or _is_news_aggregator_host(candidate_host):
            continue
        records.append({
            "title": str(result["title"])[:220],
            "summary": "",
            "url": candidate,
            "date": "",
            "source": candidate_host,
            "publisher_name": candidate_host,
            "publisher_domain": candidate_host,
            "source_feed": label,
            "link_type": "discovery_lead",
        })
    return records

def research_story_sources(plan, existing_items, max_phrases=6):
    """Search GDELT, Google/Bing RSS, and direct-link web results; verify publisher pages."""
    targeted = []
    phrases = story_search_phrases(plan, existing_items)[:max(1, min(6, int(max_phrases)))]
    gdelt_queries = 0
    google_items = 0
    bing_items = 0
    duckduckgo_items = 0

    for phrase in phrases:
        # GDELT is a useful free source but can rate-limit bursts. After the first
        # HTTP 429, skip further calls in this run and continue with other providers.
        if not _gdelt_is_paused_for_run():
            try:
                response = http.get(
                    "https://api.gdeltproject.org/api/v2/doc/doc",
                    params={
                        "query": phrase,
                        "mode": "ArtList",
                        "format": "json",
                        "maxrecords": "40",
                        "sort": "HybridRel",
                        "timespan": "90d",
                    },
                    timeout=15,
                )
                gdelt_queries += 1
                if response.status_code == 429:
                    _pause_gdelt_for_run()
                    log("GDELT returned HTTP 429; pausing it for the entire batch and continuing with other providers.")
                else:
                    response.raise_for_status()
                    for article in response.json().get("articles", []):
                        if not article.get("title") or not article.get("url"):
                            continue
                        article_url = str(article["url"])
                        domain = str(article.get("domain") or urlparse(article_url).netloc).lower().removeprefix("www.")
                        targeted.append({
                            "title": str(article.get("title", ""))[:220],
                            "summary": "",
                            "url": article_url,
                            "date": "",
                            "discovered_at": str(article.get("seendate", "")),
                            "source": domain,
                            "publisher_name": domain,
                            "publisher_domain": domain,
                            "source_feed": "GDELT story search",
                            "link_type": "discovery_lead",
                        })
            except Exception as exc:
                if getattr(getattr(exc, "response", None), "status_code", None) == 429:
                    _pause_gdelt_for_run()
                    log("GDELT returned HTTP 429; pausing it for the entire batch and continuing with other providers.")
                else:
                    log("Targeted GDELT search unavailable for " + phrase[:60] + ": " + str(exc)[:130])

        # Google News RSS is a discovery source. Use natural unquoted queries so
        # minor wording differences do not suppress otherwise relevant articles.
        for region in ("GB", "US", "IN"):
            try:
                request = requests.Request(
                    "GET",
                    "https://news.google.com/rss/search",
                    params={
                        "q": phrase,
                        "hl": "en",
                        "gl": region,
                        "ceid": region + ":en",
                    },
                ).prepare()
                response = http.get(request.url, timeout=10)
                response.raise_for_status()
                root = ET.fromstring(response.content)
                for item in root.findall(".//item")[:10]:
                    if item.findtext("title") and item.findtext("link"):
                        record = google_news_item_record(item, region, "Story verification")
                        record["source_feed"] = "Google News targeted story search"
                        targeted.append(record)
                        google_items += 1
            except Exception as exc:
                log(region + " targeted Google News unavailable: " + str(exc)[:120])

        # Bing News is a second RSS discovery route; publisher metadata is parsed
        # separately so a Bing redirect can never become the final publisher.
        try:
            request = requests.Request(
                "GET",
                "https://www.bing.com/news/search",
                params={"q": phrase, "format": "rss", "setmkt": "en-US"},
            ).prepare()
            response = http.get(request.url, timeout=10)
            response.raise_for_status()
            root = ET.fromstring(response.content)
            for item in root.findall(".//item")[:12]:
                if item.findtext("title") and item.findtext("link"):
                    targeted.append(bing_news_item_record(item))
                    bing_items += 1
        except Exception as exc:
            log("Bing News RSS unavailable for " + phrase[:60] + ": " + str(exc)[:120])

        # DuckDuckGo's lightweight HTML results expose outbound publisher URLs
        # directly. These remain discovery leads until the final page is fetched.
        try:
            request = requests.Request(
                "GET",
                "https://html.duckduckgo.com/html/",
                params={"q": phrase},
            ).prepare()
            response = http.get(
                request.url,
                headers={"User-Agent": "Mozilla/5.0 (compatible; ViolinPrinceAutopilot/0.2)"},
                timeout=10,
            )
            response.raise_for_status()
            records = duckduckgo_search_records(response.text)
            targeted.extend(records[:18])
            duckduckgo_items += len(records[:18])
        except Exception as exc:
            log("DuckDuckGo HTML search unavailable for " + phrase[:60] + ": " + str(exc)[:120])

    unique = {}
    for item in targeted:
        key = source_key(item.get("url")) or str(item.get("url") or "")
        if key:
            unique.setdefault(key, item)

    # Rank by overlap with this selected story before making network requests.
    # This avoids spending many timeouts on unrelated search-result pages.
    ranked = sorted(
        unique.values(),
        key=lambda item: source_relevance_score(plan, item),
        reverse=True,
    )
    targeted = enrich_source_evidence(ranked[:180])

    combined = []
    seen = set()
    for item in list(targeted) + list(existing_items):
        key = source_key(item.get("url")) or str(item.get("url") or "")
        if key and key not in seen:
            seen.add(key)
            combined.append(item)
    WORK.mkdir(exist_ok=True)
    (WORK / "story_research.json").write_text(
        json.dumps(combined, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    direct_count = sum(1 for item in combined if is_direct_publisher_article(item))
    log(
        f"Story search summary: {len(phrases)} queries, {gdelt_queries} GDELT attempts"
        f"{' (rate-limited)' if _gdelt_is_paused_for_run() else ''}, {google_items} Google News leads, "
        f"{bing_items} Bing News leads, {duckduckgo_items} DuckDuckGo links; "
        f"{direct_count} direct publisher pages from {len(combined)} records."
    )
    return combined



def source_content_similarity(left, right):
    """Detect syndicated copies even when publishers add boilerplate or trim the article."""
    left_words = re.findall(r"[a-z0-9]{3,}", str(left.get("evidence_text", "")).casefold())
    right_words = re.findall(r"[a-z0-9]{3,}", str(right.get("evidence_text", "")).casefold())
    if min(len(left_words), len(right_words)) < 30:
        return 0.0

    left_tokens = source_tokens(left.get("evidence_text", ""))
    right_tokens = source_tokens(right.get("evidence_text", ""))
    if min(len(left_tokens), len(right_tokens)) < 30:
        return 0.0

    shared_tokens = len(left_tokens.intersection(right_tokens))
    token_union = len(left_tokens.union(right_tokens))
    token_jaccard = shared_tokens / token_union if token_union else 0.0
    token_containment = shared_tokens / min(len(left_tokens), len(right_tokens))

    def word_shingles(words, width=5):
        return {
            tuple(words[index:index + width])
            for index in range(max(0, len(words) - width + 1))
        }

    left_shingles = word_shingles(left_words)
    right_shingles = word_shingles(right_words)
    shared_shingles = len(left_shingles.intersection(right_shingles))
    shingle_containment = (
        shared_shingles / min(len(left_shingles), len(right_shingles))
        if left_shingles and right_shingles else 0.0
    )

    # High containment is strong evidence of the same article body, even if
    # one publisher adds a credit notice or truncates the final paragraphs.
    return max(
        token_jaccard,
        token_containment if token_containment >= 0.82 else 0.0,
        shingle_containment if shingle_containment >= 0.72 else 0.0,
    )


_STORY_GROUP_GENERIC_TERMS = {
    "ai", "about", "announced", "announces", "announcement", "animation",
    "animated", "artist", "artists", "artificial", "breaking", "cinema",
    "cinematic", "computer", "computers", "culture", "digital", "discovery",
    "entertainment", "feature", "features", "film", "films", "future", "global",
    "industry", "intelligence", "latest", "machine", "machines", "media",
    "movie", "movies", "music", "musical", "new", "news", "original",
    "performance", "performances", "release", "released", "report", "reports",
    "research", "researcher", "researchers", "roundup", "score", "scores",
    "science", "scientific", "show", "shows", "song", "songs", "soundtrack",
    "study", "technology", "theater", "theaters", "theatre", "theatres",
    "today", "trend", "trends", "tv", "television", "update", "updates",
    "weekly", "violin", "world",
}


def _story_group_tokens(value):
    return {
        token for token in source_tokens(value)
        if token not in _STORY_GROUP_GENERIC_TERMS
    }


def _story_article_anchors(item):
    """Extract distinctive named subjects that are actually present in the article body."""
    title = str(item.get("title") or "")
    body = str(item.get("evidence_text") or "")
    anchors = story_entity_anchor_groups({
        "topic": title,
        "title": title,
        "description": body,
    })
    body_tokens = source_tokens(body)
    result = set()
    for anchor in anchors:
        distinctive = frozenset(
            token for token in anchor
            if token not in _STORY_GROUP_GENERIC_TERMS
            and token not in _GENERIC_ENTITY_WORDS
        )
        if distinctive and distinctive.issubset(body_tokens):
            result.add(distinctive)
    return result


def story_articles_cover_same_subject(left, right):
    """Strictly pair readable articles about the same subject, not merely the same genre."""
    left_family = publisher_family_domain(
        left.get("publisher_domain") or urlparse(left.get("url", "")).netloc
    )
    right_family = publisher_family_domain(
        right.get("publisher_domain") or urlparse(right.get("url", "")).netloc
    )
    if not left_family or not right_family or left_family == right_family:
        return False
    if source_content_similarity(left, right) >= 0.82:
        return False

    left_title = _story_group_tokens(left.get("title", ""))
    right_title = _story_group_tokens(right.get("title", ""))
    shared_title = left_title.intersection(right_title)
    title_overlap = len(shared_title) / max(1, min(len(left_title), len(right_title)))

    left_body = _story_group_tokens(left.get("evidence_text", ""))
    right_body = _story_group_tokens(right.get("evidence_text", ""))
    shared_body = left_body.intersection(right_body)
    body_overlap = len(shared_body) / max(1, min(len(left_body), len(right_body)))

    shared_anchors = _story_article_anchors(left).intersection(_story_article_anchors(right))
    if not shared_anchors:
        return False
    # A person or artist can be mentioned across unrelated stories. Require
    # headline-level context in addition to an entity appearing in both bodies.
    # If the headlines share only the named subject, they must otherwise be
    # unusually close; otherwise at least one non-entity headline term must match.
    shared_anchor_tokens = set().union(*(set(anchor) for anchor in shared_anchors))
    shared_title_context = shared_title - shared_anchor_tokens
    if len(shared_title_context) < 2 and title_overlap < 0.55:
        return False
    # A genre/category overlap is not corroboration. At least one distinctive
    # named subject must occur in both article bodies, along with some shared
    # contextual evidence. Generic words such as "film", "music" and "weekly"
    # can never satisfy the subject-anchor requirement.
    shared_body = _story_group_tokens(left.get("evidence_text", "")).intersection(
        _story_group_tokens(right.get("evidence_text", ""))
    )
    return len(shared_body) >= 3 and body_overlap >= 0.03


def build_verified_story_groups(research_items, minimum_publishers=2, maximum_groups=8, as_of=None):
    """Group specific, readable publisher articles with independent reporting and dated evidence."""
    minimum_publishers = max(2, int(minimum_publishers))
    compact = planner_research_items(research_items)
    candidates = []
    for item in compact:
        eligible, _reason, freshness = _story_article_eligibility(item, as_of=as_of)
        if not eligible:
            continue
        domain = _normalized_publisher_domain(
            item.get("publisher_domain") or urlparse(item.get("url", "")).netloc
        )
        family = publisher_family_domain(domain)
        key = source_key(item.get("url"))
        source_id = str(item.get("source_id") or "").strip()
        if not domain or not family or not key or not source_id:
            continue
        candidate = dict(item)
        candidate.update(freshness)
        candidate["publisher_domain"] = domain
        candidate["publisher_family"] = family
        candidates.append(candidate)

    candidates.sort(
        key=lambda item: (
            len(str(item.get("evidence_text") or "")),
            len(str(item.get("title") or "")),
        ),
        reverse=True,
    )

    groups = []
    for seed in candidates:
        related = [seed]
        related.extend(
            item for item in candidates
            if item is not seed and story_articles_cover_same_subject(seed, item)
        )
        selected = []
        families = set()
        for item in related:
            family = str(item.get("publisher_family") or "")
            if not family or family in families:
                continue
            if any(source_content_similarity(item, chosen) >= 0.82 for chosen in selected):
                continue
            selected.append(item)
            families.add(family)
            if len(selected) >= 4:
                break

        if len(families) < minimum_publishers:
            continue

        source_ids = [str(item["source_id"]) for item in selected]
        group_identity = "|".join(sorted(source_key(item.get("url")) for item in selected))
        group_id = "STORY_" + hashlib.sha256(group_identity.encode("utf-8")).hexdigest()[:12].upper()
        groups.append({
            "group_id": group_id,
            "topic_hint": str(seed.get("title") or "")[:220],
            "source_ids": source_ids,
            "publisher_families": sorted(families),
            "independent_publisher_count": len(families),
            "sources": selected,
            "evidence_characters": sum(len(str(item.get("evidence_text") or "")) for item in selected),
            "preferred_source_count": sum(1 for item in selected if item.get("freshness_status") == "preferred"),
            "oldest_source_age_hours": max(float(item.get("age_hours") or 0) for item in selected),
            "freshness_policy": {"preferred_hours": FRESHNESS_PREFERRED_HOURS, "maximum_age_hours": FRESHNESS_MAX_AGE_HOURS},
        })

    return _deduplicate_story_groups(groups, maximum_groups=maximum_groups)


def _deduplicate_story_groups(groups, maximum_groups=8):
    """Keep the strongest independent story clusters without repeating one event."""
    deduplicated = []
    for group in sorted(
        groups,
        key=lambda value: (
            value.get("preferred_source_count", 0),
            -value.get("oldest_source_age_hours", FRESHNESS_MAX_AGE_HOURS),
            value["independent_publisher_count"],
            len(value["source_ids"]),
            value["evidence_characters"],
        ),
        reverse=True,
    ):
        ids = set(group["source_ids"])
        if any(
            (
                len(ids.intersection(set(existing["source_ids"])))
                / max(1, len(ids.union(set(existing["source_ids"])))) >= 0.55
            )
            or _story_groups_describe_same_event(group, existing)
            for existing in deduplicated
        ):
            continue
        deduplicated.append(group)
        if len(deduplicated) >= max(1, int(maximum_groups)):
            break
    return deduplicated


def _music_relevance_tokens(value):
    """Tokenize category wording without the general story-match stopword filter."""
    return set(re.findall(r"[a-z0-9]{3,}", str(value or "").casefold()))


# Keep headline matches specific. Words such as "track", "record", "studio",
# "producer", "bass" and "instrument" are ambiguous without music context.
MUSIC_STORY_TITLE_TERMS = frozenset({
    "violin", "viola", "cello", "fiddle", "orchestra", "music", "musical",
    "classical", "composer", "song", "soundtrack", "piano", "opera",
    "symphony", "musician", "guitar", "melody", "harmony", "chord", "rhythm",
    "tempo", "album", "recording", "mixing", "mastering", "singer", "vocal",
    "choir", "arrangement", "composition", "synthesizer", "dj", "djay",
})
MUSIC_STORY_BODY_TERMS = MUSIC_STORY_TITLE_TERMS | frozenset({
    "acoustic", "acoustics", "bow", "string", "strings", "soundscape",
    "rehearsal", "tuning", "timbre", "frequency", "resonance", "waveform",
    "plugin", "plugins", "daw", "equalizer", "synth", "synthesis", "vibrato",
    "pitch", "melodic", "harmonic", "amplifier", "amplification",
})

# A musician's occupation or identity is not, by itself, a music subject.
# Exclude profile/health/celebrity headlines unless the headline is actually
# about a musical object, work, technique, sound, instrument or production fact.
DIRECT_MUSIC_SUBJECT_TITLE_TERMS = MUSIC_STORY_TITLE_TERMS - frozenset({
    "musician", "composer", "singer", "dj", "djay", "classical",
})
NON_MUSIC_PERSONAL_HEADLINE_TERMS = frozenset({
    "health", "medical", "hospital", "hospitalized", "illness", "diagnosis",
    "condition", "fatal", "death", "abuse", "addiction", "alcohol", "rehab",
    "recovery", "struggle", "struggles", "divorce", "marriage", "relationship",
    "separation", "breakup", "arrest", "lawsuit", "trial", "court", "charges",
    "crime", "biography", "biographical", "profile", "personal", "award",
    "awards", "winner", "winning", "finalist", "competition", "prize",
    "prodigy", "networth", "childhood", "career",
})
STORY_EVENT_CONTEXT_GROUPS = {
    "health_crisis": frozenset({
        "health", "medical", "hospital", "hospitalized", "illness", "diagnosis",
        "condition", "fatal", "death", "abuse", "addiction", "alcohol", "rehab",
        "recovery", "struggle", "struggles",
    }),
    "legal_case": frozenset({
        "arrest", "lawsuit", "trial", "court", "charges", "crime",
    }),
    "relationship": frozenset({
        "divorce", "marriage", "relationship", "separation", "breakup",
    }),
    "award_competition": frozenset({
        "award", "awards", "winner", "winning", "finalist", "competition", "prize",
    }),
    "career_profile": frozenset({
        "biography", "biographical", "profile", "childhood", "career",
    }),
}


def _has_personal_story_headline_without_music_subject(group):
    """Reject person-focused non-music stories even when article bodies mention music."""
    topic_hint = str(group.get("topic_hint") or "").strip()
    source_titles = [
        str(source.get("title") or "").strip()
        for source in group.get("sources", [])
        if isinstance(source, dict) and str(source.get("title") or "").strip()
    ]

    def is_personal_headline(title):
        tokens = _music_relevance_tokens(title)
        return bool(
            tokens.intersection(NON_MUSIC_PERSONAL_HEADLINE_TERMS)
            and not tokens.intersection(DIRECT_MUSIC_SUBJECT_TITLE_TERMS)
        )

    if topic_hint and is_personal_headline(topic_hint):
        return True
    if not source_titles:
        return False
    personal_count = sum(1 for title in source_titles if is_personal_headline(title))
    # Require at least two publisher headlines so one stray headline cannot
    # suppress an otherwise coherent musical subject.
    return personal_count >= max(2, (len(source_titles) + 1) // 2)


def _story_group_named_subject_anchors(group):
    """Return named subjects grounded in the grouped article bodies."""
    title = str(group.get("topic_hint") or "")
    sources = [source for source in group.get("sources", []) if isinstance(source, dict)]
    body = " ".join(str(source.get("evidence_text") or "") for source in sources)
    anchors = story_entity_anchor_groups({
        "topic": title,
        "title": title,
        "description": body,
    })
    body_tokens = source_tokens(body)
    result = set()
    for anchor in anchors:
        distinctive = frozenset(
            token for token in anchor
            if token not in _STORY_GROUP_GENERIC_TERMS
            and token not in _GENERIC_ENTITY_WORDS
        )
        if distinctive and distinctive.issubset(body_tokens):
            result.add(distinctive)
    return result


def _story_group_event_contexts(group):
    """Classify explicit headline event context without inferring it from a person alone."""
    titles = [str(group.get("topic_hint") or "")]
    titles.extend(
        str(source.get("title") or "")
        for source in group.get("sources", [])
        if isinstance(source, dict)
    )
    tokens = set().union(*(_music_relevance_tokens(title) for title in titles if title))
    return {
        label for label, terms in STORY_EVENT_CONTEXT_GROUPS.items()
        if tokens.intersection(terms)
    }


def _story_groups_describe_same_event(left, right):
    """Collapse overlapping publisher clusters only when person and event context agree."""
    left_ids = {str(value) for value in left.get("source_ids", []) if str(value)}
    right_ids = {str(value) for value in right.get("source_ids", []) if str(value)}
    if not left_ids.intersection(right_ids):
        return False
    if not _story_group_named_subject_anchors(left).intersection(
        _story_group_named_subject_anchors(right)
    ):
        return False
    return bool(
        _story_group_event_contexts(left).intersection(
            _story_group_event_contexts(right)
        )
    )


def is_music_relevant_story_group(group):
    """Require explicit music subject evidence before editorial planning."""
    if not isinstance(group, dict):
        return False
    sources = group.get("sources")
    if not isinstance(sources, list) or len(sources) < 2:
        return False
    if _has_personal_story_headline_without_music_subject(group):
        return False

    subject_titles = [
        str(group.get("topic_hint") or ""),
        *(str(source.get("title") or "") for source in sources if isinstance(source, dict)),
    ]
    if any(
        _music_relevance_tokens(title).intersection(MUSIC_STORY_TITLE_TERMS)
        for title in subject_titles
    ):
        return True

    body_hits = []
    for source in sources:
        if not isinstance(source, dict):
            continue
        terms = _music_relevance_tokens(source.get("evidence_text") or "").intersection(
            MUSIC_STORY_BODY_TERMS
        )
        if terms:
            body_hits.append(terms)
    distinct_terms = set().union(*body_hits) if body_hits else set()
    # A story without musical wording in its headline must show several
    # independent music-context terms across at least two publisher articles.
    return len(body_hits) >= 2 and len(distinct_terms) >= 3


def is_music_relevant_story_item(item):
    """Keep source-expansion seeds focused on music, not merely high-quality articles."""
    if not isinstance(item, dict):
        return False
    if _music_relevance_tokens(item.get("title") or "").intersection(
        MUSIC_STORY_TITLE_TERMS
    ):
        return True
    body_terms = _music_relevance_tokens(item.get("evidence_text") or "").intersection(
        MUSIC_STORY_BODY_TERMS
    )
    return len(body_terms) >= 3


def discover_source_first_story_groups(research_items, max_seed_queries=2, max_phrases=3, as_of=None):
    """Find fresh corroborated story groups before asking the editorial planner to choose a topic."""
    pooled = [dict(item) for item in research_items if isinstance(item, dict)]
    groups = [
        group for group in build_verified_story_groups(pooled, as_of=as_of)
        if is_music_relevant_story_group(group)
    ]
    represented_urls = {
        source_key(source.get("url"))
        for group in groups for source in group.get("sources", [])
    }

    music_terms = MUSIC_STORY_TITLE_TERMS
    seed_candidates = []
    seen_titles = set()
    for item in pooled:
        title = re.sub(r"\s+", " ", str(item.get("title") or "")).strip()
        url = str(item.get("url") or "").strip()
        key = source_key(url)
        if not title or not url or not key or title.casefold() in seen_titles:
            continue
        seen_titles.add(title.casefold())
        if not is_music_relevant_story_item(item):
            continue
        topical = len(_music_relevance_tokens(title).intersection(music_terms))
        direct = 1 if is_direct_publisher_article(item) else 0
        # Spend the bounded expansion budget on current reporting first. Older
        # evergreen leads remain a fallback, but must not outrank fresh candidates
        # merely because their headlines contain more music keywords.
        recency = _article_recency_priority(item, as_of=as_of)
        seed_candidates.append((recency, topical * 3 + direct, len(title), item))

    seed_candidates.sort(
        key=lambda entry: (entry[0][0], entry[0][1], entry[1], entry[2]),
        reverse=True,
    )
    queried = 0
    for _recency, _score, _length, seed in seed_candidates:
        seed_url = source_key(seed.get("url"))
        if seed_url in represented_urls:
            continue
        provisional_title = str(seed.get("title") or "").strip()
        provisional_plan = {
            "topic": provisional_title,
            "title": provisional_title,
            "description": provisional_title,
        }
        expanded = research_story_sources(
            provisional_plan,
            pooled,
            max_phrases=max_phrases,
        )
        queried += 1
        seen = {source_key(item.get("url")) for item in pooled}
        pooled.extend(
            item for item in expanded
            if source_key(item.get("url")) and source_key(item.get("url")) not in seen
        )
        groups = [
            group for group in build_verified_story_groups(pooled, as_of=as_of)
            if is_music_relevant_story_group(group)
        ]
        represented_urls = {
            source_key(source.get("url"))
            for group in groups for source in group.get("sources", [])
        }
        log(
            f"Source-first discovery checked article seed {queried}/{max_seed_queries}; "
            f"{len(groups)} corroborated story group(s) currently qualify."
        )
        if queried >= max(0, int(max_seed_queries)) or len(groups) >= 6:
            break

    WORK.mkdir(exist_ok=True)
    diagnostics = {
        "schema_version": 1,
        "research_record_count": len(pooled),
        "google_news_wrappers_seen": sum(1 for item in pooled if _google_news_article_id(item.get("url")) or _google_news_article_id(item.get("source_url_original"))),
        "google_news_resolved_count": sum(1 for item in pooled if item.get("publisher_resolution_status") == "resolved_via_google_news_batchexecute"),
        "google_news_unresolved_count": sum(1 for item in pooled if item.get("publisher_resolution_status") == "unresolved_google_news"),
        "publisher_resolution_failures": sum(1 for item in pooled if item.get("publisher_resolution_status") in ("fetch_failed", "unresolved_google_news")),
        "verified_article_count": sum(
            1 for item in planner_research_items(pooled)
            if _story_article_eligibility(item, as_of=as_of)[0]
        ),
        "as_of_utc": (
            parse_publication_timestamp(as_of)[0].isoformat().replace("+00:00", "Z")
            if parse_publication_timestamp(as_of)[0] else datetime.now(timezone.utc).isoformat()
        ),
        "freshness_policy": {
            "preferred_hours": FRESHNESS_PREFERRED_HOURS,
            "maximum_age_hours": FRESHNESS_MAX_AGE_HOURS,
            "rule": "Prefer publication within 50 hours; accept verified publisher articles up to 168 hours old.",
        },
        "article_audit": [
            {
                "source_id": item.get("source_id"),
                "title": item.get("title"),
                "publisher_domain": item.get("publisher_domain"),
                "url": item.get("url"),
                "source_url_original": item.get("source_url_original"),
                "publisher_resolution_status": item.get("publisher_resolution_status"),
                "publisher_resolution_error": item.get("publisher_resolution_error"),
                "article_page_verified": item.get("article_page_verified") is True,
                "publication_date": article_freshness(item, as_of=as_of).get("published_at_utc"),
                "age_hours": article_freshness(item, as_of=as_of).get("age_hours"),
                "freshness_status": article_freshness(item, as_of=as_of).get("freshness_status"),
                "eligible": _story_article_eligibility(item, as_of=as_of)[0],
                "exclusion_reason": _story_article_eligibility(item, as_of=as_of)[1],
            }
            for item in planner_research_items(pooled)
        ],
        "grouping_rule": (
            "Specific readable publisher article pages with a known publication date no older than seven days; "
            "prefer <=50 hours; at least two independent publisher families; "
            "syndicated/near-identical bodies and directory pages excluded; "
            "groups without explicit music-subject evidence excluded before planning."
        ),
        "groups": [
            {
                "group_id": group["group_id"],
                "topic_hint": group["topic_hint"],
                "source_ids": group["source_ids"],
                "publisher_families": group["publisher_families"],
                "independent_publisher_count": group["independent_publisher_count"],
                "sources": [
                    {
                        "source_id": source.get("source_id"),
                        "title": source.get("title"),
                        "publisher_name": source.get("publisher_name"),
                        "publisher_domain": source.get("publisher_domain"),
                        "url": source.get("url"),
                        "source_url_original": source.get("source_url_original"),
                        "publisher_resolution_status": source.get("publisher_resolution_status"),
                        "published_at_utc": source.get("published_at_utc"),
                        "age_hours": source.get("age_hours"),
                        "freshness_status": source.get("freshness_status"),
                        "article_page_verified": source.get("article_page_verified") is True,
                        "evidence_excerpt": str(source.get("evidence_text") or "")[:1200],
                    }
                    for source in group["sources"]
                ],
            }
            for group in groups
        ],
    }
    (WORK / "story_candidates.json").write_text(
        json.dumps(diagnostics, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    log(
        f"Evidence-first selection produced {len(groups)} eligible story group(s) "
        f"from {diagnostics['verified_article_count']} readable direct publisher article(s)."
    )
    return groups


_NARRATION_EVIDENCE_FILLER = {
    "highly", "now", "currently", "today", "really", "very",
}
_NARRATION_ASSERTION_MODIFIERS = {
    "breakthrough", "exceptionally", "entire", "fundamentally",
    "gamechanging", "groundbreaking", "incredibly", "revolutionary",
    "sophisticated", "transformative", "transforming", "unprecedented",
    "vastly", "worldchanging", "soul", "feel", "feels", "feeling", "understand", "understands", "understanding", "conscious", "consciousness",
}


def _normalized_narration_claim_tokens(value):
    """Keep distinctive claim words while normalizing simple plurals."""
    tokens = source_tokens(value) - _GENERIC_ENTITY_WORDS - _NARRATION_EVIDENCE_FILLER
    normalized = set()
    for token in tokens:
        if len(token) > 4 and token.endswith("s") and not token.endswith("ss"):
            token = token[:-1]
        normalized.add(token)
    return normalized


def _exact_publisher_quote_for_claim(sentence, source):
    """Find one verbatim publisher sentence/paragraph containing the narration claim."""
    body = str(source.get("evidence_text") or "")
    claim_terms = _normalized_narration_claim_tokens(sentence)
    if not body or not claim_terms:
        return ""
    candidates = []
    for paragraph in re.split(r"\n{2,}|(?<=[.!?])\s+(?=[A-Z0-9])", body):
        quote = re.sub(r"\s+", " ", paragraph).strip()
        if len(quote) < 28:
            continue
        matched = claim_terms.intersection(source_tokens(quote))
        coverage = len(matched) / len(claim_terms)
        if len(matched) >= min(2, len(claim_terms)) and coverage >= 0.30:
            candidates.append((coverage, len(matched), -abs(len(quote) - 260), quote))
    if not candidates:
        return ""
    candidates.sort(reverse=True)
    return candidates[0][3][:700]

def validate_narration_against_sources(plan, verified_sources, *, allow_single_source=False):
    """Match every factual narration sentence to a verified article body.

    News keeps two-publisher corroboration. An evergreen lesson may use one
    authoritative direct article when every factual sentence is matched to an
    exact quote from that page.
    """
    sentences = narration_sentences(plan.get("narration_script", ""))
    if len(sentences) != 4:
        raise PipelineError(
            "Story quality gate blocked: narration evidence check requires exactly four sentences."
        )

    evidence_records = []
    issues = []
    used_publisher_families = set()
    for sentence_number, sentence in enumerate(sentences, start=1):
        # The opening is a curiosity hook, not a factual assertion.
        if sentence_number == 1:
            continue

        claim_tokens = _normalized_narration_claim_tokens(sentence)
        if not claim_tokens:
            issues.append(
                f"narration sentence {sentence_number} contains no verifiable factual detail"
            )
            continue

        sentence_tokens = source_tokens(sentence)
        modifiers = sentence_tokens.intersection(_NARRATION_ASSERTION_MODIFIERS)
        candidates = []
        for source in verified_sources:
            source_text = " ".join(
                str(source.get(key, ""))
                for key in ("title", "evidence_text")
            )
            source_terms = _normalized_narration_claim_tokens(source_text)
            source_words = source_tokens(source_text)
            matched = claim_tokens.intersection(source_terms)
            unsupported_modifiers = sorted(
                modifier for modifier in modifiers if modifier not in source_words
            )
            coverage = len(matched) / len(claim_tokens)
            candidates.append((
                not unsupported_modifiers,
                len(matched),
                coverage,
                source,
                matched,
                unsupported_modifiers,
            ))

        if not candidates:
            issues.append(
                f"narration sentence {sentence_number} has no verified publisher article to support it"
            )
            continue

        required_matches = min(2, len(claim_tokens))
        eligible_candidates = []
        for candidate in candidates:
            (
                _candidate_modifiers_supported,
                candidate_matches,
                candidate_coverage,
                candidate_source,
                candidate_terms,
                candidate_unsupported_modifiers,
            ) = candidate
            if (
                candidate_matches < required_matches
                or candidate_coverage < 0.30
                or candidate_unsupported_modifiers
            ):
                continue
            candidate_quote = _exact_publisher_quote_for_claim(sentence, candidate_source)
            if not candidate_quote:
                continue
            candidate_family = publisher_family_domain(
                candidate_source.get("publisher_domain")
                or candidate_source.get("url", "")
            )
            if not candidate_family:
                continue
            eligible_candidates.append((candidate, candidate_family, candidate_quote))

        if eligible_candidates:
            # Prefer a separately verified publisher family when it can support
            # the sentence just as rigorously. This avoids citing one article for
            # every sentence while leaving corroborating pages unused.
            diverse_candidates = [
                item for item in eligible_candidates
                if item[1] not in used_publisher_families
            ]
            candidate_pool = diverse_candidates or eligible_candidates
            candidate_pool.sort(
                key=lambda item: (item[0][0], item[0][1], item[0][2]),
                reverse=True,
            )
            chosen, chosen_family, exact_quote = candidate_pool[0]
            (
                _modifiers_supported,
                matched_count,
                coverage,
                source,
                matched_terms,
                unsupported_modifiers,
            ) = chosen
        else:
            candidates.sort(key=lambda value: (value[0], value[1], value[2]), reverse=True)
            (
                _modifiers_supported,
                matched_count,
                coverage,
                source,
                matched_terms,
                unsupported_modifiers,
            ) = candidates[0]
            if (
                matched_count < required_matches
                or coverage < 0.30
                or unsupported_modifiers
            ):
                detail = f"{matched_count}/{len(claim_tokens)} distinctive terms matched"
                if matched_terms:
                    detail += "; matched: " + ", ".join(sorted(matched_terms))
                if unsupported_modifiers:
                    detail += "; unsupported emphasis: " + ", ".join(unsupported_modifiers)
                issues.append(
                    f"narration sentence {sentence_number} is not sufficiently supported "
                    f"by any verified publisher article ({detail})"
                )
                continue

            exact_quote = _exact_publisher_quote_for_claim(sentence, source)
            if not exact_quote:
                issues.append(
                    f"narration sentence {sentence_number} has no exact publisher quote suitable for production evidence"
                )
                continue
            chosen_family = publisher_family_domain(
                source.get("publisher_domain") or source.get("url", "")
            )
            if not chosen_family:
                issues.append(
                    f"narration sentence {sentence_number} has no verifiable publisher family."
                )
                continue

        used_publisher_families.add(chosen_family)
        evidence_records.append({
            "sentence_number": sentence_number,
            "sentence": sentence,
            "source_id": str(source.get("source_id") or ""),
            "publisher_name": str(source.get("publisher_name") or source.get("publisher_domain") or ""),
            "publisher_domain": str(source.get("publisher_domain") or ""),
            "quote": exact_quote,
            "matched_terms": sorted(matched_terms),
            "claim_terms": sorted(claim_tokens),
            "coverage": round(coverage, 3),
        })

    if issues:
        raise PipelineError("Story quality gate blocked: " + "; ".join(issues))

    cited_source_ids = {
        str(item.get("source_id") or "").strip()
        for item in evidence_records
        if str(item.get("source_id") or "").strip()
    }
    cited_families = {
        publisher_family_domain(item.get("publisher_domain") or "")
        for item in evidence_records
    }
    cited_families.discard("")
    minimum_citations = 1 if allow_single_source else 2
    if len(cited_source_ids) < minimum_citations or len(cited_families) < minimum_citations:
        requirement = (
            "at least one verified direct publisher source"
            if allow_single_source else
            "at least two distinct verified sources from independent publisher families"
        )
        raise PipelineError("Story quality gate blocked: factual narration must cite " + requirement + ".")

    plan["narration_evidence"] = evidence_records
    return evidence_records


def build_evergreen_reference_story_group(topic, research_items, *, as_of=None):
    """Build one original-explainer evidence group from older or current reference articles."""
    search_topic = re.sub(r"\s+", " ", str(topic or "")).strip()
    if len(search_topic) < 12:
        raise PipelineError("AI-generated evergreen topic is too short to research safely.")

    topic_plan = {
        "topic": search_topic.casefold(),
        "title": search_topic.casefold(),
        "description": search_topic.casefold(),
    }
    candidates = []
    rejected_candidates = []
    for item in planner_research_items(research_items):
        eligible, eligibility_reason, freshness = _evergreen_reference_eligibility(item, as_of=as_of)
        domain = _normalized_publisher_domain(
            item.get("publisher_domain") or urlparse(item.get("url", "")).netloc
        )
        family = publisher_family_domain(domain)
        key = source_key(item.get("url"))
        authoritative = bool(domain and _is_authoritative_evergreen_reference(domain))
        relevance = source_relevance_score(topic_plan, item)
        supported = source_supports_evergreen_reference(topic_plan, item, minimum_score=0.14)
        reasons = []
        if not eligible:
            reasons.append(str(eligibility_reason or "evergreen_source_ineligible"))
        if not domain or not family or not key:
            reasons.append("publisher_domain_or_article_url_missing")
        if domain and not authoritative:
            reasons.append("publisher_not_in_authoritative_reference_allowlist")
        if eligible and authoritative and not supported:
            reasons.append(f"topic_relevance_or_claim_overlap_below_threshold (score={relevance:.3f})")
        if reasons:
            resolution_error = str(item.get("publisher_resolution_error") or "").strip()
            detail = (
                f"{str(item.get('title') or 'untitled')[:70]} [{domain or 'unknown publisher'}]: "
                + ", ".join(reasons)
                + f"; readable_body_chars={len(str(item.get('evidence_text') or ''))}"
            )
            if resolution_error:
                detail += "; page check: " + resolution_error
            rejected_candidates.append(detail[:300])
            continue

        candidate = dict(item)
        candidate["publisher_domain"] = domain
        candidate["publisher_family"] = family
        candidate["evergreen_reference_eligible"] = True
        candidate["evidence_mode"] = "evergreen_reference"
        candidate["reference_age_hours"] = freshness.get("age_hours")
        candidate["reference_publication_date"] = freshness.get("published_at_utc") or ""
        candidates.append(candidate)

    candidates.sort(
        key=lambda item: (
            source_relevance_score(topic_plan, item),
            len(str(item.get("evidence_text") or "")),
        ),
        reverse=True,
    )
    selected = []
    families = set()
    for item in candidates:
        family = item["publisher_family"]
        if family in families:
            continue
        if any(source_content_similarity(item, chosen) >= 0.82 for chosen in selected):
            continue
        selected.append(item)
        families.add(family)
        if len(selected) >= 4:
            break

    if not selected:
        diagnostic_summary = " | ".join(rejected_candidates[:6]) or "No reference candidates were supplied."
        raise PipelineError(
            "Evergreen fallback needs at least one direct, readable authoritative reference page "
            "for this topic. No factual story was generated. Source diagnostics: "
            + diagnostic_summary[:1500]
        )

    source_ids = [str(item.get("source_id") or "") for item in selected]
    identity = "|".join(sorted(source_key(item.get("url")) for item in selected))
    group_id = "EVERGREEN_" + hashlib.sha256(
        (search_topic.casefold() + "|" + identity).encode("utf-8")
    ).hexdigest()[:12].upper()
    return {
        "group_id": group_id,
        "topic_hint": search_topic[:220],
        "evidence_mode": "evergreen_reference",
        "source_ids": source_ids,
        "publisher_families": sorted(families),
        "independent_publisher_count": len(families),
        "sources": selected,
        "evidence_characters": sum(len(str(item.get("evidence_text") or "")) for item in selected),
    }


EVERGREEN_REFERENCE_SEED_CATALOG = {
    "music-secrets": [
        {
            "story_type": "violin_physics",
            "topic": "How friction holds the violin soundpost between the plates and allows small adjustments",
            "title": "The Violin's Hidden Soundpost",
            "description": "violin soundpost vibration couples front back plates acoustic physics",
            "reference_urls": [
                {
                    "title": "Violin acoustics: an introduction",
                    "url": "https://www.phys.unsw.edu.au/jw/violintro.html",
                },
                {
                    "title": "7.6 Tonal adjustment in the violin: the soundpost",
                    "url": "https://euphonics.org/7-6-tonal-adjustment-in-the-violin-the-soundpost/",
                },
                {
                    "title": "The mechanics of the soundpost in the violin",
                    "url": "https://www.repository.cam.ac.uk/items/ff459c73-9ddc-4d96-b606-e34fbd43bc86",
                },
            ],
            "deterministic_fallback": {
                "content_origin": "curated_deterministic_evergreen_explainer",
                "allowed_publisher_domains": ["euphonics.org"],
                "reference_attribution": "Euphonics, 7.6 Tonal adjustment in the violin: the soundpost.",
                "core_claim": "The soundpost is a spruce cylinder fitted between the violin's top and back plates; friction holds it in place and allows small adjustments to its position and tightness.",
                "hook": "Why does a violin hide a wooden soundpost?",
                "narration_sentences": [
                    "Why does a violin hide a wooden soundpost?",
                    "A typical soundpost is a cylinder of spruce, carefully fitted between plates.",
                    "Friction keeps the soundpost in place.",
                    "That allows small adjustments to its position and tightness."
                ],
                "narration_evidence": [
                    {"sentence_number": 2, "quote": "A typical soundpost is a cylinder of spruce"},
                    {"sentence_number": 3, "quote": "but held in place by friction"},
                    {"sentence_number": 4, "quote": "This allows for small adjustments in position and tightness"}
                ],
                "scenes": [
                    {
                        "id": "soundpost-hook",
                        "caption": "THE VIOLIN'S HIDDEN SUPPORT",
                        "image_prompt": "Vertical 9:16 premium editorial illustration of a violin body in a precise cutaway view. Highlight the small soundpost between the front and back plates with a restrained copper glow. Show accurate instrument geometry without dimensions, fabricated measurements, labels, text panels or a real product photograph. Warm walnut shadows, copper light and ivory details.",
                        "visual_mode": "macro_illustration",
                        "narration_sentence_indexes": [0, 1]
                    },
                    {
                        "id": "soundpost-coupling",
                        "caption": "FRICTION HOLDS THE POST",
                        "image_prompt": "Vertical 9:16 premium technical editorial illustration showing a spruce soundpost fitted snugly between a violin's top and back plates. Visually communicate friction-held contact and the possibility of small positional adjustments. Keep the violin geometry plausible; no glue, tools, unsupported vibration paths, measurements or labels. Deep walnut, copper light and ivory details.",
                        "visual_mode": "mechanism_illustration",
                        "narration_sentence_indexes": [2]
                    },
                    {
                        "id": "soundpost-payoff",
                        "caption": "HEAR THE BODY RESPOND",
                        "image_prompt": "Vertical 9:16 illustrated Violin Prince cover-performance payoff. Show the approved full-body violinist playing a complete violin and bow, with a subtle warm pulse across the instrument body. This is original illustration, not footage of a recorded creator performance. No text box, lyrics, notation, logo or watermark.",
                        "visual_mode": "cover_performance",
                        "narration_sentence_indexes": [3]
                    }
                ],
                "cover_payoff": "Use an illustrated Violin Prince violin-performance insert with a subtle pulse across the violin body, clearly presented as artwork rather than a claim of an actual recorded take."
            }
        },
        {
            "story_type": "violin_physics",
            "topic": "How the violin bridge transfers string vibration into audible sound",
            "title": "Why Violins Need a Wooden Body",
            "description": "violin bridge transfers string vibration wooden body acoustic sound",
            "reference_urls": [
                {
                    "title": "How does a violin work?",
                    "url": "https://www.phys.unsw.edu.au/jw/violintro.html",
                }
            ],
            "deterministic_fallback": {
                "content_origin": "curated_deterministic_evergreen_explainer",
                "allowed_publisher_domains": ["phys.unsw.edu.au"],
                "reference_attribution": "Joe Wolfe, University of New South Wales, How does a violin work? An introduction to violin acoustics.",
                "core_claim": "The string alone makes little sound; the violin's bridge and body transmit its vibrational energy into the air as sound.",
                "hook": "Why does a violin need its wooden body?",
                "narration_sentences": [
                    "Why does a violin need its wooden body?",
                    "A string on its own makes very little sound.",
                    "The violin's bridge and body transfer its vibration.",
                    "That energy reaches the surrounding air as audible sound waves."
                ],
                "narration_evidence": [
                    {"sentence_number": 2, "quote": "string on its own makes little sound"},
                    {"sentence_number": 3, "quote": "bridge and body of the violin"},
                    {"sentence_number": 4, "quote": "vibrational energy of the string into the air as sound"}
                ],
                "scenes": [
                    {
                        "id": "violin-body-hook",
                        "caption": "WHY THE BODY MATTERS",
                        "image_prompt": "Vertical 9:16 premium editorial macro illustration of a violin with its strings, bridge and wooden body clearly visible. Suggest that the strings alone are quiet while the body is the acoustic radiator. Physically plausible instrument geometry; no labels, measurements, text panels, logos or watermark. Deep walnut shadows, restrained copper light and warm ivory detail.",
                        "visual_mode": "macro_illustration",
                        "narration_sentence_indexes": [0, 1]
                    },
                    {
                        "id": "bridge-vibration-transfer",
                        "caption": "STRING TO BRIDGE TO BODY",
                        "image_prompt": "Vertical 9:16 cinematic technical illustration showing vibration moving from a violin string through the bridge into the wooden body. Keep the bridge-to-body contact physically plausible; use restrained abstract vibration traces without numeric values, fabricated measurements, equations, arrows with labels or software UI. Premium walnut, copper and ivory visual language.",
                        "visual_mode": "mechanism_illustration",
                        "narration_sentence_indexes": [2]
                    },
                    {
                        "id": "violin-body-performance-payoff",
                        "caption": "THE BODY RELEASES THE SOUND",
                        "image_prompt": "Vertical 9:16 illustrated Violin Prince cover-performance payoff. Show the approved full-body violinist playing a complete violin and bow, with a subtle amber resonance accent around the instrument body. This is original illustration, not footage of a recorded creator performance. No text box, lyrics, notation, logo or watermark.",
                        "visual_mode": "cover_performance",
                        "narration_sentence_indexes": [3]
                    }
                ],
                "cover_payoff": "Use an illustrated Violin Prince performance insert with a restrained resonance accent around the violin body, clearly presented as artwork rather than an actual creator recording."
            }
        },
        {
            "story_type": "violin_physics",
            "topic": "Why violin makers fine-tune soundpost contact to alter tone and response",
            "title": "Why Soundpost Contact Affects Violin Tone",
            "description": "violin soundpost fit friction contact tightness position tone playing properties",
            "reference_urls": [
                {
                    "title": "7.6 Tonal adjustment in the violin: the soundpost",
                    "url": "https://euphonics.org/7-6-tonal-adjustment-in-the-violin-the-soundpost/",
                },
                {
                    "title": "How does a violin work?",
                    "url": "https://www.phys.unsw.edu.au/jw/violintro.html",
                },
            ],
            "deterministic_fallback": {
                "content_origin": "curated_deterministic_evergreen_explainer",
                "allowed_publisher_domains": ["euphonics.org"],
                "reference_attribution": "Euphonics, 7.6 Tonal adjustment in the violin: the soundpost.",
                "core_claim": "The spruce soundpost fits between the violin's plates and is held in place by friction; careful adjustments can change sound and playing properties.",
                "hook": "Why do makers adjust the hidden violin soundpost?",
                "narration_sentences": [
                    "Why do makers adjust the hidden violin soundpost?",
                    "A typical soundpost is a cylinder of spruce, fitted snugly between plates.",
                    "Friction keeps the post firmly in place.",
                    "Careful adjustments can change sound and playing properties."
                ],
                "narration_evidence": [
                    {"sentence_number": 2, "quote": "A typical soundpost is a cylinder of spruce"},
                    {"sentence_number": 3, "quote": "but held in place by friction"},
                    {"sentence_number": 4, "quote": "tweaking the sound and playing properties of the instrument"}
                ],
                "scenes": [
                    {
                        "id": "soundpost-fit-hook",
                        "caption": "THE HIDDEN SOUNDPOST",
                        "image_prompt": "Vertical 9:16 premium editorial cutaway illustration of a violin showing the spruce soundpost fitted between its top and back plates. Use warm copper light to distinguish the post from the dark walnut interior. Accurate violin anatomy, no dimensions, labels, text panels, fabricated measurements or watermark.",
                        "visual_mode": "macro_illustration",
                        "narration_sentence_indexes": [0, 1]
                    },
                    {
                        "id": "soundpost-friction",
                        "caption": "FRICTION HOLDS THE POST",
                        "image_prompt": "Vertical 9:16 cinematic technical illustration of the spruce soundpost contacting the violin's top and back plates. Show the snug contact clearly and use restrained visual cues to suggest friction and small positional adjustments. Physically plausible construction; no glue, tools, measurements, arrows with labels or software UI.",
                        "visual_mode": "mechanism_illustration",
                        "narration_sentence_indexes": [2]
                    },
                    {
                        "id": "soundpost-tone-payoff",
                        "caption": "SMALL ADJUSTMENTS, DIFFERENT RESPONSE",
                        "image_prompt": "Vertical 9:16 illustrated Violin Prince cover-performance payoff. Show the approved full-body violinist playing a complete violin and bow, with a subtle warm resonance accent around the instrument body. This is original illustration, not footage of a recorded creator performance. No text box, lyrics, notation, logo or watermark.",
                        "visual_mode": "cover_performance",
                        "narration_sentence_indexes": [3]
                    }
                ],
                "cover_payoff": "Use an illustrated Violin Prince performance insert with a restrained resonance accent around the violin body, clearly presented as artwork rather than actual creator-recorded footage."
            }
        },
        {
            "story_type": "violin_physics",
            "topic": "How bowing supplies continuous energy to violin strings and maintains their high harmonics",
            "title": "Why Bowed Violin Notes Keep Singing",
            "description": "violin bowing continuous energy string upper high harmonics plucked bowed sound",
            "reference_urls": [
                {
                    "title": "Violin acoustics: an introduction",
                    "url": "https://www.phys.unsw.edu.au/jw/violintro.html",
                }
            ],
            "deterministic_fallback": {
                "content_origin": "curated_deterministic_evergreen_explainer",
                "allowed_publisher_domains": ["phys.unsw.edu.au"],
                "reference_attribution": "Joe Wolfe, University of New South Wales, How does a violin work? An introduction to violin acoustics.",
                "core_claim": "Bowing supplies energy continuously to a vibrating string, maintaining power in high harmonics; a plucked string loses its high harmonics quickly.",
                "hook": "Why can a bowed violin note keep sounding?",
                "narration_sentences": [
                    "Why can a bowed violin note keep sounding?",
                    "The bow continuously supplies energy to the vibrating string.",
                    "That energy maintains power in the upper harmonics.",
                    "A plucked string quickly loses its high harmonics over time."
                ],
                "narration_evidence": [
                    {"sentence_number": 2, "quote": "Bowing inputs energy continuously to the string"},
                    {"sentence_number": 3, "quote": "maintains the power in the high harmonics"},
                    {"sentence_number": 4, "quote": "A plucked string very quickly loses its high harmonics"}
                ],
                "scenes": [
                    {
                        "id": "bowing-hook",
                        "caption": "A NOTE THAT KEEPS SINGING",
                        "image_prompt": "Vertical 9:16 premium editorial illustration of a violin bow drawing steadily across a string. Show a continuous restrained energy pulse entering the string, with physically plausible bow-string contact. No labels, notation, measurements, interface or watermark. Deep walnut shadows, copper glow and warm ivory details.",
                        "visual_mode": "macro_illustration",
                        "narration_sentence_indexes": [0, 1]
                    },
                    {
                        "id": "bowing-harmonics",
                        "caption": "ENERGY SUSTAINS THE HARMONICS",
                        "image_prompt": "Vertical 9:16 technical editorial illustration comparing a bowed string with a plucked string. Show layered abstract harmonic traces continuing under bowing and gradually fading after a pluck, without numeric axes or fabricated measurements. Premium 2D linework in copper and ivory against dark walnut.",
                        "visual_mode": "mechanism_illustration",
                        "narration_sentence_indexes": [2]
                    },
                    {
                        "id": "bowing-performance-payoff",
                        "caption": "THE BOW SHAPES THE SOUND",
                        "image_prompt": "Vertical 9:16 illustrated Violin Prince performance payoff. Show the approved full-body violinist using a complete violin and bow, with subtle flowing harmonic ribbons following the instrument. This is explanatory artwork, not footage of an actual recording. No text boxes, lyrics, notation, logo or watermark.",
                        "visual_mode": "cover_performance",
                        "narration_sentence_indexes": [3]
                    }
                ],
                "cover_payoff": "Use an illustrated Violin Prince performance insert with subtle harmonic ribbons, clearly presented as explanatory artwork rather than creator-recorded footage."
            }
        },
        {
            "story_type": "violin_physics",
            "topic": "How violin vibrato changes timbre as well as pitch",
            "title": "Why Violin Vibrato Changes Tone",
            "description": "violin vibrato pitch spectrum timbre frequency response harmonics",
            "reference_urls": [
                {
                    "title": "Articulation and vibrato on the violin",
                    "url": "https://www.phys.unsw.edu.au/jw/violinarticulation.html",
                },
            ],
            "deterministic_fallback": {
                "content_origin": "curated_deterministic_evergreen_explainer",
                "allowed_publisher_domains": ["phys.unsw.edu.au"],
                "reference_attribution": "University of New South Wales Music Acoustics, Articulation and vibrato on the violin.",
                "core_claim": "Vibrato changes string length and pitch while also changing the violin's timbre through frequency-dependent changes in its spectral envelope.",
                "hook": "Can violin vibrato change more than pitch?",
                "narration_sentences": [
                    "Can violin vibrato change more than pitch?",
                    "A left-hand rocking finger changes string length and pitch.",
                    "That same movement also changes amplitude and the sound spectrum.",
                    "So vibrato can shape timbre alongside the note's pitch.",
                ],
                "narration_evidence": [
                    {"sentence_number": 2, "quote": "changes the length of the string"},
                    {"sentence_number": 3, "quote": "It also changes the amplitude and the spectrum"},
                    {"sentence_number": 4, "quote": "changing the timbre of the instrument as well"},
                ],
                "scenes": [
                    {
                        "id": "vibrato-hook",
                        "caption": "VIBRATO CHANGES MORE THAN PITCH",
                        "image_prompt": "Vertical 9:16 premium editorial close-up illustration of a violin fingerboard and stopping finger, with a restrained left-right motion cue suggesting vibrato. Keep the finger, string and fingerboard anatomy clean and plausible; no labels, measurements, interface or text panels. Deep walnut, copper and warm ivory.",
                        "visual_mode": "macro_illustration",
                        "narration_sentence_indexes": [0, 1],
                    },
                    {
                        "id": "vibrato-spectrum",
                        "caption": "PITCH AND SPECTRUM BOTH MOVE",
                        "image_prompt": "Vertical 9:16 technical editorial illustration of a sustained violin note represented by a clean harmonic spectrum whose peaks subtly shift and change strength through a vibrato cycle. No numeric axes, measurements, scientific interface or unsupported waveforms. Premium dark walnut with copper and ivory linework.",
                        "visual_mode": "mechanism_illustration",
                        "narration_sentence_indexes": [2],
                    },
                    {
                        "id": "vibrato-performance-payoff",
                        "caption": "VIBRATO SHAPES THE TONE",
                        "image_prompt": "Vertical 9:16 illustrated Violin Prince performance payoff with a complete violin and bow; use subtle tonal ribbons around the instrument, with the violinist's hands anatomically accurate and unobstructed. This is explanatory artwork, not footage of an actual recording. No text boxes, lyrics, notation, logo or watermark.",
                        "visual_mode": "cover_performance",
                        "narration_sentence_indexes": [3],
                    },
                ],
                "cover_payoff": "Use a clearly illustrated Violin Prince violin-performance insert with subtle tonal ribbons, not a claim that a creator recording is present.",
            },
        },
        {
            "story_type": "violin_physics",
            "topic": "How violin bow strokes change the beginning and ending of a note",
            "title": "What Makes Violin Bow Strokes Sound Different",
            "description": "violin bowing articulation transient onset release envelope",
            "reference_urls": [
                {
                    "title": "Articulation and vibrato on the violin",
                    "url": "https://www.phys.unsw.edu.au/jw/violinarticulation.html",
                },
            ],
            "deterministic_fallback": {
                "content_origin": "curated_deterministic_evergreen_explainer",
                "allowed_publisher_domains": ["phys.unsw.edu.au"],
                "reference_attribution": "University of New South Wales Music Acoustics, Articulation and vibrato on the violin.",
                "core_claim": "Violin articulations differ in the transient sounds at note beginnings and endings, and in the sound envelope that describes how each note changes over time.",
                "hook": "Why do different bow strokes sound distinct?",
                "narration_sentences": [
                    "Why do different bow strokes sound distinct?",
                    "Different bowing gestures create distinct sounds from the violin.",
                    "Short transients appear at the beginning and end of notes.",
                    "The sound envelope also changes as each note develops.",
                ],
                "narration_evidence": [
                    {"sentence_number": 2, "quote": "Different bowing gestures or articulations"},
                    {"sentence_number": 3, "quote": "transient sounds at the beginning and end of the notes"},
                    {"sentence_number": 4, "quote": "the way the sound varies over time"},
                ],
                "scenes": [
                    {
                        "id": "bow-articulation-hook",
                        "caption": "WHY BOW STROKES SOUND DIFFERENT",
                        "image_prompt": "Vertical 9:16 premium editorial illustration of a complete violin and bow in a clear playing position. Show a few distinct abstract onset shapes near the string to suggest different articulations. Keep the instrument and bow anatomically plausible; no text panels, labels, notation, measurements or watermark. Deep walnut, copper and warm ivory.",
                        "visual_mode": "macro_illustration",
                        "narration_sentence_indexes": [0, 1],
                    },
                    {
                        "id": "bow-articulation-transients",
                        "caption": "THE NOTE'S BEGINNING AND END",
                        "image_prompt": "Vertical 9:16 technical editorial illustration of an original abstract sound envelope with a clear beginning, sustained middle and ending. Use a few restrained copper and ivory traces to show how articulation changes the transient shape, without axes, numbers, measurements, UI or fabricated data.",
                        "visual_mode": "mechanism_illustration",
                        "narration_sentence_indexes": [2],
                    },
                    {
                        "id": "bow-articulation-payoff",
                        "caption": "ARTICULATION SHAPES THE TONE",
                        "image_prompt": "Vertical 9:16 illustrated Violin Prince performance payoff with a complete violin and bow. Show a warm, restrained sound envelope flowing from the strings as explanatory artwork, not recorded performance footage. Keep both hands plausible and unobstructed; no text boxes, notation, logos or watermark.",
                        "visual_mode": "cover_performance",
                        "narration_sentence_indexes": [3],
                    },
                ],
                "cover_payoff": "Use an illustrated Violin Prince performance insert with a restrained sound-envelope motif, clearly presented as explanatory artwork rather than a claim of an actual recording.",
            },
        },

        {
            "story_type": "violin_physics",
            "topic": "How sul ponticello bowing near the bridge emphasizes high harmonics",
            "title": "Why Sul Ponticello Sounds So Bright",
            "description": "sul ponticello bowing near violin bridge high harmonics Helmholtz motion",
            "reference_urls": [
                {
                    "title": "Articulation and vibrato on the violin",
                    "url": "https://www.phys.unsw.edu.au/jw/violinarticulation.html",
                },
            ],
            "deterministic_fallback": {
                "content_origin": "curated_deterministic_evergreen_explainer",
                "allowed_publisher_domains": ["phys.unsw.edu.au"],
                "reference_attribution": "University of New South Wales Music Acoustics, Articulation and vibrato on the violin.",
                "core_claim": "Sul ponticello bowing near the bridge makes stable, regular string motion difficult and can produce an irregular tone rich in high harmonics.",
                "hook": "Why does sul ponticello sound so bright?",
                "narration_sentences": [
                    "Why does sul ponticello sound so bright?",
                    "Sul ponticello means bowing very close to the violin bridge itself.",
                    "This makes regular string motion difficult to maintain.",
                    "The result is an irregular tone rich in harmonics.",
                ],
                "narration_evidence": [
                    {"sentence_number": 2, "quote": "Bowing the string over the bridge"},
                    {"sentence_number": 3, "quote": "stable, regular Helmholtz motion"},
                    {"sentence_number": 4, "quote": "peculiar and irregular sound, with lots of high harmonics"},
                ],
                "scenes": [
                    {
                        "id": "sul-ponticello-hook",
                        "caption": "BOWING CLOSE TO THE BRIDGE",
                        "image_prompt": "Vertical 9:16 premium technical editorial illustration of a complete violin in a close three-quarter view. Show the bow hair contacting the strings very near the bridge, with plausible spacing and instrument anatomy. Emphasize the bow-to-string contact area without depicting fingers on the fingerboard, labels, measurements, notation, interface panels or watermark. Deep walnut shadows, restrained copper light and warm ivory detail.",
                        "visual_mode": "mechanism_illustration",
                        "narration_sentence_indexes": [0, 1],
                        "director_visual_contract": {
                            "required_visual_concepts": ["bridge", "strings", "vibration"],
                            "preferred_visual_libraries": ["musical-instruments", "technical-visuals"],
                            "visual_subject": "Bow hair contacting the violin strings close to the bridge",
                            "setting": "A close, physically plausible violin bridge and bow-contact study.",
                            "environment": "abstract",
                            "required_vector_mode": "mechanism_illustration",
                        },
                    },
                    {
                        "id": "sul-ponticello-motion",
                        "caption": "REGULAR STRING MOTION BECOMES DIFFICULT",
                        "image_prompt": "Vertical 9:16 technical editorial illustration of a violin bridge and bowed string with a restrained schematic depiction of irregular string motion near the bridge. Keep the image explanatory rather than measured: no axes, numeric values, fabricated spectrum, software UI, captions, labels or watermark. Use clean copper and ivory traces over dark walnut.",
                        "visual_mode": "mechanism_illustration",
                        "narration_sentence_indexes": [2],
                        "director_visual_contract": {
                            "required_visual_concepts": ["bridge", "strings", "vibration"],
                            "preferred_visual_libraries": ["musical-instruments", "technical-visuals"],
                            "visual_subject": "Irregular bowed-string motion close to the violin bridge",
                            "setting": "A precise technical study of the bowed string and bridge contact.",
                            "environment": "laboratory",
                            "required_vector_mode": "mechanism_illustration",
                        },
                    },
                    {
                        "id": "sul-ponticello-payoff",
                        "caption": "A BRIGHT TONE RICH IN HARMONICS",
                        "image_prompt": "Vertical 9:16 illustrated Violin Prince performance payoff with a complete violin and bow. Show the bow working near the bridge and a restrained set of warm harmonic ribbons flowing from the strings as explanatory artwork, not measured audio data or recorded live footage. Keep both hands and the instrument anatomically plausible and unobstructed; no text boxes, labels, notation, logos or watermark.",
                        "visual_mode": "cover_performance",
                        "narration_sentence_indexes": [3],
                        "director_visual_contract": {
                            "required_visual_concepts": ["violin-performance"],
                            "preferred_visual_libraries": ["musical-instruments", "technical-visuals"],
                            "visual_subject": "A complete Violin Prince performance illustration with bow near the bridge",
                            "setting": "A warm concert-stage illustration centered on the complete violin and bow.",
                            "environment": "concert_stage",
                            "required_vector_mode": "cover_performance",
                        },
                    },
                ],
                "cover_payoff": "Use an illustrated Violin Prince performance insert with the bow close to the bridge and restrained harmonic ribbons; clearly present it as explanatory artwork, not an actual recording.",
            },
        },
    ],
    "production-tech": [
        {
            "story_type": "music_technology",
            "topic": "How digital audio sampling sets the highest frequency a recording can represent",
            "title": "How Digital Audio Captures Sound",
            "description": "digital audio sampling Nyquist theorem sample rate highest frequency",
            "reference_urls": [
                {
                    "title": "7.1 The Nyquist-Shannon sampling theorem",
                    "url": "https://www.cs.cmu.edu/~15322/book/ch07/01.html",
                },
                {
                    "title": "Section 2.3: Sampling Theory",
                    "url": "https://sites.music.columbia.edu/cmc/MusicAndComputers/chapter2/02_03.php",
                },
                {
                    "title": "3.2 Sampling and quantisation",
                    "url": "https://www.open.edu/openlearn/digital-computing/exploring-communications-technology/content-section-3.2",
                },
            ],
            "deterministic_fallback": {
                "content_origin": "curated_deterministic_evergreen_explainer",
                "allowed_publisher_domains": ["sites.music.columbia.edu"],
                "reference_attribution": "Columbia University, Music and Computers, Section 2.3: Sampling Theory.",
                "core_claim": "For a band-limited signal, accurate digital representation requires a sampling rate of at least twice its highest frequency.",
                "hook": "How does sampling rate limit recorded frequencies?",
                "narration_sentences": [
                    "How does sampling rate limit recorded frequencies?",
                    "Sampling turns a continuous waveform into digital samples.",
                    "The sampling rate must be at least twice the highest frequency.",
                    "This important rule is called the Nyquist sampling theorem."
                ],
                "narration_evidence": [
                    {"sentence_number": 2, "quote": "sample a continuous waveform to represent it digitally"},
                    {"sentence_number": 3, "quote": "at least twice the highest frequency"},
                    {"sentence_number": 4, "quote": "the Nyquist sampling theorem"}
                ],
                "scenes": [
                    {
                        "id": "sampling-hook",
                        "caption": "HOW OFTEN IS SOUND SAMPLED?",
                        "image_prompt": "Vertical 9:16 premium editorial illustration contrasting a smooth continuous sound wave with a sequence of discrete sample markers. Keep the relationship conceptual and unnumbered; do not invent sample rates, axes, measurements or a real software interface. Deep walnut background, copper waveform and warm ivory details.",
                        "visual_mode": "macro_illustration",
                        "narration_sentence_indexes": [0, 1]
                    },
                    {
                        "id": "nyquist-sampling",
                        "caption": "SAMPLES MUST CAPTURE THE WAVE",
                        "image_prompt": "Vertical 9:16 cinematic technical illustration of a smooth waveform and evenly spaced sample points, followed by a clean conceptual frequency comparison representing the Nyquist rule. No numeric sample rate, fabricated spectrum, false measured plot, software UI or brand logo. Elegant premium 2D design with copper, walnut and ivory.",
                        "visual_mode": "mechanism_illustration",
                        "narration_sentence_indexes": [2]
                    },
                    {
                        "id": "sampling-payoff",
                        "caption": "FROM SOUND TO DIGITAL MUSIC",
                        "image_prompt": "Vertical 9:16 illustrated Violin Prince cover-performance payoff. Show the approved full-body violinist playing a complete violin and bow while an abstract waveform resolves into discrete sample points beside the instrument. Clearly conceptual artwork, not an actual audio-processing demonstration or recorded creator take. No text box, lyrics, notation, software UI, logo or watermark.",
                        "visual_mode": "cover_performance",
                        "narration_sentence_indexes": [3]
                    }
                ],
                "cover_payoff": "Use an illustrated Violin Prince violin-performance insert while an abstract waveform resolves into sample points, demonstrating the sound-to-digital idea without claiming a real creator recording or processing test."
            }
        },
        {
                "story_type": "music_technology",
                "topic": "How audio compression reduces the gap between loud and quiet music passages",
                "title": "Why Music Uses Audio Compression",
                "description": "digital audio dynamic range compression threshold ratio music recording",
                "reference_urls": [
                        {
                                "title": "13.6 Dynamic range compression",
                                "url": "https://www.cs.cmu.edu/~15322/book/ch13/06.html"
                        }
                ],
                "deterministic_fallback": {
                        "content_origin": "curated_deterministic_evergreen_explainer",
                        "allowed_publisher_domains": [
                                "cs.cmu.edu"
                        ],
                        "reference_attribution": "Carnegie Mellon University, Principles of Computer Music, Section 13.6: Dynamic Range Compression.",
                        "core_claim": "Audio compression reduces dynamic range by turning down loud passages relative to quieter passages, with threshold and ratio controlling the reduction.",
                        "hook": "Why do modern music recordings use compression?",
                        "narration_sentences": [
                                "Why do modern music recordings use compression?",
                                "A compressor turns down loud passages relative to quieter ones.",
                                "It can keep a vocal at a consistent level within a mix.",
                                "That reduces the recording's dynamic range."
                        ],
                        "narration_evidence": [
                                {
                                        "sentence_number": 2,
                                        "quote": "turning down the loud passages relative to the quiet ones"
                                },
                                {
                                        "sentence_number": 3,
                                        "quote": "keeping a vocal at a consistent level within a mix"
                                },
                                {
                                        "sentence_number": 4,
                                        "quote": "A compressor reduces this range"
                                }
                        ],
                        "scenes": [
                                {
                                        "id": "compression-hook",
                                        "caption": "LOUD AND QUIET",
                                        "image_prompt": "Vertical 9:16 premium editorial illustration comparing a waveform with large loud-to-quiet differences against a more even waveform. Use only conceptual wave shapes with no numeric scales, invented measurements, real audio files or fake software interface. Dark walnut field, copper waveform and warm ivory accents.",
                                        "visual_mode": "macro_illustration",
                                        "narration_sentence_indexes": [
                                                0,
                                                1
                                        ]
                                },
                                {
                                        "id": "compression-mechanism",
                                        "caption": "THRESHOLD AND RATIO",
                                        "image_prompt": "Vertical 9:16 clean technical illustration of a compressor acting only above a clear conceptual threshold: louder waveform peaks are reduced while lower sections remain unchanged. Show the relationship visually without numeric dB values, fabricated settings, brand UI or measured claims. Premium editorial 2D linework in copper and ivory against walnut.",
                                        "visual_mode": "mechanism_illustration",
                                        "narration_sentence_indexes": [
                                                2
                                        ]
                                },
                                {
                                        "id": "compression-performance-payoff",
                                        "caption": "A MORE CONTROLLED RECORDING",
                                        "image_prompt": "Vertical 9:16 illustrated Violin Prince cover-performance payoff. Show the approved full-body violinist performing with complete violin and bow, while an abstract waveform beside the instrument has a more controlled dynamic envelope. Clearly conceptual artwork, not a real mix or recorded creator take. No text boxes, lyrics, notation, logo or watermark.",
                                        "visual_mode": "cover_performance",
                                        "narration_sentence_indexes": [
                                                3
                                        ]
                                }
                        ],
                        "cover_payoff": "Use an illustrated violin performance insert beside a conceptually controlled waveform, making clear that the image is explanatory artwork rather than a real recording or mixing demonstration."
                }
        },
        {
            "story_type": "music_technology",
            "topic": "How MIDI encodes musical performance instructions instead of recorded audio",
            "title": "What MIDI Data Actually Stores",
            "description": "MIDI digital performance data note on note off pitch key velocity bits bytes protocol",
            "reference_urls": [
                {
                    "title": "37. MIDI Data",
                    "url": "https://pages.uoregon.edu/emi/37.php",
                }
            ],
            "deterministic_fallback": {
                "content_origin": "curated_deterministic_evergreen_explainer",
                "allowed_publisher_domains": ["pages.uoregon.edu"],
                "reference_attribution": "Jeffrey Stolet, Electronic Music Interactive, 2nd edition, University of Oregon, Section 37: MIDI Data.",
                "core_claim": "MIDI messages carry digital information about a musical performance rather than recorded sound; note messages can identify pitch and velocity through bit and byte sequences.",
                "hook": "Is MIDI actually music, or performance instructions?",
                "narration_sentences": [
                    "Is MIDI actually music, or performance instructions?",
                    "MIDI data mainly carries information about a musical performance.",
                    "Some MIDI messages can include key velocities.",
                    "Those bits form bytes that carry digital commands between connected MIDI devices."
                ],
                "narration_evidence": [
                    {"sentence_number": 2, "quote": "carries information about a musical performance"},
                    {"sentence_number": 3, "quote": "127 possible key velocities (0 velocity is a special case)"},
                    {"sentence_number": 4, "quote": "These bits are grouped into eight-bit words"}
                ],
                "scenes": [
                    {
                        "id": "midi-hook",
                        "caption": "MIDI IS NOT A SOUND FILE",
                        "image_prompt": "Vertical 9:16 premium editorial illustration contrasting a musical keyboard key press with a stream of abstract digital message blocks. Make clear the subject is performance data, not an audio waveform. No readable text, digits, code, interface, logos or watermark. Dark walnut, copper light and warm ivory accents.",
                        "visual_mode": "macro_illustration",
                        "narration_sentence_indexes": [0, 1]
                    },
                    {
                        "id": "midi-message",
                        "caption": "PITCH AND VELOCITY DATA",
                        "image_prompt": "Vertical 9:16 clean technical illustration of one abstract note event branching into pitch and key-pressure/velocity indicators, then grouping into byte-like blocks. Use simple shapes rather than actual numbers or software UI. Accurate conceptual flow, premium copper and ivory linework on walnut.",
                        "visual_mode": "mechanism_illustration",
                        "narration_sentence_indexes": [2]
                    },
                    {
                        "id": "midi-performance-payoff",
                        "caption": "INSTRUCTIONS BECOME MUSIC",
                        "image_prompt": "Vertical 9:16 illustrated Violin Prince performance payoff. Show the approved full-body violinist and a complete violin and bow, with small abstract data blocks resolving into warm sound waves around the instrument. This is conceptual artwork, not a real MIDI playback capture. No text boxes, lyrics, notation, logo or watermark.",
                        "visual_mode": "cover_performance",
                        "narration_sentence_indexes": [3]
                    }
                ],
                "cover_payoff": "Use an illustrated Violin Prince performance insert while abstract MIDI data blocks resolve into sound waves, clearly distinguishing the artwork from an actual software or recording demonstration."
            }
        },
        {
            "story_type": "music_technology",
            "topic": "How audio bit depth controls quantization noise and dynamic range",
            "title": "What Digital Audio Bit Depth Changes",
            "description": "digital audio bit depth sample values 5-bit 16-bit quantization hiss",
            "reference_urls": [
                {
                    "title": "Sampled Fader",
                    "url": "https://sites.music.columbia.edu/cmc/MusicAndComputers/applets/2_2_sampled_fader.php",
                },
            ],
            "deterministic_fallback": {
                "content_origin": "curated_deterministic_evergreen_explainer",
                "allowed_publisher_domains": ["sites.music.columbia.edu"],
                "reference_attribution": "Columbia University, Music and Computers, Sampled Fader.",
                "core_claim": "Audio bit depth controls how many distinct amplitude levels represent a digital sample; 5-bit and 16-bit audio have very different level counts and quantization hiss.",
                "hook": "Why does digital audio need bit depth?",
                "narration_sentences": [
                    "Why does digital audio need bit depth?",
                    "Five bits mean just thirty-two distinct digital sample values.",
                    "Sixteen bits can provide sixty-five thousand levels with less hiss.",
                    "Quantization can sometimes add unwanted hiss across digital recordings.",
                ],
                "narration_evidence": [
                    {"sentence_number": 2, "quote": "quantizing to 5 bits, which only gives us 32 levels"},
                    {"sentence_number": 3, "quote": "16 bits, which yields 65,536 levels"},
                    {"sentence_number": 4, "quote": "Quantization can cause hiss in a digital recording"},
                ],
                "scenes": [
                    {
                        "id": "bit-depth-hook",
                        "caption": "WHY AUDIO NEEDS BIT DEPTH",
                        "image_prompt": "Vertical 9:16 premium editorial illustration of a smooth audio waveform beside a clean sequence of discrete amplitude steps. Show the move from continuous amplitude to representable digital levels conceptually, without numbers, axes, interface elements, invented measurements, labels or text panels. Deep walnut, restrained copper and warm ivory.",
                        "visual_mode": "macro_illustration",
                        "narration_sentence_indexes": [0, 1],
                    },
                    {
                        "id": "quantization-levels",
                        "caption": "MORE LEVELS, LESS ROUNDING ERROR",
                        "image_prompt": "Vertical 9:16 technical editorial illustration comparing a coarse stepped waveform with a finer stepped representation that follows the same smooth curve more closely. Use no numeric bit labels, scales, measured traces, fabricated values or software UI. Premium 2D linework in copper and ivory against dark walnut.",
                        "visual_mode": "mechanism_illustration",
                        "narration_sentence_indexes": [2],
                    },
                    {
                        "id": "bit-depth-performance-payoff",
                        "caption": "BIT DEPTH SHAPES THE RECORDING",
                        "image_prompt": "Vertical 9:16 illustrated Violin Prince performance payoff with a complete violin and bow. Let a subtle abstract waveform resolve into precise digital steps beside the instrument, clearly explanatory artwork rather than a real recording or measurement. Keep both hands anatomically plausible and unobstructed. No text boxes, lyrics, notation, logos or watermark.",
                        "visual_mode": "cover_performance",
                        "narration_sentence_indexes": [3],
                    },
                ],
                "cover_payoff": "Use an illustrated Violin Prince violin-performance insert as the digital audio waveform resolves into representable levels; clearly present it as explanatory artwork, not a recorded performance or real measurement.",
            },
        },
        {
            "story_type": "music_technology",
            "topic": "How MIDI control-change messages shape expressive performance details",
            "title": "MIDI Has More Than Note Commands",
            "description": "MIDI control change pitch bend aftertouch performance messages",
            "reference_urls": [
                {
                    "title": "37. MIDI Data",
                    "url": "https://pages.uoregon.edu/emi/37.php",
                },
            ],
            "deterministic_fallback": {
                "content_origin": "curated_deterministic_evergreen_explainer",
                "allowed_publisher_domains": ["pages.uoregon.edu"],
                "reference_attribution": "Jeffrey Stolet, Electronic Music Interactive, 2nd edition, University of Oregon, Section 37: MIDI Data.",
                "core_claim": "MIDI carries musical performance information through messages including pitch bend, aftertouch and control changes that permit subtle expressive shaping.",
                "hook": "How does MIDI add expression to notes?",
                "narration_sentences": [
                    "How does MIDI add expression to notes?",
                    "MIDI carries control-change messages alongside basic note events too.",
                    "MIDI also sends messages about pitch bend and expressive control.",
                    "A MIDI byte groups eight bits into one word.",
                ],
                "narration_evidence": [
                    {"sentence_number": 2, "quote": "messages called Control change messages"},
                    {"sentence_number": 3, "quote": "messages about Pitch bend and more than"},
                    {"sentence_number": 4, "quote": "These bits are grouped into eight-bit words"},
                ],
                "scenes": [
                    {
                        "id": "midi-expression-hook",
                        "caption": "MIDI GOES BEYOND NOTE-ON",
                        "image_prompt": "Vertical 9:16 premium editorial illustration of one abstract musical note-event branching into a few separate expressive control paths. Use clear original geometric data motifs, not code, numbers, software UI or readable text. Deep walnut, copper glow and warm ivory.",
                        "visual_mode": "macro_illustration",
                        "narration_sentence_indexes": [0, 1],
                    },
                    {
                        "id": "midi-expression-controls",
                        "caption": "PITCH BEND AND AFTERTOUCH",
                        "image_prompt": "Vertical 9:16 clean technical editorial illustration showing a single sustained musical line with a subtle pitch curve and a separate pressure-response contour. These are conceptual visual symbols, not measured data or a software screenshot. Premium copper and ivory linework on dark walnut; no numbers, axes or labels.",
                        "visual_mode": "mechanism_illustration",
                        "narration_sentence_indexes": [2],
                    },
                    {
                        "id": "midi-expression-payoff",
                        "caption": "SMALL CONTROLS, MORE EXPRESSION",
                        "image_prompt": "Vertical 9:16 illustrated Violin Prince performance payoff with a complete violin and bow. Let a few abstract control paths resolve into a warm musical phrase around the instrument. Clearly conceptual artwork, not a real MIDI recording or software demonstration; no text boxes, notation, logos or watermark.",
                        "visual_mode": "cover_performance",
                        "narration_sentence_indexes": [3],
                    },
                ],
                "cover_payoff": "Use an illustrated Violin Prince performance insert with abstract control paths shaping a musical phrase, clearly distinguishing it from an actual recording or software capture.",
            },
        },
        {
            "story_type": "music_technology",
            "topic": "How MP3 compression uses hearing to make music files smaller",
            "title": "How MP3 Makes Music Files Smaller",
            "description": "MP3 lossy audio compression psychoacoustic masking imperceptible frequencies smaller music files",
            "reference_urls": [
                {
                    "title": "15.2 (MP3) Lossy compression",
                    "url": "https://www.cs.cmu.edu/~15322/book/ch15/02.html",
                },
            ],
            "deterministic_fallback": {
                "content_origin": "curated_deterministic_evergreen_explainer",
                "allowed_publisher_domains": ["cs.cmu.edu"],
                "reference_attribution": "Carnegie Mellon University, Principles of Computer Music, Section 15.2: (MP3) Lossy compression.",
                "core_claim": "MP3 and other perceptual audio codecs can reduce music file sizes by removing frequency information that auditory masking makes difficult to hear, while keeping distortion nearly imperceptible.",
                "hook": "How can MP3 shrink music without silence?",
                "narration_sentences": [
                    "How can MP3 shrink music without silence?",
                    "Louder frequencies can mask quieter nearby sounds in music.",
                    "Lossy audio codecs remove frequencies that listeners cannot easily perceive.",
                    "MP3 makes music files smaller with nearly imperceptible distortion.",
                ],
                "narration_evidence": [
                    {"sentence_number": 2, "quote": "louder frequencies mask quieter ones"},
                    {"sentence_number": 3, "quote": "When frequencies cannot be perceived"},
                    {"sentence_number": 4, "quote": "nearly imperceptible distortion"},
                ],
                "scenes": [
                    {
                        "id": "mp3-hook",
                        "caption": "HOW CAN MUSIC LOSE DATA?",
                        "image_prompt": "Vertical 9:16 premium editorial illustration of a rich musical waveform surrounded by subtle frequency bands, with a few quiet bands fading into the background while the main musical shape remains clear. No readable text, numbers, axes, labels or software UI. Deep walnut shadows, restrained copper glow and warm ivory detail.",
                        "visual_mode": "macro_illustration",
                        "narration_sentence_indexes": [0, 1],
                    },
                    {
                        "id": "mp3-masking",
                        "caption": "LOUDER SOUNDS CAN MASK QUIETER ONES",
                        "image_prompt": "Vertical 9:16 technical editorial illustration of two nearby abstract frequency bands: one stronger band visually obscures a softer band, communicating auditory masking without claiming a measured spectrum. Use original clean 2D shapes, no numeric frequencies, axes, fabricated measurements, labels or interface. Copper and ivory linework against dark walnut.",
                        "visual_mode": "mechanism_illustration",
                        "narration_sentence_indexes": [2],
                    },
                    {
                        "id": "mp3-payoff",
                        "caption": "SMALLER FILE, NEARLY THE SAME EXPERIENCE",
                        "image_prompt": "Vertical 9:16 illustrated Violin Prince cover-performance payoff with a complete violin and bow. A compact abstract digital waveform resolves into a warm musical phrase beside the instrument, showing compression as a change in stored information rather than a change to the player's performance. Clearly explanatory artwork, not an audio codec demonstration or creator recording. No text boxes, notation, numbers, software UI, logos or watermark.",
                        "visual_mode": "cover_performance",
                        "narration_sentence_indexes": [3],
                    },
                ],
                "cover_payoff": "Use an illustrated Violin Prince performance insert beside a compact abstract audio waveform, communicating that perceptual compression reduces stored data while preserving most of the listening experience; present it as explanatory artwork, not a recording test.",
            },
        },
    ],
    "melody-stories": [
        {
            "story_type": "melody_and_composition",
            "topic": "How melodic motion moves between repeated, stepwise, and skipped pitches",
            "title": "The Three Ways a Melody Moves",
            "description": "melodic motion repeated pitches stepwise movement skipped intervals music theory",
            "reference_urls": [
                {
                    "title": "Melodic Motion",
                    "url": "https://fundamentalsofmusictheory.umasscreate.net/unit-14/",
                },
                {
                    "title": "4.3: Melody - Humanities LibreTexts",
                    "url": "https://human.libretexts.org/Bookshelves/Music/Music_Theory/Understanding_Basic_Music_Theory_%28Schmidt-Jones%29/04%3A_Defintions/4.03%3A_Melody",
                },
            ],
            "deterministic_fallback": {
                "content_origin": "curated_deterministic_evergreen_explainer",
                "allowed_publisher_domains": ["fundamentalsofmusictheory.umasscreate.net"],
                "reference_attribution": "Fundamentals of Theory (An Introduction), Unit 14: Melody, course resources for Music 110, UMassCreate.",
                "core_claim": "A melody is a succession of pitches; a pitch can repeat, move by step, or skip, and stepwise or skipped motion can move in ascending or descending directions.",
                "hook": "How does a melody move between pitches?",
                "narration_sentences": [
                    "How does a melody move between pitches?",
                    "A pitch may repeat the one before it.",
                    "Stepwise motion may move in either ascending or descending directions.",
                    "Skipping larger intervals is called disjunct motion in music theory."
                ],
                "narration_evidence": [
                    {"sentence_number": 2, "quote": "it can repeat the previous pitch"},
                    {"sentence_number": 3, "quote": "the direction of this motion as ascending or descending"},
                    {"sentence_number": 4, "quote": "we call this DISJUNCT MOTION"}
                ],
                "scenes": [
                    {
                        "id": "motion-hook",
                        "caption": "ONE PITCH, THREE MOVES",
                        "image_prompt": "Vertical 9:16 premium editorial illustration. One glowing pitch point branches into three visual paths: a repeated point at the same height, a small step to a neighboring level, and a larger skip to a distant level. Pure abstract motion graphics, not musical notation; no note names, staff lines, lyrics, numbers, copied melody or labels. Warm walnut shadows, copper light and restrained ivory accents.",
                        "visual_mode": "macro_illustration",
                        "narration_sentence_indexes": [0, 1]
                    },
                    {
                        "id": "stepwise-motion",
                        "caption": "STEP OR SKIP",
                        "image_prompt": "Vertical 9:16 cinematic editorial music-theory visualization. Show two separate abstract pitch paths: a sequence of small ascending and descending moves, then a contrasting larger interval leap. Each point glows subtly as the path moves; no notation, note names, measurements, lyrics, copied song or labels. Premium 2D linework with warm copper and ivory against dark walnut.",
                        "visual_mode": "melody_map",
                        "narration_sentence_indexes": [2]
                    },
                    {
                        "id": "motion-cover-payoff",
                        "caption": "HEAR THE MOVEMENT",
                        "image_prompt": "Vertical 9:16 illustrated Violin Prince cover-performance payoff. Show the approved full-body violinist and complete violin and bow on a cinematic diagonal. An original sequence of repeated, stepwise and skipped abstract pitch points travels beside the instrument, clearly functioning as an illustration rather than recorded performance footage. No text boxes, lyrics, notation, logo or watermark.",
                        "visual_mode": "cover_performance",
                        "narration_sentence_indexes": [3]
                    }
                ],
                "cover_payoff": "Use an illustrated violin-performance insert with three original abstract pitch paths—repeated, stepwise and skipped—resolving beside the instrument, clearly distinguishing the artwork from an actual creator recording."
            }
        },
        {
                "story_type": "melody_and_composition",
                "topic": "How a short melodic idea becomes a sequence at another pitch level",
                "title": "How Melodies Build Musical Sequences",
                "description": "music theory melodic sequence motive repeated interval patterns transposed pitch level",
                "reference_urls": [
                        {
                                "title": "25. Diatonic Descending-fifth Sequences",
                                "url": "https://milnepublishing.geneseo.edu/fundamentals-function-form/chapter/25-diatonic-descending-fifth-sequences/"
                        }
                ],
                "deterministic_fallback": {
                        "content_origin": "curated_deterministic_evergreen_explainer",
                        "allowed_publisher_domains": [
                                "geneseo.edu"
                        ],
                        "reference_attribution": "Andre Mount, Fundamentals, Function, and Form, Chapter 25: Diatonic Descending-fifth Sequences, SUNY Geneseo.",
                        "core_claim": "A musical sequence repeats a melodic or harmonic pattern at different but predictable pitch levels.",
                        "hook": "Why repeat a melody at another pitch?",
                        "narration_sentences": [
                                "Why repeat a melody at another pitch?",
                                "A melodic pattern returns at a higher or lower pitch level.",
                                "Each repetition shifts its familiar shape to another pitch level.",
                                "This repeated design is called a sequence."
                        ],
                        "narration_evidence": [
                                {
                                        "sentence_number": 2,
                                        "quote": "successively higher or lower pitch levels"
                                },
                                {
                                        "sentence_number": 3,
                                        "quote": "pitch level of each repetition"
                                },
                                {
                                        "sentence_number": 4,
                                        "quote": "patterning is called a sequence"
                                }
                        ],
                        "scenes": [
                                {
                                        "id": "sequence-hook",
                                        "caption": "A MUSICAL IDEA RETURNS",
                                        "image_prompt": "Vertical 9:16 premium editorial illustration of a short abstract pitch contour appearing, then returning at a different vertical level. Keep the pattern original and purely conceptual, not recognizable notation or a copied melody. No note names, lyrics, staff lines, measurements, labels or logos. Warm copper and ivory on dark walnut.",
                                        "visual_mode": "macro_illustration",
                                        "narration_sentence_indexes": [
                                                0,
                                                1
                                        ]
                                },
                                {
                                        "id": "sequence-mechanism",
                                        "caption": "SAME INTERVALS, NEW LEVEL",
                                        "image_prompt": "Vertical 9:16 cinematic music-theory visualization showing an original small interval pattern repeated higher or lower while preserving its relative shape. Use abstract glowing points and clean motion paths, not copied sheet music, song notation, labels or numerical measurements. Premium 2D linework with restrained copper light on walnut.",
                                        "visual_mode": "melody_map",
                                        "narration_sentence_indexes": [
                                                2
                                        ]
                                },
                                {
                                        "id": "sequence-performance-payoff",
                                        "caption": "HEAR THE PATTERN RETURN",
                                        "image_prompt": "Vertical 9:16 illustrated Violin Prince cover-performance payoff. Show the approved full-body violinist playing a complete violin and bow, with the same original abstract pitch contour appearing at a second pitch level beside the instrument. This is educational artwork, not footage of a recorded creator performance. No text boxes, lyrics, notation, logo or watermark.",
                                        "visual_mode": "cover_performance",
                                        "narration_sentence_indexes": [
                                                3
                                        ]
                                }
                        ],
                        "cover_payoff": "Use an illustrated Violin Prince performance insert with an original melodic contour repeated at a different pitch level, clearly distinguished from real performance footage."
                }
        },
        {
            "story_type": "melody_and_composition",
            "topic": "How musical cadences create a sense of arrival at phrase endings",
            "title": "Why Music Uses Cadences",
            "description": "music theory cadences musical phrase endings harmonic arrival point closure punctuation",
            "reference_urls": [
                {
                    "title": "Section 7.4 Cadences",
                    "url": "https://musictheory.pugetsound.edu/mt21c/cadences.html",
                }
            ],
            "deterministic_fallback": {
                "content_origin": "curated_deterministic_evergreen_explainer",
                "allowed_publisher_domains": ["musictheory.pugetsound.edu"],
                "reference_attribution": "University of Puget Sound, Music Theory for the 21st-Century Classroom, Section 7.4: Cadences.",
                "core_claim": "A cadence is a harmonic arrival point that gives listeners a moment to process a passage and helps a musical phrase feel more or less complete.",
                "hook": "What makes a musical phrase feel finished?",
                "narration_sentences": [
                    "What makes a musical phrase feel finished?",
                    "A cadence is a harmonic arrival point in music.",
                    "It gives the listener time to process a short musical passage.",
                    "Then the music continues into its next idea."
                ],
                "narration_evidence": [
                    {"sentence_number": 2, "quote": "A cadence is a harmonic arrival point"},
                    {"sentence_number": 3, "quote": "the ear gets a moment to process a short passage of music"},
                    {"sentence_number": 4, "quote": "the music continues. We will"}
                ],
                "scenes": [
                    {
                        "id": "cadence-hook",
                        "caption": "WHERE A MUSICAL IDEA LANDS",
                        "image_prompt": "Vertical 9:16 premium editorial illustration of an abstract melodic phrase flowing toward a clear point of arrival. Use visual punctuation through spacing and a soft pause, not literal text or music notation. Deep walnut shadows, copper light and warm ivory.",
                        "visual_mode": "macro_illustration",
                        "narration_sentence_indexes": [0, 1]
                    },
                    {
                        "id": "cadence-arrival",
                        "caption": "A MOMENT OF HARMONIC ARRIVAL",
                        "image_prompt": "Vertical 9:16 technical editorial illustration showing an abstract sequence of harmonic shapes approaching a stable resting point, followed by open space suggesting a pause before continuation. No chord labels, notation, numbers or copied musical passage. Restrained copper and ivory on walnut.",
                        "visual_mode": "melody_map",
                        "narration_sentence_indexes": [2]
                    },
                    {
                        "id": "cadence-performance-payoff",
                        "caption": "THE PHRASE RESOLVES",
                        "image_prompt": "Vertical 9:16 illustrated Violin Prince performance payoff. Show the approved full-body violinist performing with complete violin and bow as an abstract luminous phrase resolves into a resting point, then leaves room for the next idea. This is explanatory artwork, not recorded performance footage. No text boxes, lyrics, notation, logo or watermark.",
                        "visual_mode": "cover_performance",
                        "narration_sentence_indexes": [3]
                    }
                ],
                "cover_payoff": "Use an illustrated Violin Prince performance insert with an abstract phrase that arrives, pauses and leads onward, clearly presented as explanatory artwork."
            }
        },
        {
            "story_type": "melody_and_composition",
            "topic": "How counterpoint combines independent melodic lines into a unified musical texture",
            "title": "How Separate Melodies Fit Together",
            "description": "counterpoint independent melodic lines combine texture music theory",
            "reference_urls": [
                {
                    "title": "Counterpoint in Music with Beth Denisch",
                    "url": "https://online.berklee.edu/takenote/contemporary-counterpoint-interview-beth-denisch/",
                },
                {
                    "title": "Species Counterpoint",
                    "url": "https://musictheory.pugetsound.edu/mt21c/SpeciesCounterpoint.html",
                },
            ],
            "deterministic_fallback": {
                "content_origin": "curated_deterministic_evergreen_explainer",
                "allowed_publisher_domains": ["online.berklee.edu"],
                "reference_attribution": "Berklee Online, Counterpoint in Music with Beth Denisch.",
                "core_claim": "Counterpoint combines independent melodic lines, with each voice retaining its melodic identity while contributing to a polyphonic texture.",
                "hook": "Why do separate melodies sound rich together?",
                "narration_sentences": [
                    "Why do separate melodies sound rich together?",
                    "Counterpoint means independent melodic lines combine to create music.",
                    "Each voice keeps its own melodic identity while contributing independently.",
                    "Together, separate voices form a polyphonic texture in music."
                ],
                "narration_evidence": [
                    {"sentence_number": 2, "quote": "two or more independent melodic lines working together"},
                    {"sentence_number": 3, "quote": "each voice also maintains its melodic independence"},
                    {"sentence_number": 4, "quote": "primary texture of this composition is polyphonic"}
                ],
                "scenes": [
                    {
                        "id": "counterpoint-hook",
                        "caption": "MORE THAN ONE MELODY",
                        "image_prompt": "Vertical 9:16 premium editorial illustration of two distinct abstract melodic paths moving independently across the same musical space. Let each path keep its own shape while their spacing suggests a coherent whole. Original abstract graphics only; no notation, lyrics, labels, numbers or copied composition. Deep walnut, copper glow and ivory accents.",
                        "visual_mode": "macro_illustration",
                        "narration_sentence_indexes": [0, 1]
                    },
                    {
                        "id": "counterpoint-lines",
                        "caption": "SEPARATE BUT CONNECTED",
                        "image_prompt": "Vertical 9:16 cinematic music-theory visualization showing two independent melodic lines with distinct contours that align into a balanced combined texture. Use original abstract luminous points and paths, not sheet music, note names, labels or numeric values. Warm copper and ivory on dark walnut.",
                        "visual_mode": "melody_map",
                        "narration_sentence_indexes": [2]
                    },
                    {
                        "id": "counterpoint-payoff",
                        "caption": "INDEPENDENCE MEETS UNITY",
                        "image_prompt": "Vertical 9:16 illustrated Violin Prince cover-performance payoff. Show the approved full-body violinist playing a complete violin and bow while two original abstract melodic lines flow independently and meet in a coherent visual composition. Clearly explanatory artwork, not recorded performance footage. No text boxes, lyrics, notation, logo or watermark.",
                        "visual_mode": "cover_performance",
                        "narration_sentence_indexes": [3]
                    }
                ],
                "cover_payoff": "Use an illustrated Violin Prince performance insert with two original independent melodic paths combining into one balanced texture, clearly presented as explanatory artwork rather than a recorded creator take."
            }
        },
                {
            "story_type": "melody_and_composition",
            "topic": "How composers develop short musical motives through later sequences",
            "title": "The Tiny Idea Behind a Bigger Melody",
            "description": "music theory motive motif smallest identifiable melodic idea development sequences composition",
            "reference_urls": [
                {
                    "title": "Motive",
                    "url": "https://musictheory.pugetsound.edu/mt21c/MotiveSection.html",
                },
            ],
            "deterministic_fallback": {
                "content_origin": "curated_deterministic_evergreen_explainer",
                "allowed_publisher_domains": ["musictheory.pugetsound.edu"],
                "reference_attribution": "University of Puget Sound, Music Theory for the 21st-Century Classroom, Section 11.1: Motive.",
                "core_claim": "A motive or motif is the smallest identifiable melodic idea in music; composers can extract and develop motives through sequences later in a movement.",
                "hook": "What makes a tiny musical idea memorable?",
                "narration_sentences": [
                    "What makes a tiny musical idea memorable?",
                    "Motives are the smallest identifiable melodic ideas in music.",
                    "Composers often develop tiny ideas through sequences in long works.",
                    "A phrase's motives can reappear later in the movement.",
                ],
                "narration_evidence": [
                    {"sentence_number": 2, "quote": "smallest identifiable melodic idea in music"},
                    {"sentence_number": 3, "quote": "to develop them through sequences"},
                    {"sentence_number": 4, "quote": "Later in the movement we find Beethoven extracting motives"},
                ],
                "scenes": [
                    {
                        "id": "motive-hook",
                        "caption": "A TINY IDEA, A CLEAR IDENTITY",
                        "image_prompt": "Vertical 9:16 premium editorial illustration of a tiny original melodic contour made from a few glowing abstract pitch points. Let the little shape feel memorable and distinct, without using staff notation, note names, lyrics, copied compositions, measurements or text panels. Deep walnut, copper and warm ivory.",
                        "visual_mode": "macro_illustration",
                        "narration_sentence_indexes": [0, 1],
                    },
                    {
                        "id": "motive-development",
                        "caption": "ONE IDEA, MANY DEVELOPMENTS",
                        "image_prompt": "Vertical 9:16 cinematic music-theory visualization. Show one short original abstract pitch contour being extracted from a longer phrase and reappearing at a later point in a subtly developed sequence. Keep the contour invented and non-notational; no copied melody, labels, numerical values, sheet music or UI. Premium copper and ivory linework on dark walnut.",
                        "visual_mode": "melody_map",
                        "narration_sentence_indexes": [2],
                    },
                    {
                        "id": "motive-performance-payoff",
                        "caption": "A SMALL IDEA CAN RETURN",
                        "image_prompt": "Vertical 9:16 illustrated Violin Prince performance payoff, with a complete violin and bow. Let the same original abstract contour recur beside the instrument at different visual positions, suggesting a motif developing through a composition. Clearly explanatory artwork, not recorded performance footage. Keep hands anatomically plausible; no text boxes, lyrics, notation, logos or watermark.",
                        "visual_mode": "cover_performance",
                        "narration_sentence_indexes": [3],
                    },
                ],
                "cover_payoff": "Use an illustrated Violin Prince performance insert with the same original abstract motif returning in a developed form, clearly presented as explanatory artwork rather than actual performance footage.",
            },
        },
        {
            "story_type": "melody_and_composition",
            "topic": "How a minor triad shapes the opening motive of Mendelssohn's Fingal's Cave",
            "title": "Three Chord Tones, One Famous Melody",
            "description": "Mendelssohn Fingal's Cave opening motive minor triad ornamental neighbor melody harmony",
            "reference_urls": [
                {
                    "title": "Major Minor",
                    "url": "https://ccnmtl.columbia.edu/projects/majmin/lessons/10236.html",
                },
            ],
            "deterministic_fallback": {
                "content_origin": "curated_deterministic_evergreen_explainer",
                "allowed_publisher_domains": ["ccnmtl.columbia.edu"],
                "reference_attribution": "Columbia University Center for New Media Teaching and Learning, Major & Minor in Elaborated Triads, Lesson 4.",
                "core_claim": "The opening of Mendelssohn's Fingal's Cave uses a melodic motive based on a minor triad; a neighboring ornamental note briefly decorates the triad while the underlying harmony remains audible.",
                "hook": "Can three tones shape a famous melody?",
                "narration_sentences": [
                    "Can three tones shape a famous melody?",
                    "Mendelssohn builds a motive from the underlying minor triad.",
                    "He briefly adds a neighbor, then returns to the triad.",
                    "The whole passage still grows from one minor triad.",
                ],
                "narration_evidence": [
                    {"sentence_number": 2, "quote": "have a motive based on the triad"},
                    {"sentence_number": 3, "quote": "go right back to its neighbor in the triad"},
                    {"sentence_number": 4, "quote": "elaboration of a single underlying minor triad"},
                ],
                "scenes": [
                    {
                        "id": "minor-triad-hook",
                        "caption": "THREE TONES, ONE MOTIVE",
                        "image_prompt": "Vertical 9:16 premium editorial music illustration: three distinct glowing pitch points form a compact minor-triad shape, with a restrained amber line suggesting a melodic idea. Keep it abstract and original, not sheet music or a copied score. Deep walnut, copper and warm ivory; no labels, lyrics, logos, measurements or text panels.",
                        "visual_mode": "macro_illustration",
                        "narration_sentence_indexes": [0, 1],
                    },
                    {
                        "id": "neighboring-note-decoration",
                        "caption": "ONE NOTE ADDS COLOR",
                        "image_prompt": "Vertical 9:16 cinematic music-theory visualization of a three-point minor-triad motif with one neighboring pitch briefly appearing beside a chord tone before resolving back. Use original abstract pitch dots and lines, not recognizable notation or a copied Mendelssohn score. Premium copper and ivory on dark walnut; no labels, axes or UI.",
                        "visual_mode": "melody_map",
                        "narration_sentence_indexes": [2],
                    },
                    {
                        "id": "fingals-cave-payoff",
                        "caption": "THE CHORD REMAINS THE FOUNDATION",
                        "image_prompt": "Vertical 9:16 illustrated Violin Prince performance payoff with a complete violin and bow. A small original three-tone motif and one neighboring ornamental accent resolve into a warm harmonic glow beside the instrument. Clearly explanatory artwork, not footage or a reconstruction of Mendelssohn's score. Keep hands anatomically plausible; no text boxes, notation, logos or watermark.",
                        "visual_mode": "cover_performance",
                        "narration_sentence_indexes": [3],
                    },
                ],
                "cover_payoff": "Use an illustrated Violin Prince performance insert with an original three-tone motif and a single neighboring ornamental accent resolving back into the underlying triad; present it as explanatory artwork, not recorded performance.",
            },
        },
        {
            "story_type": "melody_and_composition",
            "topic": "How monophonic, homophonic, and polyphonic textures differ",
            "title": "Three Ways Music Can Be Layered",
            "description": "monophony homophony polyphony music texture solo melody chords independent lines",
            "reference_urls": [
                {
                    "title": "Counterpoint in Music with Beth Denisch",
                    "url": "https://online.berklee.edu/takenote/contemporary-counterpoint-interview-beth-denisch/",
                },
            ],
            "deterministic_fallback": {
                "content_origin": "curated_deterministic_evergreen_explainer",
                "allowed_publisher_domains": ["online.berklee.edu"],
                "reference_attribution": "Berklee Online, Counterpoint in Music with Beth Denisch.",
                "core_claim": "Music texture can be monophonic when a single line stands alone, homophonic when chords dominate, or polyphonic when independent melodic lines work together.",
                "hook": "How many musical lines can you hear?",
                "narration_sentences": [
                    "How many musical lines can you hear?",
                    "A solo flute shows what monophony means in music.",
                    "Music made mostly of chords often creates a homophonic texture.",
                    "Several independent melodies create polyphonic musical texture in music.",
                ],
                "narration_evidence": [
                    {"sentence_number": 2, "quote": "a piece for solo flute makes monophony"},
                    {"sentence_number": 3, "quote": "Music made mostly of chords creates a homophonic texture"},
                    {"sentence_number": 4, "quote": "independent melodic lines working together to create music"},
                ],
                "scenes": [
                    {
                        "id": "music-texture-hook",
                        "caption": "HOW MANY LINES DO YOU HEAR?",
                        "image_prompt": "Vertical 9:16 premium editorial illustration of one clear melodic line entering a dark musical space. Let the line suggest a single voice before other abstract layers appear. Original visual design only; no notation, copied melodies, labels, numbers or text panels. Deep walnut, copper light and warm ivory.",
                        "visual_mode": "macro_illustration",
                        "narration_sentence_indexes": [0, 1],
                    },
                    {
                        "id": "music-texture-contrast",
                        "caption": "ONE LINE, CHORDS OR MANY LINES",
                        "image_prompt": "Vertical 9:16 clean music-theory visualization contrasting three original abstract textures: one line alone, one melody supported by a chordal block, and several independent melodic lines. Make each pattern visually distinct without notation, labels, numbers, axes or copied musical material. Premium copper and ivory on dark walnut.",
                        "visual_mode": "melody_map",
                        "narration_sentence_indexes": [2],
                    },
                    {
                        "id": "music-texture-payoff",
                        "caption": "THREE TEXTURES, ONE MUSICAL WORLD",
                        "image_prompt": "Vertical 9:16 illustrated Violin Prince performance payoff with a complete violin and bow. Show several abstract melodic paths arranged around the instrument to suggest polyphonic texture, clearly as educational artwork rather than recorded creator footage. Keep hands plausible and unobstructed; no text boxes, notation, logos or watermark.",
                        "visual_mode": "cover_performance",
                        "narration_sentence_indexes": [3],
                    },
                ],
                "cover_payoff": "Use an illustrated Violin Prince performance insert with distinct abstract musical lines, clearly presented as educational artwork rather than an actual creator recording.",
            },
        },
    ],
    "real-performance": [
        {
            "story_type": "violin_cover_breakdown",
            "topic": "How left-hand finger placement changes pitch on the violin during a short phrase",
            "title": "How Violin Fingers Change Pitch",
            "description": "violin left hand finger placement string length pitch open strings bowing sustained notes",
            "reference_urls": [
                {
                    "title": "How does a violin work?",
                    "url": "https://phys.unsw.edu.au/~jw/violintro.html",
                }
            ],
            "deterministic_fallback": {
                "content_origin": "curated_deterministic_evergreen_explainer",
                "allowed_publisher_domains": ["phys.unsw.edu.au"],
                "reference_attribution": "Joe Wolfe, University of New South Wales, How does a violin work? An introduction to violin acoustics.",
                "core_claim": "Pressing a violin string at a shorter vibrating length raises its pitch; bowing supplies energy continuously, while an open string needs no left-hand stopping.",
                "hook": "Listen as this short violin phrase begins.",
                "narration_sentences": [
                    "Listen as this short violin phrase begins.",
                    "Pressing one string shorter gives it a higher pitch.",
                    "This short phrase moves through notes with changing string lengths.",
                    "Open strings can sound without finger changes or vibrato."
                ],
                "narration_evidence": [
                    {"sentence_number": 2, "quote": "holding the string firmly against the fingerboard"},
                    {"sentence_number": 3, "quote": "Shortening the string (stopping it further up the fingerboard)"},
                    {"sentence_number": 4, "quote": "On the open string, it will have no vibrato."}
                ],
                "scenes": [
                    {
                        "id": "finger-placement-hook",
                        "caption": "ONE PHRASE, MANY PITCHES",
                        "image_prompt": "Vertical 9:16 premium editorial macro illustration of a violin fingerboard and left hand in a plausible first-position playing shape. Show one fingertip stopping a string without distorting the hand or instrument. Warm walnut shadows, restrained copper highlights and ivory detail; no text, labels, diagrams, logos or watermark.",
                        "visual_mode": "macro_illustration",
                        "narration_sentence_indexes": [0, 1]
                    },
                    {
                        "id": "string-length-pitch",
                        "caption": "SHORTER STRING, HIGHER PITCH",
                        "image_prompt": "Vertical 9:16 physically plausible technical editorial illustration of a violin string above the fingerboard, showing how a left-hand fingertip changes the free vibrating length. Keep the bridge, nut, string and finger placement anatomically coherent; use a restrained visual highlight only, with no fabricated measurements, notation, labels or text panels.",
                        "visual_mode": "mechanism_illustration",
                        "narration_sentence_indexes": [2]
                    },
                    {
                        "id": "midi-phrase-performance-payoff",
                        "caption": "HEAR THE PHRASE TAKE SHAPE",
                        "image_prompt": "Vertical 9:16 illustrated Violin Prince performance payoff with the complete approved violin-and-bow character rig. Synchronize finger placement and bow motion to the supplied MIDI note events, including the mapped open-string notes. This is an original MIDI-led sampled performance illustration, not creator-recorded footage. Keep both hands plausible and unobstructed; no text boxes, notation, logos or watermark.",
                        "visual_mode": "cover_performance",
                        "narration_sentence_indexes": [3]
                    }
                ],
                "cover_payoff": "Use the built-in 24-note MIDI arrangement rendered with CC0 multisampled violin notes. Synchronize the animated finger and bow events to the exact MIDI timeline, and identify the result as a MIDI-led sampled performance rather than a creator-recorded take."
            }
        }
    ],
}


def curated_evergreen_story_seeds(slot_id, recent_topics=None):
    """Return a small, slot-specific set of source-backed evergreen concepts.

    These are editorial fallbacks, not generated facts. Every URL is fetched and
    article-verified before it can support a plan; the AI still writes and
    validates the original narration from those references.
    """
    candidates = EVERGREEN_REFERENCE_SEED_CATALOG.get(str(slot_id), [])
    recent = [
        str(value or "").strip()
        for value in (recent_topics or [])
        if str(value or "").strip()
    ]
    selected = []
    for candidate in candidates:
        topic = str(candidate.get("topic") or "").strip()
        topic_tokens = source_tokens(topic) - _GENERIC_ENTITY_WORDS
        duplicate = False
        for previous in recent:
            previous_tokens = source_tokens(previous) - _GENERIC_ENTITY_WORDS
            if not topic_tokens or not previous_tokens:
                continue
            shared = len(topic_tokens.intersection(previous_tokens))
            if shared >= min(3, len(topic_tokens)) and shared / len(topic_tokens) >= 0.60:
                duplicate = True
                break
        if duplicate:
            continue
        selected.append({
            **dict(candidate),
            "evidence_mode": "evergreen_reference",
        })
    return selected


def generate_evergreen_story_seed(slot_id, allowed_story_types, recent_topics=None):
    """Ask the model for an original educational angle, not a purported news event."""
    allowed = [str(value).strip() for value in (allowed_story_types or []) if str(value).strip()]
    if not allowed:
        raise PipelineError("No evergreen story types are configured for this production slot.")
    result = ai("text-generation", {
        "messages": [
            {
                "role": "system",
                "content": (
                    "You are the original-story concept editor for Violin Prince. Generate one evergreen "
                    "music explainer concept that an AI writer can turn into an original 20-24 second story. "
                    "This is not news reporting. Do not invent a recent event, named person, quote, statistic, "
                    "measurement, study result or product launch. Choose a stable, teachable question about violin "
                    "physics, instrument construction, acoustics, music production, audio technology, melody, "
                    "harmony, rhythm, composition or song structure. The topic must be fact-checkable using "
                    "independent university, scientific, professional or established educational references. "
                    "Return JSON only with story_type, topic, title and search_query. story_type must be exactly "
                    "one of: " + ", ".join(allowed) + "."
                ),
            },
            {
                "role": "user",
                "content": (
                    "Create one distinct original explainer angle for slot " + str(slot_id) + ". Avoid previously "
                    "used topics: " + json.dumps(recent_topics or [], ensure_ascii=False) +
                    ". Return one concise search query for authoritative reference articles. Do not write the script yet."
                ),
            },
        ],
        "chat_template_kwargs": {"enable_thinking": False, "clear_thinking": True},
        "max_completion_tokens": 650,
        "temperature": 0.55,
    })
    seed = parse_planner_result(result)
    if seed.get("skip"):
        raise PipelineError("Editorial agent skipped the evergreen concept request.")
    story_type = str(seed.get("story_type") or "").strip()
    topic = re.sub(r"\s+", " ", str(seed.get("topic") or "")).strip()
    title = re.sub(r"\s+", " ", str(seed.get("title") or "")).strip()
    search_query = re.sub(r"\s+", " ", str(seed.get("search_query") or "")).strip()
    if story_type not in set(allowed):
        raise PipelineError("AI evergreen concept selected a story_type outside this slot's contract.")
    if not topic or not title or len(topic) < 12 or len(topic) > 180 or len(search_query) < 8:
        raise PipelineError("AI evergreen concept is missing a specific topic, title or research query.")
    prohibited = re.compile(r"\b(?:today|yesterday|tomorrow|this week|breaking|latest|announced|launches|awarded|winner)\b", re.I)
    if prohibited.search(" ".join((topic, title, search_query))):
        raise PipelineError("AI evergreen concept drifted into time-sensitive news wording.")
    return {
        "story_type": story_type,
        "topic": topic,
        "title": title,
        "description": search_query,
        "evidence_mode": "evergreen_reference",
    }


def select_verified_story_sources(
    plan, research_items, minimum_sources=2, allowed_source_ids=None, as_of=None,
    evidence_mode="news",
):
    """Select only eligible articles from the planner's immutable source group."""
    compact = planner_research_items(research_items)
    allowed_ids = (
        {str(value).strip() for value in allowed_source_ids if str(value).strip()}
        if allowed_source_ids is not None else None
    )
    ranked = []
    for item in compact:
        source_id = str(item.get("source_id") or "").strip()
        if allowed_ids is not None and source_id not in allowed_ids:
            continue
        eligibility = (
            _evergreen_reference_eligibility(item, as_of=as_of)
            if evidence_mode == "evergreen_reference"
            else _story_article_eligibility(item, as_of=as_of)
        )
        eligible, _reason, freshness = eligibility
        supports = (
            source_supports_evergreen_reference(plan, item)
            if evidence_mode == "evergreen_reference"
            else source_supports_story(plan, item)
        )
        if not eligible or not supports:
            continue
        score = source_relevance_score(plan, item)
        ranked.append((
            score,
            freshness.get("freshness_status") == "preferred",
            -float(freshness.get("age_hours") or 0),
            item,
        ))
    ranked.sort(key=lambda pair: (pair[0], pair[1], pair[2]), reverse=True)

    selected = []
    publisher_families = set()
    seen_urls = set()
    for score, _preferred, _age_rank, item in ranked:
        url = str(item.get("url") or "")
        domain = str(item.get("publisher_domain") or urlparse(url).netloc).lower().removeprefix("www.")
        family = publisher_family_domain(domain)
        key = source_key(url)
        if not domain or not family or not key or family in publisher_families or key in seen_urls:
            continue

        duplicate_of = next(
            (
                chosen for chosen in selected
                if source_content_similarity(item, chosen) >= 0.82
            ),
            None,
        )
        if duplicate_of:
            log(
                "Excluded copied/syndicated source content from "
                f"{domain}; it substantially duplicates the article from "
                f"{duplicate_of.get('publisher_domain') or urlparse(duplicate_of.get('url', '')).netloc}."
            )
            continue

        selected.append(item)
        publisher_families.add(family)
        seen_urls.add(key)
        if len(selected) >= 4:
            break

    if len(selected) < minimum_sources:
        available = ", ".join(sorted(publisher_families)) or "none"
        scope_note = " inside the selected story group" if allowed_ids is not None else ""
        window_note = (
            "from independently verified evergreen reference pages"
            if evidence_mode == "evergreen_reference"
            else "inside the seven-day publication window"
        )
        raise PipelineError(
            f"Story quality gate blocked: only {len(selected)} relevant direct publisher source(s){scope_note} "
            f"{window_note}; at least {minimum_sources} independent publishers are required. "
            f"Verified domains: {available}. No visuals were generated."
        )
    if allowed_ids is not None and not {
        str(item.get("source_id") or "") for item in selected
    }.issubset(allowed_ids):
        raise PipelineError("Story quality gate blocked: final citations drifted outside the selected source group.")
    return selected


def prepare_story_with_source_recovery(
    items, recent=None, seo_context=None, max_candidates=2, as_of=None,
    allowed_story_types=None, story_groups=None, evidence_mode="news",
):
    """Select only from fresh article groups not already covered in prior research history."""
    story_groups = list(story_groups) if story_groups is not None else discover_source_first_story_groups(items, as_of=as_of)
    if recent:
        from select_public_queue import _same_story_topic
        kept_groups = []
        for group in story_groups:
            topic_hint = str(group.get("topic_hint") or "").strip()
            if topic_hint and any(_same_story_topic(topic_hint, previous) for previous in recent):
                log("Skipping previously researched story group: " + topic_hint[:180])
                continue
            kept_groups.append(group)
        story_groups = kept_groups
    if not story_groups:
        minimum_sources = minimum_publisher_count_for_evidence_mode(evidence_mode)
        requirement = (
            "one authoritative readable direct reference page"
            if minimum_sources == 1
            else "two independent readable direct publisher articles"
        )
        raise PipelineError(
            "Evidence-first research found no story group with " + requirement
            + ". No topic was selected and no narration or visuals were created."
        )

    excluded_group_ids = []
    failures = []
    candidate_limit = min(max(1, int(max_candidates)), len(story_groups))
    for candidate_number in range(1, candidate_limit + 1):
        selected_group_id = ""
        topic = "unselected source-first candidate"
        try:
            plan = make_plan(
                items,
                recent=list(recent or []) + [entry.split(":", 1)[0] for entry in failures],
                seo_context=seo_context,
                story_groups=story_groups,
                excluded_group_ids=excluded_group_ids,
                allowed_story_types=allowed_story_types,
                evidence_mode=evidence_mode,
            )
            selected_group_id = str((plan.get("source_group") or {}).get("group_id") or "")
            selected_group = next(
                (group for group in story_groups if group.get("group_id") == selected_group_id),
                None,
            )
            if not selected_group:
                raise PipelineError(
                    "Story quality gate blocked: selected plan is not attached to a verified source group."
                )
            topic = str(plan.get("topic") or plan.get("title") or selected_group.get("topic_hint") or "untitled story").strip()
            allowed_types = {str(value).strip() for value in (allowed_story_types or []) if str(value).strip()}
            if allowed_types and str(plan.get("story_type") or "").strip() not in allowed_types:
                raise PipelineError(
                    "Story quality gate blocked: planner returned a story_type outside the scheduled category."
                )
            if recent:
                from select_public_queue import _same_story_topic
                if any(_same_story_topic(topic, previous) for previous in recent):
                    raise PipelineError(
                        "Story quality gate blocked: selected topic matches a previously researched subject."
                    )
            creative_issues = validate_creative_plan(plan)
            if creative_issues and repair_cover_payoff_scene(plan):
                log(
                    "Applied the narrow Scene 3 cover-performance format repair; "
                    "topic, narration, sources and factual evidence were left unchanged."
                )
                creative_issues = validate_creative_plan(plan)
                plan["creative_format_repair"] = {
                    "status": "applied",
                    "rule": "final_scene_cover_performance",
                    "narration_or_evidence_changed": False,
                }
            if creative_issues:
                raise PipelineError(
                    "Story quality gate blocked: approved Violin Prince format check failed: "
                    + " ".join(creative_issues)
                )
            plan["evidence_mode"] = evidence_mode
            plan["content_origin"] = (
                "ai_original_evergreen_explainer"
                if evidence_mode == "evergreen_reference"
                else "source_verified_current_story"
            )
            plan["creative_direction_version"] = CREATIVE_DIRECTION_VERSION
            plan["channel_fit"] = channel_fit_report(plan)

            # Topic-specific search is now corroboration and enrichment. The story
            # already passed the source minimum for its evidence mode before planning.
            if evidence_mode == "evergreen_reference":
                # Evergreen groups already contain two or more independently
                # fetched, article-verified references. Do not repeat a noisy
                # news-search pass for material that has already passed this gate.
                story_items = list(selected_group.get("sources") or [])
            else:
                story_items = research_story_sources(
                    plan,
                    selected_group["sources"],
                    max_phrases=4,
                )
            verified_sources = select_verified_story_sources(
                plan,
                story_items,
                minimum_sources=1 if evidence_mode == "evergreen_reference" else 2,
                allowed_source_ids=selected_group.get("source_ids", []),
                as_of=as_of,
                evidence_mode=evidence_mode,
            )
            try:
                validate_narration_against_sources(
                    plan, verified_sources,
                    allow_single_source=(evidence_mode == "evergreen_reference"),
                )
            except PipelineError as evidence_error:
                sentence_numbers = sorted({
                    int(value) for value in re.findall(
                        r"narration sentence (\d+)", str(evidence_error)
                    )
                    if 2 <= int(value) <= 4
                })
                if not sentence_numbers:
                    raise

                sentence_indices = [number - 1 for number in sentence_numbers]
                log(
                    "Narration evidence check found unsupported sentence(s) "
                    + ", ".join(str(number) for number in sentence_numbers)
                    + "; correcting only those sentences from verified publisher articles."
                )
                try:
                    compose_narration(
                        plan,
                        verified_sources,
                        evidence_sources=verified_sources,
                        force_sentence_indices=sentence_indices,
                    )
                    validate_narration_against_sources(
                        plan, verified_sources,
                        allow_single_source=(evidence_mode == "evergreen_reference"),
                    )
                except PipelineError as repair_error:
                    raise PipelineError(
                        "Story quality gate blocked: narration evidence repair did not pass: "
                        + str(repair_error)
                    ) from repair_error

            validate_and_bind_timeline_sources(plan, verified_sources)
            verified_ids = [str(source.get("source_id") or "") for source in verified_sources]
            if not set(verified_ids).issubset(set(selected_group.get("source_ids", []))):
                raise PipelineError(
                    "Story quality gate blocked: final verified citations do not match the selected source group."
                )
            minimum_publishers = minimum_publisher_count_for_evidence_mode(evidence_mode)
            if len({
                publisher_family_domain(source.get("publisher_domain") or urlparse(source.get("url", "")).netloc)
                for source in verified_sources
            }) < minimum_publishers:
                requirement = (
                    "one authoritative publisher family"
                    if minimum_publishers == 1 else "two independent publisher families"
                )
                raise PipelineError(
                    "Story quality gate blocked: final citations do not retain " + requirement + "."
                )
            plan["source_group"]["verified_source_ids"] = verified_ids
            log(
                "Selected source-first story group " + selected_group_id + " with "
                + str(len(verified_sources)) + (
                    " verified reference page(s)." if evidence_mode == "evergreen_reference"
                    else " independently verified publisher article(s)."
                )
            )
            return plan, story_items, verified_sources
        except PipelineError as exc:
            message = str(exc)
            if not message.startswith("Story quality gate blocked:"):
                raise
            failures.append(topic + ": " + message)
            if selected_group_id:
                excluded_group_ids.append(selected_group_id)
            if candidate_number < candidate_limit and selected_group_id:
                log(
                    f"Source-first story group {candidate_number}/{candidate_limit} failed final claim/date "
                    "verification. Excluding that group and asking the planner to choose another eligible group."
                )
                continue
            details = " | ".join(failures)
            raise PipelineError(
                f"Evidence-first selection checked {candidate_number} eligible story group(s), "
                "but none passed final story verification. " + details
            ) from exc
    raise PipelineError("Evidence-first story selection ended without a verified candidate.")

_MONTHS = {
    name.casefold(): index for index, name in enumerate(
        ("January", "February", "March", "April", "May", "June",
         "July", "August", "September", "October", "November", "December"), start=1
    )
}


def parse_story_date(value):
    """Parse ISO or common English publication/event-date formats to a date."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text_value = str(value or "").strip()
    if not text_value:
        return None
    try:
        return datetime.fromisoformat(text_value.replace("Z", "+00:00")).date()
    except ValueError:
        pass
    patterns = (
        r"\b(?P<month>January|February|March|April|May|June|July|August|September|October|November|December)\s+(?P<day>\d{1,2})(?:st|nd|rd|th)?,?\s+(?P<year>20\d{2})\b",
        r"\b(?P<day>\d{1,2})(?:st|nd|rd|th)?\s+(?P<month>January|February|March|April|May|June|July|August|September|October|November|December)\s+(?P<year>20\d{2})\b",
    )
    for pattern in patterns:
        match = re.search(pattern, text_value, flags=re.IGNORECASE)
        if match:
            try:
                month = _MONTHS[match.group("month").casefold()]
                return date(int(match.group("year")), month, int(match.group("day")))
            except (ValueError, KeyError):
                return None
    return None




def _source_event_date_claims(text_value):
    """Extract explicit month/day/year claims from article prose for timeline cross-checks."""
    claims = []
    months = (
        "Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
        "Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?"
    )
    month_to_number = {
        name[:3].casefold(): index for index, name in enumerate(
            ("January", "February", "March", "April", "May", "June",
             "July", "August", "September", "October", "November", "December"), start=1
        )
    }
    pattern = (
        r"\b(?P<month>" + months + r")\.?\s+(?P<start>\d{1,2})"
        r"(?:st|nd|rd|th)?(?:\s*(?:[-–—]|to)\s*(?P<end>\d{1,2})(?:st|nd|rd|th)?)?"
        r"\s*,?\s+(?P<year>20\d{2})\b"
    )
    for match in re.finditer(pattern, str(text_value or ""), flags=re.IGNORECASE):
        month = month_to_number.get(match.group("month")[:3].casefold())
        if month:
            try:
                start, end = int(match.group("start")), int(match.group("end") or match.group("start"))
                claims.append({
                    "year": int(match.group("year")), "month": month,
                    "start_day": min(start, end), "end_day": max(start, end),
                    "text": match.group(0),
                })
            except ValueError:
                pass
    for match in re.finditer(r"\b(20\d{2})-(\d{2})-(\d{2})\b", str(text_value or "")):
        try:
            year, month, day = map(int, match.groups())
            date(year, month, day)
            claims.append({"year": year, "month": month, "start_day": day, "end_day": day, "text": match.group(0)})
        except ValueError:
            pass
    return claims


def validate_timeline_date_against_sources(event_date, sources, event):
    """Reject a model-generated year that conflicts with the selected articles."""
    parsed = parse_story_date(event_date)
    if parsed is None:
        return
    conflicts = []
    for source in sources:
        for claim in _source_event_date_claims(source.get("evidence_text") or ""):
            if (
                claim["month"] == parsed.month
                and claim["start_day"] <= parsed.day <= claim["end_day"]
                and claim["year"] != parsed.year
            ):
                conflicts.append((str(source.get("source_id") or ""), claim["text"]))
    if conflicts:
        details = "; ".join(f"{claim} in {source_id or 'a selected article'}" for source_id, claim in conflicts[:3])
        raise PipelineError(
            f"Story quality gate blocked: timeline date for '{str(event)[:80]}' conflicts with publisher date evidence: {details}."
        )


def validate_story_dates(plan, as_of=None):
    """Block dated event claims with stale or ambiguous chronology."""
    today = as_of or datetime.now(timezone.utc).date()
    if isinstance(today, datetime):
        today = today.date()
    script = " ".join(
        str(plan.get(key) or "")
        for key in ("title", "topic", "hook", "description", "narration_script")
    )
    patterns = (
        r"\b20\d{2}-\d{2}-\d{2}\b",
        r"\b(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2}(?:st|nd|rd|th)?,?\s+20\d{2}\b",
        r"\b\d{1,2}(?:st|nd|rd|th)?\s+(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+20\d{2}\b",
    )
    issues = []
    checked_dates = []
    for pattern in patterns:
        for match in re.finditer(pattern, script, flags=re.IGNORECASE):
            parsed = parse_story_date(match.group(0))
            if not parsed:
                continue
            checked_dates.append({"text": match.group(0), "date": parsed.isoformat()})
            sentence_start = max(
                script.rfind(".", 0, match.start()),
                script.rfind("!", 0, match.start()),
                script.rfind("?", 0, match.start()),
            ) + 1
            preceding = script[sentence_start:match.start()]
            future_claim = re.search(
                r"\b(?:will|upcoming|next|set\s+to|scheduled\s+to|due\s+to|expected\s+to|"
                r"is\s+going\s+to|are\s+going\s+to|is\s+due\s+to)\b",
                preceding,
                flags=re.IGNORECASE,
            )
            if parsed <= today and future_claim:
                issues.append(
                    f"Past event date {parsed.isoformat()} is described with future wording: "
                    f"{match.group(0)}."
                )

    timeline = plan.get("timeline", [])
    if isinstance(timeline, dict):
        timeline = [timeline]
    timeline = timeline if isinstance(timeline, list) else []
    valid_future_event = False
    for entry in timeline[:20]:
        if isinstance(entry, dict):
            event_date = parse_story_date(entry.get("date") or entry.get("event_date"))
            status = str(entry.get("status") or "unknown").strip().casefold()
            if event_date and event_date > today and status in ("upcoming", "future", "scheduled", "not_yet_occurred"):
                valid_future_event = True

    future_event_claim = re.search(
        r"\b(?:will\s+(?:perform|compete|play|appear|take part|be crowned|be named|be announced|"
        r"take place|be held|debut|release|launch|open)|scheduled\s+to|set\s+to|due\s+to)\b",
        script,
        flags=re.IGNORECASE,
    )
    if future_event_claim and not valid_future_event:
        issues.append("Narration contains future event wording without a verified future-dated timeline entry.")

    for entry in timeline[:20]:
        if not isinstance(entry, dict):
            continue
        event_date = parse_story_date(entry.get("date") or entry.get("event_date"))
        status = str(entry.get("status") or "unknown").strip().casefold()
        event = str(entry.get("event") or entry.get("description") or "event").strip()[:100]
        if status in ("upcoming", "future", "scheduled", "not_yet_occurred"):
            if event_date is None:
                issues.append(f"Timeline marks '{event}' as upcoming but supplies no verifiable date.")
            elif event_date <= today:
                issues.append(
                    f"Timeline marks '{event}' as upcoming even though {event_date.isoformat()} has passed."
                )
        if status in ("completed", "complete", "past", "already_happened"):
            if event_date and event_date > today:
                issues.append(
                    f"Timeline marks '{event}' as completed even though {event_date.isoformat()} is in the future."
                )
        if status == "unknown" and event_date and event_date <= today:
            issues.append(
                f"Timeline event '{event}' has a past date ({event_date.isoformat()}) but its status is unknown."
            )
    return {
        "status": "blocked" if issues else "passed",
        "checked_on": today.isoformat(),
        "dates_found_in_story": checked_dates,
        "issues": issues,
    }


def build_story_quality_report(plan, selected_sources, date_check, as_of=None):
    """Create an auditable source/date report for automated editorial quality gates."""
    domains = sorted({
        str(item.get("publisher_domain") or urlparse(item.get("url", "")).netloc).lower().removeprefix("www.")
        for item in selected_sources
    })
    publisher_families = sorted({
        publisher_family_domain(item.get("publisher_domain") or urlparse(item.get("url", "")).netloc)
        for item in selected_sources
    })
    direct_links = all(
        is_direct_publisher_article(item) and item.get("article_page_verified") is True
        for item in selected_sources
    )
    expected_claim_sentences = max(
        0, len(narration_sentences(plan.get("narration_script", ""))) - 1
    )
    narration_evidence = plan.get("narration_evidence", [])
    narration_evidence_passed = (
        isinstance(narration_evidence, list)
        and len(narration_evidence) == expected_claim_sentences
    )
    freshness_records = [
        {
            "source_id": str(item.get("source_id") or ""),
            "publisher_domain": str(item.get("publisher_domain") or ""),
            **article_freshness(item, as_of=as_of),
        }
        for item in selected_sources
    ]
    evergreen_reference_mode = plan.get("evidence_mode") == "evergreen_reference"
    minimum_publishers = 1 if evergreen_reference_mode else 2
    freshness_passed = (
        len(freshness_records) >= minimum_publishers
        and (
            evergreen_reference_mode
            or all(
                item.get("freshness_status") in ("preferred", "acceptable")
                and item.get("age_hours") is not None
                and item.get("age_hours") <= FRESHNESS_MAX_AGE_HOURS
                for item in freshness_records
            )
        )
    )
    freshness_report = {
        "status": (
            "not_required_for_evergreen_reference"
            if evergreen_reference_mode and freshness_passed
            else "passed" if freshness_passed else "blocked"
        ),
        "as_of_utc": (
            parse_publication_timestamp(as_of)[0].isoformat().replace("+00:00", "Z")
            if parse_publication_timestamp(as_of)[0] else datetime.now(timezone.utc).isoformat()
        ),
        "preferred_hours": None if evergreen_reference_mode else FRESHNESS_PREFERRED_HOURS,
        "maximum_age_hours": None if evergreen_reference_mode else FRESHNESS_MAX_AGE_HOURS,
        "preferred_source_count": sum(1 for item in freshness_records if item.get("freshness_status") == "preferred"),
        "acceptable_older_source_count": sum(1 for item in freshness_records if item.get("freshness_status") == "acceptable"),
        "oldest_verified_source_age_hours": max(
            [float(item.get("age_hours") or 0) for item in freshness_records] or [0]
        ),
        "verified_sources": freshness_records,
        "rule": (
            "Publication age is not a gate for evergreen material; one direct authoritative page and exact "
            "narration evidence are sufficient. A second publisher is welcome but optional."
            if evergreen_reference_mode
            else "Prefer articles published within 50 hours; accept verified article pages up to 168 hours old."
        ),
    }
    passed = (
        len(selected_sources) >= minimum_publishers
        and len(publisher_families) >= minimum_publishers
        and direct_links
        and freshness_passed
        and date_check.get("status") == "passed"
        and narration_evidence_passed
    )
    return {
        "schema_version": 1,
        "status": "passed" if passed else "blocked",
        "narration_evidence_status": "passed" if narration_evidence_passed else "not_checked",
        "narration_claim_sentence_count": len(narration_evidence) if isinstance(narration_evidence, list) else 0,
        "narration_evidence": narration_evidence if isinstance(narration_evidence, list) else [],
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "minimum_independent_publishers": minimum_publishers,
        "verified_source_count": len(selected_sources),
        "publisher_domains": domains,
        "publisher_families": publisher_families,
        "independent_publisher_count": len(publisher_families),
        "freshness": freshness_report,
        "timeline_event_count": len(plan.get("timeline_evidence", [])),
        "timeline_events_have_verified_sources": (
            len(plan.get("timeline_evidence", [])) ==
            sum(1 for item in (plan.get("timeline", []) or [])
                if isinstance(item, dict) and (
                    item.get("event") or item.get("description") or item.get("date") or item.get("event_date")
                ))
        ),
        "direct_publisher_article_links": direct_links,
        "date_check": date_check,
        "human_review_required": True,
        "human_review_status": "awaiting_approval",
    }


def require_approved_text_provider():
    """Require the isolated Copilot text planner before any live story is commissioned."""
    if not os.environ.get("COPILOT_GITHUB_TOKEN", "").strip():
        raise PipelineError(
            "Live research planning is blocked: configure COPILOT_GITHUB_TOKEN as a repository Actions secret."
        )
    if not shutil.which("copilot"):
        raise PipelineError(
            "Live research planning is blocked: GitHub Copilot CLI is not installed in this runner."
        )




ILLUSTRATION_APPROVAL_FILE = Path(__file__).with_name("illustration-approval.json")
_ILLUSTRATION_APPROVAL_EVIDENCE = {
    "workflow_status": "success",
    "all_six_modes_passed": True,
    "story_profile_scenes_passed": True,
    "network_calls": False,
    "output_width": 1024,
    "output_height": 1792,
    "output_format": "JPEG",
}


def require_approved_illustration_provider(approval_file=None):
    """Allow the tested local illustrator only within its explicitly approved scope."""
    approval_path = Path(approval_file) if approval_file is not None else ILLUSTRATION_APPROVAL_FILE
    try:
        approval = json.loads(approval_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise PipelineError(
            "Illustrations are locked: the local vector-provider approval record is missing or invalid."
        ) from exc

    if not isinstance(approval, dict):
        raise PipelineError("Illustrations are locked: provider approval must be a JSON object.")

    try:
        from local_vector_illustrator import RENDERER_VERSION, MODES
    except ImportError as exc:
        raise PipelineError("Illustrations are locked: the approved local vector renderer is unavailable.") from exc

    evidence = approval.get("test_evidence")
    required_modes = sorted(MODES)
    public_approval = approval.get("creator_publication_approval")
    preview_scope_valid = (
        approval.get("status") == "approved_for_preview"
        and approval.get("scope") == "preview_video_only"
        and approval.get("publishing_enabled") is False
    )
    public_scope_valid = (
        approval.get("status") == "approved_for_publication"
        and approval.get("scope") == "public_youtube"
        and approval.get("publishing_enabled") is True
        and isinstance(public_approval, dict)
        and public_approval.get("approved") is True
        and public_approval.get("platform") == "youtube"
        and public_approval.get("privacy_status") == "public"
        and public_approval.get("no_private_preview_required") is True
        and str(public_approval.get("approval_statement") or "").strip()
    )
    if (
        approval.get("schema_version") != 1
        or approval.get("provider") != "local_vector"
        or approval.get("renderer_version") != RENDERER_VERSION
        or not (preview_scope_valid or public_scope_valid)
        or not isinstance(evidence, dict)
        or isinstance(evidence.get("workflow_run_id"), bool)
        or not isinstance(evidence.get("workflow_run_id"), int)
        or evidence.get("workflow_run_id", 0) <= 0
        or any(evidence.get(key) != value for key, value in _ILLUSTRATION_APPROVAL_EVIDENCE.items())
        or evidence.get("modes") != required_modes
    ):
        raise PipelineError(
            "Illustrations are locked: tested renderer evidence or explicit creator scope approval is invalid."
        )


def ai(model, payload, timeout=None):
    """Use the explicitly selected text provider; image generation stays separately gated."""
    if "image" in str(model).lower() or "illustration" in str(model).lower():
        raise PipelineError(
            "Remote image generation is disabled; approved scene plates must use the local vector illustrator."
        )

    selected_provider = os.environ.get("AUTOPILOT_TEXT_PROVIDER", "copilot").strip().casefold()
    if selected_provider == "freellmapi":
        try:
            from freellmapi_director_provider import (
                FreeLLMAPIError,
                generate_text_completion,
            )
            if timeout is None:
                response = generate_text_completion(payload)
            else:
                response = generate_text_completion(payload, timeout_seconds=int(timeout))
        except (FreeLLMAPIError, TypeError, ValueError) as exc:
            raise PipelineError("FreeLLMAPI text planning failed: " + str(exc)[:1000]) from exc
        return {"response": response}

    if selected_provider != "copilot":
        raise PipelineError("Unsupported text-planning provider: " + selected_provider)

    require_approved_text_provider()
    try:
        from copilot_text_provider import (
            CopilotTextProviderError,
            generate_text_completion,
        )
        if timeout is None:
            response = generate_text_completion(payload)
        else:
            response = generate_text_completion(payload, timeout_seconds=int(timeout))
    except (CopilotTextProviderError, TypeError, ValueError) as exc:
        raise PipelineError("Isolated Copilot text planning failed: " + str(exc)[:1000]) from exc
    return {"response": response}


def all_researched_topics():
    """Return topics reserved by ready plans or actual public-upload records."""
    repository_root = Path(__file__).resolve().parents[2]
    topics: list[str] = []
    seen: set[str] = set()

    def add(value: object) -> None:
        text_value = re.sub(r"\s+", " ", str(value or "")).strip()
        key = re.sub(r"[^a-z0-9]+", " ", text_value.casefold()).strip()
        if text_value and key and key not in seen:
            seen.add(key)
            topics.append(text_value[:240])

    batch_root = repository_root / ".autopilot" / "daily-batches"
    for batch_path in sorted(batch_root.glob("????-??-??.json")) if batch_root.is_dir() else []:
        try:
            payload = json.loads(batch_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        for plan in payload.get("plans", []) if isinstance(payload, dict) else []:
            if not isinstance(plan, dict):
                continue
            if str(plan.get("slot_status") or "ready").strip().casefold() not in {"ready", "published"}:
                continue
            add(plan.get("topic"))
            add(plan.get("core_claim"))

    research_root = repository_root / ".autopilot" / "research-history"
    for research_path in sorted(research_root.glob("*.json")) if research_root.is_dir() else []:
        try:
            history = json.loads(research_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise PipelineError(
                "Research history is unreadable; refusing to risk repeating an old topic: "
                + str(research_path.relative_to(repository_root))
            ) from exc
        if not isinstance(history, dict):
            raise PipelineError(
                "Research history is not a JSON object; refusing to risk repeating an old topic: "
                + str(research_path.relative_to(repository_root))
            )
        ready_group_ids = {
            str(slot.get("source_group_id") or "").strip()
            for slot in history.get("slots", [])
            if isinstance(slot, dict)
            and str(slot.get("status") or "").strip().casefold() in {"ready", "published"}
            and str(slot.get("source_group_id") or "").strip()
        }
        groups = history.get("story_groups", [])
        for group in groups if isinstance(groups, list) else []:
            if not isinstance(group, dict):
                continue
            if str(group.get("group_id") or "").strip() not in ready_group_ids:
                continue
            add(group.get("topic_hint"))
            sources = group.get("sources", [])
            for source in sources if isinstance(sources, list) else []:
                if isinstance(source, dict):
                    add(source.get("title"))

        # research_items are discovery leads, not selected or published stories.
        # They remain in the audit history but must not suppress future planning.

    for directory_name in ("public-youtube-attempts", "public-youtube-receipts"):
        directory = repository_root / ".autopilot" / directory_name
        for record_path in sorted(directory.glob("*.json")) if directory.is_dir() else []:
            try:
                record = json.loads(record_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise PipelineError(
                    "Public upload history is unreadable; refusing to select potentially duplicated content: "
                    + str(record_path.relative_to(repository_root))
                ) from exc
            if isinstance(record, dict):
                add(record.get("topic"))
                add(record.get("title"))
            else:
                raise PipelineError(
                    "Public upload history record is malformed: "
                    + str(record_path.relative_to(repository_root))
                )

    return topics


def recent_topics():
    """Return a bounded prompt history; the builder separately checks the full archive."""
    return all_researched_topics()[-100:]


def parse_planner_result(result):
    """Parse a text-model response into one complete creative-plan object."""
    candidate = result.get("response", "")
    if isinstance(candidate, dict):
        plan = candidate
        raw = json.dumps(candidate, ensure_ascii=False)
    else:
        if isinstance(candidate, list):
            raw = "\n".join(
                str(part.get("text", "")) for part in candidate
                if isinstance(part, dict) and part.get("type") == "text"
            ).strip()
        else:
            raw = str(candidate or "").strip()

        if not raw and isinstance(result.get("choices"), list) and result["choices"]:
            message = result["choices"][0].get("message", {})
            content = message.get("content", "") if isinstance(message, dict) else ""
            if isinstance(content, list):
                raw = "\n".join(
                    str(part.get("text", "")) for part in content
                    if isinstance(part, dict) and part.get("type") == "text"
                ).strip()
            else:
                raw = str(content or "").strip()

        cleaned = raw.strip()
        if cleaned.casefold() == "skip":
            return {
                "skip": True,
                "reason": "The editorial planner explicitly declined the available evidence.",
            }
        fence = chr(96) * 3
        if cleaned.startswith(fence):
            cleaned = cleaned.split("\n", 1)[-1]
            if cleaned.rstrip().endswith(fence):
                cleaned = cleaned.rstrip()[:-3].strip()
        start = cleaned.find("{")
        if start < 0:
            preview = re.sub(r"\s+", " ", raw[:240])
            raise PipelineError("Planner did not return JSON. Response preview: " + (preview or "[empty response]"))
        try:
            plan, _ = json.JSONDecoder().raw_decode(cleaned[start:])
        except json.JSONDecodeError as exc:
            preview = re.sub(r"\s+", " ", raw[:240])
            raise PipelineError("Planner JSON was invalid: " + str(exc) + ". Response preview: " + preview) from exc

    if not isinstance(plan, dict):
        raise PipelineError("Planner response JSON must be an object.")
    return plan


def narration_sentences(script):
    """Split a short spoken script into sentence strings while retaining punctuation."""
    value = str(script or "").strip()
    if not value:
        return []
    return [part.strip() for part in re.split(r"(?<=[.!?])\s+", value) if part.strip()]


def narration_word_count(value):
    """Count spoken word tokens consistently for the full script and each sentence."""
    return len(re.findall(r"\b[\w’'-]+\b", str(value or "")))


def narration_validation_error(script):
    """Validate the exact four-sentence narration contract used by private Qwen3."""
    text_value = re.sub(r"\s+", " ", str(script or "")).strip()
    total_words = narration_word_count(text_value)
    if total_words != NARRATION_MIN_WORDS:
        return (
            f"it has {total_words} spoken words; exactly {NARRATION_MIN_WORDS} "
            "are required by the private Qwen3 voice contract"
        )

    sentences = narration_sentences(text_value)
    if len(sentences) != 4:
        return f"it has {len(sentences)} sentences; exactly four are required by the private Qwen3 voice contract"

    counts = [narration_word_count(sentence) for sentence in sentences]
    if not 5 <= counts[0] <= 8:
        return f"the opening hook has {counts[0]} words; 5–8 are required by the private Qwen3 voice contract"

    for index, (sentence, count) in enumerate(zip(sentences, counts), start=1):
        if index > 1 and not 5 <= count <= 12:
            return f"body sentence {index} has {count} words; 5–12 are required by the private Qwen3 voice contract"
        if not sentence.endswith((".", "!", "?")):
            return f"sentence {index} is missing closing punctuation"
        if not sentence.endswith("?"):
            ending = re.search(
                r"\b(?:a|an|the|and|or|but|to|of|for|from|in|into|on|at|by|with|about|"
                r"as|than|that|which|who|because|while|when|where|if|is|are|was|were)\s*[.!]$",
                sentence,
                flags=re.IGNORECASE,
            )
            if ending:
                return (
                    f"sentence {index} appears incomplete; it ends with the dangling word "
                    f"'{ending.group(0).strip().rstrip('.!')}'"
                )

    return ""

def _plan_sentence_fields(plan):
    """Read the new four-field plan format, with a safe legacy-script fallback."""
    raw = plan.get("narration_sentences")
    if isinstance(raw, dict):
        values = [raw.get("sentence_" + str(index), "") for index in range(1, 5)]
    elif isinstance(raw, list):
        values = raw
    else:
        values = narration_sentences(plan.get("narration_script", ""))
    values = [re.sub(r"\s+", " ", str(value or "")).strip() for value in values]
    if len(values) > 4:
        values = values[:3] + [" ".join(values[3:])]
    values.extend([""] * (4 - len(values)))
    return values


def compose_narration(
    plan,
    research_items,
    evidence_sources=None,
    force_sentence_indices=None,
):
    """Use one plain-text rewrite instead of rigid per-word structured repair loops."""
    sentences = _plan_sentence_fields(plan)
    original_script = " ".join(value for value in sentences if value).strip()
    issue = narration_validation_error(original_script)
    forced_indices = sorted({
        int(index) for index in (force_sentence_indices or [])
        if 0 <= int(index) < 4
    })
    plan["narration_sentences"] = sentences

    if not issue and not forced_indices:
        plan["narration_script"] = original_script
        return original_script

    repair_sources = (
        list(evidence_sources)
        if evidence_sources is not None
        else resolve_plan_sources(plan, research_items)
    )
    repair_evidence = [
        {
            "title": str(item.get("title") or "")[:180],
            "publisher": str(item.get("publisher_name") or item.get("publisher_domain") or "")[:100],
            "evidence": str(item.get("evidence_text") or item.get("summary") or "")[:900],
        }
        for item in repair_sources[:4]
        if isinstance(item, dict)
    ]
    if not repair_evidence:
        repair_evidence = [
            {
                "title": str(item.get("title") or "")[:180],
                "publisher": str(item.get("publisher_name") or item.get("publisher_domain") or "")[:100],
                "evidence": str(item.get("evidence_text") or item.get("summary") or "")[:900],
            }
            for item in research_items[:4]
            if isinstance(item, dict)
        ]

    prompt = (
        "You are the concise narration editor for Violin Prince. Rewrite the supplied short-video narration "
        "as exactly four natural spoken sentences: a curiosity hook, context, one memorable supported detail, "
        "and a clear factual payoff. Use exactly 35 spoken words. Use exact sentence word budgets of 7, 9, 10 and 9 words. "
        "Count spoken words with the same Unicode token rule as the voice validator: each match of [\\w’'-]+ counts as one word. "
        "Apostrophes and ASCII hyphens stay inside a token; en dashes and em dashes split tokens even without surrounding spaces. "
        "Avoid en dashes and em dashes. Count each sentence separately and verify 7/9/10/9 and 35 total; do not print counts. "
        "Keep sentences easy to say aloud. Use only "
        "facts explicitly supported by the supplied publisher evidence. Do not invent measurements, dates, "
        "quotes, names, outcomes or explanations. "
        "Do not add filler to reach a word count. Preserve the single subject and chronology. "
        "Return one JSON object with narration_script (string) and narration_sentences (array of four strings). "
        "No Markdown or explanation."
    )
    if forced_indices:
        prompt += (
            " This is also an evidence-grounding correction. Rebuild the narration from the supplied verified "
            "publisher evidence; do not preserve an unsupported factual claim merely because it appears in the "
            "previous script."
        )

    payload = {
        "messages": [
            {"role": "system", "content": prompt},
            {
                "role": "user",
                "content": (
                    "Story topic: " + str(plan.get("topic") or plan.get("title") or "")[:300]
                    + "\nStory title: " + str(plan.get("title") or "")[:220]
                    + "\nCore claim: " + str(plan.get("core_claim") or "")[:500]
                    + "\nCurrent narration: " + (original_script or "[none]")
                    + "\nInitial validation issue: " + (issue or "verified evidence requested a targeted rewrite")
                    + "\nRequested correction sentence numbers: "
                    + json.dumps([index + 1 for index in forced_indices])
                    + "\nVerified publisher evidence: "
                    + json.dumps(repair_evidence, ensure_ascii=False)
                ),
            },
        ],
        "chat_template_kwargs": {"enable_thinking": False, "clear_thinking": True},
        "max_completion_tokens": 700,
        "temperature": 0.25,
    }

    WORK.mkdir(parents=True, exist_ok=True)
    debug_path = WORK / "creative_plan_debug.json"
    debug_record = {
        "stage": "narration_composer",
        "status": "in_progress",
        "initial_script": original_script,
        "initial_validation_issue": issue,
        "correction_sentence_numbers": [index + 1 for index in forced_indices],
        "verified_evidence_count": len(repair_evidence),
    }
    debug_path.write_text(json.dumps(debug_record, ensure_ascii=False, indent=2), encoding="utf-8")

    try:
        response = ai("text-generation", payload)
        corrected = parse_planner_result(response)
    except Exception as exc:
        debug_record["status"] = "failed"
        debug_record["error"] = str(exc)[:700]
        debug_path.write_text(json.dumps(debug_record, ensure_ascii=False, indent=2), encoding="utf-8")
        raise PipelineError("Narration single-pass rewrite failed: " + str(exc)[:500]) from exc

    returned_sentences = corrected.get("narration_sentences")
    if isinstance(returned_sentences, list):
        final_sentences = [
            re.sub(r"\s+", " ", str(value or "")).strip()
            for value in returned_sentences
        ]
    else:
        final_sentences = narration_sentences(corrected.get("narration_script") or "")

    if len(final_sentences) != 4 or any(not value for value in final_sentences):
        debug_record["status"] = "failed"
        debug_record["error"] = "The rewrite did not return four non-empty narration sentences."
        debug_path.write_text(json.dumps(debug_record, ensure_ascii=False, indent=2), encoding="utf-8")
        raise PipelineError(debug_record["error"])

    final_script = " ".join(final_sentences).strip()
    final_issue = narration_validation_error(final_script)
    if final_issue:
        # Anonymous text models sometimes miss the exact word budget by a few
        # tokens even when the first rewrite prompt gives explicit sentence
        # counts. Allow one bounded, evidence-grounded count correction rather
        # than blocking the entire story after a single formatting miss.
        retry_payload = {
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "You are a precise spoken-narration line editor for Violin Prince. "
                        "Correct the supplied four-sentence narration to exactly 35 spoken words, "
                        "using sentence counts of exactly 7, 9, 10 and 9 words. Count spoken words with the same Unicode token rule as the voice validator: "
                        "each match of [\\w’'-]+ counts as one word. Apostrophes and ASCII hyphens stay inside a token; "
                        "en dashes and em dashes split tokens even without surrounding spaces. Avoid en dashes and em dashes. "
                        "Preserve the same factual meaning, subject, "
                        "chronology and supported claims. Use only facts in the verified publisher "
                        "evidence. Do not add facts, measurements, names, dates, examples or claims. "
                        "Do not pad with filler. Shorten redundant phrasing or clarify only what the "
                        "evidence already states. Return JSON only with narration_script and "
                        "narration_sentences, an array containing exactly four sentences. "
                        "Before returning, count each sentence and verify 7/9/10/9 and 35 total words."
                    ),
                },
                {
                    "role": "user",
                    "content": (
                        "Story topic: " + str(plan.get("topic") or plan.get("title") or "")[:300]
                        + "\nStory title: " + str(plan.get("title") or "")[:220]
                        + "\nCore claim: " + str(plan.get("core_claim") or "")[:500]
                        + "\nNarration that needs exact-count correction: " + final_script
                        + "\nValidation issue: " + final_issue
                        + "\nVerified publisher evidence: "
                        + json.dumps(repair_evidence, ensure_ascii=False)
                    ),
                },
            ],
            "chat_template_kwargs": {"enable_thinking": False, "clear_thinking": True},
            "max_completion_tokens": 500,
            "temperature": 0.1,
        }
        debug_record["format_retry_attempted"] = True
        debug_record["format_retry_initial_issue"] = final_issue
        debug_path.write_text(json.dumps(debug_record, ensure_ascii=False, indent=2), encoding="utf-8")
        try:
            retry_response = ai("text-generation", retry_payload)
            retry_corrected = parse_planner_result(retry_response)
        except Exception as exc:
            debug_record.update({
                "status": "failed",
                "format_retry_error": str(exc)[:700],
            })
            debug_path.write_text(json.dumps(debug_record, ensure_ascii=False, indent=2), encoding="utf-8")
            raise PipelineError("Narration exact-count retry failed: " + str(exc)[:500]) from exc

        retry_sentences = retry_corrected.get("narration_sentences")
        if isinstance(retry_sentences, list):
            retry_sentences = [
                re.sub(r"\s+", " ", str(value or "")).strip()
                for value in retry_sentences
            ]
        else:
            retry_sentences = narration_sentences(retry_corrected.get("narration_script") or "")
        if len(retry_sentences) != 4 or any(not value for value in retry_sentences):
            debug_record.update({
                "status": "failed",
                "format_retry_error": "The exact-count retry did not return four non-empty sentences.",
            })
            debug_path.write_text(json.dumps(debug_record, ensure_ascii=False, indent=2), encoding="utf-8")
            raise PipelineError(debug_record["format_retry_error"])

        final_sentences = retry_sentences
        final_script = " ".join(final_sentences).strip()
        final_issue = narration_validation_error(final_script)
        if final_issue:
            observed_counts = [narration_word_count(value) for value in final_sentences]
            target_counts = [7, 9, 10, 9]
            count_diagnostics = [
                f"Sentence {index}: currently {observed}; target {target}; "
                f"{'add' if target > observed else 'remove' if target < observed else 'no change'} "
                f"{abs(target - observed)} word(s)."
                for index, (observed, target) in enumerate(
                    zip(observed_counts, target_counts), start=1
                )
            ]
            debug_record.update({
                "final_count_retry_attempted": True,
                "format_retry_sentence_word_counts": observed_counts,
                "final_count_retry_targets": target_counts,
            })
            debug_path.write_text(
                json.dumps(debug_record, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )

            count_retry_payload = {
                "messages": [
                    {
                        "role": "system",
                        "content": (
                            "You are making one final, minimal word-count correction to an already "
                            "fact-checked four-sentence music narration. Preserve its factual meaning, "
                            "chronology, subject, and all supported claims. Do not introduce a new fact, "
                            "measurement, date, name, example, comparison, or interpretation. Make the "
                            "smallest natural edits needed to meet exactly 7, 9, 10 and 9 spoken words "
                            "in sentences one through four (35 words total). Count spoken words using "
                            "the same Unicode word-token rule as the voice validator. Apostrophes and "
                            "ASCII hyphens stay inside a token. Return JSON only with narration_sentences "
                            "as an array of exactly four complete spoken sentences. Count each sentence "
                            "again before responding."
                        ),
                    },
                    {
                        "role": "user",
                        "content": (
                            "Current verified narration:\n" + final_script
                            + "\nCurrent validation issue: " + final_issue
                            + "\nSentence word counts and required correction:\n"
                            + "\n".join(count_diagnostics)
                            + "\nRequired sentence counts: [7, 9, 10, 9]."
                            + "\nVerified publisher evidence (do not go beyond it): "
                            + json.dumps(repair_evidence, ensure_ascii=False)
                        ),
                    },
                ],
                "chat_template_kwargs": {"enable_thinking": False, "clear_thinking": True},
                "max_completion_tokens": 500,
                "temperature": 0.05,
            }
            try:
                count_retry_response = ai("text-generation", count_retry_payload)
                count_retry_corrected = parse_planner_result(count_retry_response)
            except Exception as exc:
                debug_record.update({
                    "status": "failed",
                    "final_count_retry_error": str(exc)[:700],
                })
                debug_path.write_text(
                    json.dumps(debug_record, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
                raise PipelineError(
                    "Narration final word-count correction failed: " + str(exc)[:500]
                ) from exc

            count_retry_sentences = count_retry_corrected.get("narration_sentences")
            if isinstance(count_retry_sentences, list):
                count_retry_sentences = [
                    re.sub(r"\s+", " ", str(value or "")).strip()
                    for value in count_retry_sentences
                ]
            else:
                count_retry_sentences = narration_sentences(
                    count_retry_corrected.get("narration_script") or ""
                )
            if len(count_retry_sentences) != 4 or any(not value for value in count_retry_sentences):
                count_retry_error = (
                    "The final word-count correction did not return four non-empty sentences."
                )
                debug_record.update({
                    "status": "failed",
                    "final_count_retry_error": count_retry_error,
                })
                debug_path.write_text(
                    json.dumps(debug_record, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
                raise PipelineError(count_retry_error)

            final_sentences = count_retry_sentences
            final_script = " ".join(final_sentences).strip()
            final_issue = narration_validation_error(final_script)
            if final_issue:
                final_counts = [
                    narration_word_count(value) for value in final_sentences
                ]
                target_counts = [7, 9, 10, 9]
                array_fields = [
                    "sentence_" + str(index) + "_words"
                    for index in range(1, 5)
                ]
                array_properties = {
                    field: {
                        "type": "array",
                        "items": {
                            "type": "string",
                            "pattern": r"^[\w’'-]+[,.!?;:]?$",
                        },
                        "minItems": count,
                        "maxItems": count,
                    }
                    for field, count in zip(array_fields, target_counts)
                }
                word_array_schema = {
                    "type": "object",
                    "properties": array_properties,
                    "required": array_fields,
                    "additionalProperties": False,
                }
                debug_record.update({
                    "status": "in_progress",
                    "final_script": final_script,
                    "final_validation_issue": final_issue,
                    "final_count_retry_sentence_word_counts": final_counts,
                    "structured_word_array_repair_attempted": True,
                    "structured_word_array_targets": target_counts,
                })
                debug_path.write_text(
                    json.dumps(debug_record, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )

                word_array_payload = {
                    "messages": [
                        {
                            "role": "system",
                            "content": (
                                "You are a precise spoken-narration editor. Make the smallest natural "
                                "word-level corrections to this verified four-sentence music narration. "
                                "Preserve its factual meaning, chronology, subject, and supported claims. "
                                "Do not add facts, measurements, dates, names, examples, or comparisons. "
                                "Return exactly four arrays of individual spoken word tokens. The required "
                                "array lengths are 7, 9, 10 and 9 tokens respectively. Every array item "
                                "must contain exactly one spoken token; keep apostrophes and ASCII hyphens "
                                "inside a token. Put the original sentence's comma or other punctuation "
                                "on the appropriate token and ensure each sentence's final token ends "
                                "with its correct sentence punctuation. Never pad with filler."
                            ),
                        },
                        {
                            "role": "user",
                            "content": (
                                "Correct this narration while staying strictly within the verified evidence.\n"
                                + final_script
                                + "\nCurrent sentence counts: "
                                + json.dumps(final_counts)
                                + "\nRequired sentence counts: [7, 9, 10, 9].\n"
                                + "Current validation issue: " + final_issue + "\n"
                                + "Verified publisher evidence: "
                                + json.dumps(repair_evidence, ensure_ascii=False)
                            ),
                        },
                    ],
                    "tools": [{
                        "type": "function",
                        "function": {
                            "name": "submit_narration_word_arrays",
                            "description": (
                                "Return four exact-length arrays of individual spoken word tokens, "
                                "preserving the verified narration meaning and sentence punctuation."
                            ),
                            "parameters": word_array_schema,
                        },
                    }],
                    "tool_choice": {
                        "type": "function",
                        "function": {"name": "submit_narration_word_arrays"},
                    },
                    "max_completion_tokens": 650,
                    "temperature": 0.05,
                }
                def validate_word_array_result(word_array_result):
                    if not isinstance(word_array_result, dict):
                        return [], "the structured correction did not return a JSON object"
                    corrected = []
                    errors = []
                    for index, (field, expected_count) in enumerate(
                        zip(array_fields, target_counts), start=1
                    ):
                        tokens = word_array_result.get(field)
                        if not isinstance(tokens, list) or len(tokens) != expected_count:
                            errors.append(
                                f"sentence {index} returned "
                                + (str(len(tokens)) if isinstance(tokens, list) else "no")
                                + f" word tokens; exactly {expected_count} are required"
                            )
                            continue
                        normalized_tokens = []
                        for token in tokens:
                            token_text = str(token or "").strip()
                            if (
                                not token_text
                                or re.search(r"\s", token_text)
                                or narration_word_count(token_text) != 1
                                or not re.fullmatch(r"[\w’'-]+[,.!?;:]?", token_text)
                            ):
                                errors.append(
                                    f"sentence {index} contains a token that is not exactly one spoken word"
                                )
                                break
                            normalized_tokens.append(token_text)
                        if len(normalized_tokens) != expected_count:
                            continue
                        sentence = " ".join(normalized_tokens)
                        if not sentence.endswith((".", "!", "?")):
                            errors.append(
                                f"sentence {index} is missing final sentence punctuation"
                            )
                        corrected.append(sentence)
                    if errors or len(corrected) != 4:
                        return [], "; ".join(errors) or (
                            "the structured correction did not return four valid word arrays"
                        )
                    script = " ".join(corrected).strip()
                    issue = narration_validation_error(script)
                    if issue:
                        return [], issue
                    return corrected, ""

                word_array_attempts = []
                corrected_sentences = []
                corrected_issue = ""
                word_array_result = None
                for word_array_attempt in range(1, 4):
                    attempt_payload = json.loads(
                        json.dumps(word_array_payload, ensure_ascii=False)
                    )
                    if word_array_attempt > 1:
                        previous = word_array_attempts[-1]
                        attempt_payload["messages"][1]["content"] += (
                            "CORRECTION RETRY "
                            + str(word_array_attempt)
                            + "/3. Your previous structured response failed local validation. "
                            + "Do not repeat it. Previous returned array lengths were "
                            + json.dumps(previous["array_lengths"])
                            + ". Exact validation errors: "
                            + previous["error"]
                            + ". Return all four arrays again, with exactly [7, 9, 10, 9] "
                            "single-word tokens. Check the number of entries in each array "
                            "before responding. Preserve meaning and do not insert filler. "
                            "This is a correction of your prior output, not a request to change "
                            "the topic or add new facts."
                        )
                    try:
                        word_array_response = ai("text-generation", attempt_payload)
                        word_array_result = parse_planner_result(word_array_response)
                    except Exception as exc:
                        attempt_error = str(exc)[:500]
                        word_array_attempts.append({
                            "attempt": word_array_attempt,
                            "array_lengths": [None, None, None, None],
                            "error": attempt_error,
                        })
                        corrected_issue = attempt_error
                    else:
                        corrected_sentences, corrected_issue = validate_word_array_result(
                            word_array_result
                        )
                        array_lengths = [
                            len(word_array_result.get(field))
                            if isinstance(word_array_result.get(field), list)
                            else None
                            for field in array_fields
                        ]
                        word_array_attempts.append({
                            "attempt": word_array_attempt,
                            "array_lengths": array_lengths,
                            "error": corrected_issue,
                        })
                    debug_record.update({
                        "status": "in_progress",
                        "structured_word_array_attempts": word_array_attempts,
                    })
                    debug_path.write_text(
                        json.dumps(debug_record, ensure_ascii=False, indent=2),
                        encoding="utf-8",
                    )
                    if not corrected_issue:
                        break

                if corrected_issue:
                    debug_record.update({
                        "status": "failed",
                        "final_script": final_script,
                        "final_validation_issue": corrected_issue,
                        "structured_word_array_attempts": word_array_attempts,
                    })
                    debug_path.write_text(
                        json.dumps(debug_record, ensure_ascii=False, indent=2),
                        encoding="utf-8",
                    )
                    raise PipelineError(
                        "Narration structured word-array correction did not pass validation "
                        "after three attempts: " + corrected_issue
                    )
                final_sentences = corrected_sentences
                final_script = " ".join(final_sentences).strip()
                final_issue = ""
                debug_record.update({
                    "structured_word_array_repair_passed": True,
                    "structured_word_array_attempts": word_array_attempts,
                    "structured_sentence_word_counts": [
                        narration_word_count(value) for value in final_sentences
                    ],
                })
                debug_path.write_text(
                    json.dumps(debug_record, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
    plan["narration_sentences"] = final_sentences
    plan["narration_script"] = final_script
    debug_record.update({
        "status": "repaired",
        "final_script": final_script,
        "word_count": narration_word_count(final_script),
        "sentence_word_counts": [narration_word_count(value) for value in final_sentences],
    })
    debug_path.write_text(json.dumps(debug_record, ensure_ascii=False, indent=2), encoding="utf-8")
    log(
        "Narration passed the bounded correction and exact voice-contract check ("
        + str(narration_word_count(final_script))
        + " words; up to three model correction passes)."
    )
    return final_script

def recent_seo_learning():
    """Decrypt the latest GitHub-native SEO snapshot without contacting external services."""
    report_path = os.environ.get("SEO_LEARNING_REPORT_PATH", "").strip()
    encryption_key = os.environ.get("YOUTUBE_STATE_ENCRYPTION_KEY", "").strip()
    if not report_path:
        log("SEO learning snapshot path is not configured; using the balanced language mix.")
        return None
    if not encryption_key:
        log("SEO learning key is not configured; using the balanced language mix.")
        return None
    try:
        learning = load_learning_signals(report_path, encryption_key)
        if not isinstance(learning, dict):
            log("No completed SEO learning snapshot exists yet; using the balanced language mix.")
            return None
        log(
            "Loaded encrypted SEO learning snapshot from " +
            str(learning.get("captured_at") or "an undated report") +
            "; only bounded SEO signals will be passed into Discover."
        )
        return learning
    except Exception as exc:
        log("SEO learning snapshot could not be decrypted; using the balanced language mix: " + str(exc)[:180])
        return None


def recent_youtube_access_token():
    """Refresh one read-only Discover token per Prepare run; never log or persist it."""
    required = ("YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET", "YOUTUBE_REFRESH_TOKEN")
    if not all(os.environ.get(name) for name in required):
        return None
    try:
        response = http.post(
            "https://oauth2.googleapis.com/token",
            data={
                "client_id": os.environ["YOUTUBE_CLIENT_ID"],
                "client_secret": os.environ["YOUTUBE_CLIENT_SECRET"],
                "refresh_token": os.environ["YOUTUBE_REFRESH_TOKEN"],
                "grant_type": "refresh_token",
            },
            timeout=30,
        )
        response.raise_for_status()
        token = response.json().get("access_token")
        return str(token).strip() if token else None
    except Exception as exc:
        log("YouTube OAuth token refresh unavailable for Discover: " + str(exc)[:180])
        return None


def compact_seo_discovery(discovery):
    """Give the planner a compact audience-interest summary, not a raw API dump."""
    discovery = discovery if isinstance(discovery, dict) else {}
    return {
        "status": discovery.get("status", "unavailable"),
        "region_code": discovery.get("region_code", "IN"),
        "queries_sampled": discovery.get("queries_sampled", 0),
        "search_volume": None,
        "search_volume_note": discovery.get("search_volume_note", ""),
        "opportunities": [
            {
                "language": item.get("language"),
                "language_name": item.get("language_name"),
                "query": item.get("query"),
                "results_returned": item.get("results_returned"),
                "median_views_per_day_observed": item.get("median_views_per_day_observed"),
                "recent_upload_share_30d": item.get("recent_upload_share_30d"),
                "opportunity_score": item.get("opportunity_score"),
                "top_result_titles": [
                    result.get("title", "") for result in item.get("top_results", [])[:2]
                ],
            }
            for item in discovery.get("recommended_opportunities", [])[:6]
        ],
        "learned_language_signals_used": discovery.get("learned_language_signals_used", []),
        # Actual owner search phrases are used in the in-memory planner context only;
        # they are deliberately not copied into the prepared artifact.
        "learned_search_term_signal_count": len(discovery.get("learned_search_terms_used", [])),
    }


def minimum_publisher_count_for_evidence_mode(evidence_mode):
    """Current news needs independent corroboration; evergreen lessons need one authority."""
    return 1 if str(evidence_mode or "news").strip().casefold() == "evergreen_reference" else 2


def _resolve_selected_story_group_id(plan, groups_by_id, minimum_sources=2):
    """Resolve a group when citations meet the evidence mode's source minimum."""
    explicit_group_id = str(plan.get("story_group_id") or "").strip()
    if explicit_group_id:
        return explicit_group_id

    references = plan.get("sources") or []
    if isinstance(references, (str, dict)):
        references = [references]
    if not isinstance(references, list):
        return ""

    referenced_ids = []
    for reference in references:
        if isinstance(reference, dict):
            value = reference.get("source_id") or reference.get("id")
        else:
            value = reference
        value = str(value or "").strip()
        if value:
            referenced_ids.append(value)
    unique_ids = set(referenced_ids)
    minimum_sources = max(1, int(minimum_sources))
    if len(unique_ids) < minimum_sources:
        return ""

    matching_groups = []
    for group_id, group in groups_by_id.items():
        allowed_ids = set(group.get("source_ids", []))
        if not unique_ids.issubset(allowed_ids):
            continue
        cited_families = {
            publisher_family_domain(
                source.get("publisher_domain") or urlparse(source.get("url", "")).netloc
            )
            for source in group.get("sources", [])
            if str(source.get("source_id") or "") in unique_ids
        }
        cited_families.discard("")
        if len(cited_families) >= minimum_sources:
            matching_groups.append(str(group_id))

    return matching_groups[0] if len(matching_groups) == 1 else ""


def make_plan(
    items, recent=None, seo_context=None, story_groups=None, excluded_group_ids=None,
    allowed_story_types=None, evidence_mode="news",
):
    minimum_sources = minimum_publisher_count_for_evidence_mode(evidence_mode)
    groups_by_id = {}
    eligible_story_groups = []
    if story_groups is not None:
        excluded = {str(value) for value in (excluded_group_ids or [])}
        for group in story_groups:
            group_id = str(group.get("group_id") or "").strip()
            if not group_id or group_id in excluded:
                continue
            group_sources = [
                item for item in group.get("sources", [])
                if isinstance(item, dict)
                and is_direct_publisher_article(item)
                and item.get("article_page_verified") is True
                and (
                    item.get("evergreen_reference_eligible") is True
                    if evidence_mode == "evergreen_reference"
                    else item.get("freshness_eligible") is True
                )
            ]
            families = {
                publisher_family_domain(
                    item.get("publisher_domain") or urlparse(item.get("url", "")).netloc
                )
                for item in group_sources
            }
            families.discard("")
            source_ids = [
                str(item.get("source_id") or "").strip()
                for item in group_sources
                if str(item.get("source_id") or "").strip()
            ]
            if len(families) < minimum_sources or len(source_ids) < minimum_sources:
                continue
            verified_group = dict(group)
            verified_group["sources"] = group_sources
            verified_group["source_ids"] = source_ids
            verified_group["publisher_families"] = sorted(families)
            verified_group["independent_publisher_count"] = len(families)
            groups_by_id[group_id] = verified_group
            eligible_story_groups.append({
                "group_id": group_id,
                "topic_hint": str(group.get("topic_hint") or "")[:220],
                "independent_publisher_count": len(families),
                "source_ids": source_ids,
                "articles": [
                    {
                        "source_id": item.get("source_id"),
                        "title": item.get("title"),
                        "publisher_name": item.get("publisher_name"),
                        "publisher_domain": item.get("publisher_domain"),
                        "date": item.get("date"),
                        "evidence": str(item.get("evidence_text") or "")[:1200],
                    }
                    for item in group_sources
                ],
            })
        if not eligible_story_groups:
            requirement = (
                "one authoritative readable direct publisher reference"
                if minimum_sources == 1
                else "two independent readable direct publishers"
            )
            raise PipelineError(
                "Story quality gate blocked: no source-first candidate group contains "
                + requirement + "."
            )
        items = [
            source
            for group in groups_by_id.values()
            for source in group.get("sources", [])
        ]

    system = (
        "You are the editorial director of Violin Prince. The creator has approved this channel identity: "
        + CHANNEL_BRIEF + " "
        "This is NOT a celebrity-news channel, musician-biography channel, competition-results channel, "
        "or a generic music-news roundup. Never choose an individual violinist, singer, composer, musician "
        "or celebrity as the main subject. Reject biographies, career journeys, personal profiles, prodigy "
        "stories, competition winners and award announcements, even when they are widely reported. A person "
        "may be mentioned only as brief context for a musical fact; the subject must remain a sound, instrument, "
        "musical mechanism, melody, composition technique, song structure, production technique or cover. "
        "Choose curiosity-driven, explainable facts about violin physics, instrument design, bow/string interaction, "
        "acoustics, sound perception, melody, harmony, rhythm, song anatomy, arrangement, recording, music "
        "production or music technology. Prefer a specific question with a surprising but verifiable answer. "
        "If the available research only supports biographies, competitions, celebrity news or unrelated music news, "
        "return skip rather than forcing a story. "
        "Treat YouTube SEO Discovery context as limited audience-interest evidence only. Never describe public result "
        "samples as search demand or search volume. Evidence-first selection is mandatory when eligible story groups "
        "are supplied: choose exactly one provided group_id, include it as story_group_id, and base every factual "
        "detail only on articles inside that group. Never combine separate groups or invent a new subject. The "
        "sources field must contain " + (
            "at least one exact source_id from the selected group; one authoritative publisher page is sufficient "
            "for a stable evergreen lesson. "
            if minimum_sources == 1 else
            "at least two exact source_id values from the selected group, representing two independent publisher families. "
        ) +
        "Do not invent facts, dates, statistics, motives, quotations or outcomes. Use only factual claims supported "
        "by supplied research. Every non-hook narration sentence must be supported by the wording of at least one "
        "readable direct article body, not merely a headline or broad topic overlap. Build each body sentence from "
        "a specific statement in a readable article paragraph. Do not turn sound perception into a claim about "
        "consciousness, and do not personify instruments or software as literally feeling or understanding music. "
        "The final sentence must present a sourced result, limitation or concrete musical implication, not a poetic "
        "metaphor. Avoid unsupported emphasis such as revolutionary, groundbreaking, exceptionally or fundamentally "
        "transforming. State technical limitations clearly. "
        "Return JSON only with story_type, topic, title, core_claim, hook, description, hashtags, narration_sentences, "
        "narrative_style, cover_payoff, scenes, sources, timeline and story_group_id. story_type MUST be exactly one "
        "core_claim is one specific, testable sentence describing the single music fact the Short explains. "
        "Every selected publisher article and every narrated evidence quote must support that same core_claim. "
        "Never combine separate studies, experiments, animals, instruments or unrelated phenomena into one story. "
        "of: violin_physics, instrument_design, sound_and_perception, melody_and_composition, song_anatomy, "
        "music_production, music_technology, violin_cover_breakdown. "
        "The narration_sentences field must be an array of exactly four separate, natural, complete spoken sentences. "
        "Use exactly 35 spoken words for the private Qwen3 voice contract. Sentence 1 must be a natural 5–8-word "
        "curiosity hook; each of sentences 2–4 must contain 5–12 words. Never pad or repeat to hit a number. "
        "Keep each sentence easy to speak and factually complete. "
        "Build context, reveal one memorable sourced detail, and finish with a satisfying musical payoff. "
        "cover_payoff is mandatory: describe the exact way a short original Violin Prince violin phrase or cover "
        "demonstrates the fact. It must be a performance payoff, not background music. Never claim a creator take "
        "exists; the production stage will identify whether an original creator recording is available. "
        "Exactly 3 scenes. Each scene needs caption, image_prompt, graphic_label, graphic_detail and visual_mode. "
        "Use graphic_data when a scene can explain a source-backed measurement or mechanism: type arch_heights "
        "requires two to four exact measured items with numeric value, display and label; type process_flow "
        "requires two to four accurate ordered labels. Never invent a number, trend, process step or comparison. "
        "Scene 1 and Scene 2 should use source-data-backed graphic_data whenever the selected fact provides suitable "
        "values or a genuine explanatory sequence; Scene 3 may use the performance waveform. "
        "visual_mode MUST be exactly one of: macro_illustration, mechanism_illustration, waveform, melody_map, comparison, "
        "cover_performance. Scene 1 should establish the curiosity with a macro_illustration or mechanism_illustration hero. "
        "Scene 2 should explain the real musical mechanism with a different visual mode. Scene 3 MUST use "
        "cover_performance as an illustrated musical payoff, without claiming that generated artwork is a live creator take. "
        "Use premium 2D editorial illustration language: highly detailed painted forms, confident contour linework, "
        "layered shading, textured materials, believable violin construction and clear silhouettes. Use midnight navy, "
        "muted teal, antique gold and warm ivory as the recurring palette. Do not request 3D CGI, Blender renders, "
        "photorealistic photography, or wireframes. "
        "Use original visual metaphors and composition; do not imitate another creator's characters or exact style. "
        "Never use generic stock portraits or make a real person the visual subject. No logos, watermarks, readable "
        "text, lyrics or copyrighted notation in generated images. Exactly three distinct visual compositions must "
        "tell one connected story. The graphic_detail may use only sourced facts or the narration; never invent a "
        "number, date, measurement, comparison or statistic. If no suitable music-fact story exists, return skip."
    )
    if evidence_mode == "evergreen_reference":
        system += (
            " This is an AI-generated original evergreen explainer, not a news recap. The concept, title, "
            "narrative framing and script must be original; the factual mechanism must be grounded only in the "
            "supplied readable reference articles. Reference pages may be older than seven days because the "
            "subject is stable, but they must still be direct, readable, independently published pages. "
            "Avoid current-event claims and never imply this is newly discovered or newly announced."
        )
    if allowed_story_types:
        allowed_types = [str(value).strip() for value in allowed_story_types if str(value).strip()]
        if not allowed_types:
            raise PipelineError("No story types are configured for this scheduled content category.")
        system += (
            " This production slot is restricted to these story_type values only: "
            + ", ".join(allowed_types)
            + ". Do not choose an adjacent category or stretch the story to fit; return skip if no eligible source group fits."
        )
    compact = planner_research_items(items)
    if not compact:
        raise PipelineError("Research feeds returned no planner-ready headlines with traceable links.")
    result = ai("text-generation", {
        "messages": [
            {"role": "system", "content": system + " Do not show reasoning. Return exactly one JSON object and no preamble or Markdown."},
            {"role": "user", "content":
             "Create one 20–24-second curiosity-driven music-facts story for the creator-approved Violin Prince format. "
             "The subject must be a violin, instrument, sound, melody, song structure, arrangement, music-production "
             "or music-technology fact, never an individual musician biography, competition result or celebrity profile. "
             "The final scene must demonstrate the fact through an original Violin Prince violin performance insert. "
             "Choose a teachable fact and a strong visual explanation over generic trendiness. Avoid repeating prior topics. " +
             "Previously published topics to avoid: " + json.dumps(recent or [], ensure_ascii=False) +
             "\nYouTube SEO Discovery context (directional samples, not search volume): " +
             json.dumps(seo_context or {}, ensure_ascii=False) +
             "\n" + (
                 "Eligible source-first story groups (choose exactly one group_id; do not mix them): "
                 + json.dumps(eligible_story_groups, ensure_ascii=False)
                 if story_groups is not None
                 else "Research evidence: " + json.dumps(compact, ensure_ascii=False)
             )}        ],
        # Gemma 4 supports this parameter; disabling reasoning keeps the response
        # focused on the machine-readable plan expected by the renderer.
        "chat_template_kwargs": {"enable_thinking": False, "clear_thinking": True},
        "max_completion_tokens": 3200,
        "temperature": 0.35
    })

    plan = parse_planner_result(result)
    if evidence_mode == "evergreen_reference":
        plan["evidence_mode"] = "evergreen_reference"
        plan["content_origin"] = "ai_original_evergreen_explainer"
    if plan.get("skip"):
        raise PipelineError("Editorial agent skipped: " + str(plan.get("reason", ""))[:200])

    if story_groups is not None:
        selected_group_id = _resolve_selected_story_group_id(
            plan, groups_by_id, minimum_sources=minimum_sources
        )
        selected_group = groups_by_id.get(selected_group_id)
        if not selected_group:
            raise PipelineError(
                "Story quality gate blocked: editorial planner did not select an eligible "
                "source-first story_group_id."
            )
        allowed_ids = set(selected_group.get("source_ids", []))
        references = plan.get("sources") or []
        if isinstance(references, (str, dict)):
            references = [references]
        if not isinstance(references, list):
            references = []
        referenced_ids = []
        for reference in references:
            if isinstance(reference, dict):
                value = reference.get("source_id") or reference.get("id")
            else:
                value = reference
            value = str(value or "").strip()
            if value:
                referenced_ids.append(value)
        if len(set(referenced_ids)) < minimum_sources or not set(referenced_ids).issubset(allowed_ids):
            requirement = (
                "at least one exact source ID"
                if minimum_sources == 1 else "at least two exact source IDs"
            )
            raise PipelineError(
                "Story quality gate blocked: planner citations must include "
                + requirement + " from the one selected eligible story group."
            )
        referenced_families = {
            publisher_family_domain(
                source.get("publisher_domain") or urlparse(source.get("url", "")).netloc
            )
            for source in selected_group["sources"]
            if str(source.get("source_id") or "") in set(referenced_ids)
        }
        referenced_families.discard("")
        if len(referenced_families) < minimum_sources:
            requirement = (
                "one authoritative publisher"
                if minimum_sources == 1 else "two independent publishers"
            )
            raise PipelineError(
                "Story quality gate blocked: planner citations do not represent " + requirement + "."
            )
        plan["source_group"] = {
            "group_id": selected_group_id,
            "topic_hint": selected_group.get("topic_hint", ""),
            "publisher_families": selected_group.get("publisher_families", []),
            "independent_publisher_count": selected_group.get("independent_publisher_count", 0),
            "source_ids": list(selected_group["source_ids"]),
        }
        plan["sources"] = list(selected_group["source_ids"])
        items = selected_group["sources"]
        compact = planner_research_items(items)

    # The planner returns four sentence fields; the composer handles targeted
    # correction and assembles the canonical narration_script for downstream stages.
    compose_narration(plan, compact)

    scenes = plan.get("scenes")
    if not isinstance(scenes, list) or not 2 <= len(scenes) <= 4:
        raise PipelineError("Planner must provide between two and four scenes.")
    narration_script = str(plan.get("narration_script", "")).strip()
    final_narration_issue = narration_validation_error(narration_script)
    if final_narration_issue:
        raise PipelineError("Planner narration failed validation: " + final_narration_issue)
    plan["narration_script"] = narration_script
    plan["narrative_style"] = str(plan.get("narrative_style", "documentary")).lower()
    if plan["narrative_style"] not in ("documentary", "cinematic_story"):
        plan["narrative_style"] = "documentary"

    planner_source_references = plan.get("sources") or []
    plan["source_reference_hints"] = planner_source_references
    debug_path = WORK / "creative_plan_debug.json"
    existing_debug = {}
    if debug_path.is_file():
        try:
            existing_debug = json.loads(debug_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            existing_debug = {}
    if existing_debug.get("stage") == "narration_composer":
        existing_debug["final_plan_before_source_resolution"] = plan
        existing_debug["current_script"] = str(plan.get("narration_script", ""))
        existing_debug["status"] = "repaired"
        debug_path.write_text(
            json.dumps(existing_debug, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    else:
        debug_path.write_text(
            json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    compact = planner_research_items(items)
    selected_sources = resolve_plan_sources(plan, compact)
    plan["sources"] = [item["url"] for item in selected_sources[:5]]
    plan["source_resolution"] = {
        "status": "seed_sources_resolved" if selected_sources else "pending_targeted_verification",
        "seed_direct_source_count": len(selected_sources),
        "note": (
            "Only direct publisher articles with readable evidence can enter the final package. "
            "Discovery-only links are search leads, not citations."
        ),
    }
    if not selected_sources:
        log(
            "Planner references were discovery-only or unmatched in the seed research. "
            "Continuing to mandatory story-specific publisher research instead of rejecting the story early."
        )
    elif len(selected_sources) == 1:
        log(
            "One direct seed source matched. Mandatory story-specific research will seek "
            "a second independent publisher before the package can pass."
        )
    from scene_timeline import apply_scene_operations
    try:
        plan = apply_scene_operations(plan, narration_script, minimum_scenes=2, maximum_scenes=4)
    except ValueError as exc:
        raise PipelineError("Generated scene plan failed its narration map: " + str(exc)) from exc
    scenes = plan["scenes"]
    graphic_labels = ("THE HOOK", "THE KEY DETAIL", "THE PAYOFF")
    narration_beats = narration_sentences(narration_script)
    for index, scene in enumerate(scenes):
        if not scene.get("caption") and scene.get("visual_caption"):
            scene["caption"] = scene["visual_caption"]
        if not scene.get("caption") or not scene.get("image_prompt"):
            raise PipelineError("A scene is missing its caption or visual prompt.")
        default_label = graphic_labels[0] if index == 0 else graphic_labels[-1] if index == len(scenes) - 1 else f"THE DETAIL {index}"
        scene["graphic_label"] = re.sub(
            r"\s+", " ", str(scene.get("graphic_label") or default_label)
        ).strip()[:32]
        detail = re.sub(r"\s+", " ", str(scene.get("graphic_detail") or "")).strip()
        if not detail:
            mapped = [
                narration_beats[sentence_index]
                for sentence_index in scene.get("narration_sentence_indexes", [])
                if 0 <= sentence_index < len(narration_beats)
            ]
            detail = " ".join(mapped) if mapped else str(scene["caption"])
        scene["graphic_detail"] = textwrap.shorten(detail, width=88, placeholder="…")
    (WORK / "creative_plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    return plan


def image_request_payload(prompt):
    """Build a provider-neutral prompt record for a future approved image backend."""
    value = str(prompt or "").strip()
    if not value:
        raise PipelineError("Image prompt is empty.")
    return {"prompt": value[:1800]}


def make_image(prompt, index, scene=None, plan=None):
    """Render an approved scene locally; scene prompts are never sent to a service."""
    require_approved_illustration_provider()
    if not isinstance(scene, dict):
        raise PipelineError("The local illustrator requires the validated scene object.")
    if not str(prompt or "").strip():
        raise PipelineError("The local illustrator requires a non-empty scene direction record.")

    scene_id = re.sub(r"[^a-z0-9_-]+", "-", str(scene.get("id") or f"scene-{index + 1}").casefold()).strip("-")
    if not scene_id:
        scene_id = f"scene-{index + 1}"
    IMAGES.mkdir(parents=True, exist_ok=True)
    target = IMAGES / f"scene-{scene_id}.jpg"
    try:
        from local_vector_illustrator import render_scene
        return render_scene(scene, index, plan, target)
    except (OSError, ValueError) as exc:
        raise PipelineError(f"Local vector illustration failed for scene {scene_id}: {exc}") from exc


_BRAND_FONT_CACHE = None


def _ensure_brand_fonts():
    """Convert the bundled OFL WOFF2 fonts into local TTF files for Pillow and libass."""
    global _BRAND_FONT_CACHE
    if _BRAND_FONT_CACHE is not None:
        return _BRAND_FONT_CACHE

    source_dir = Path(__file__).resolve().parent / "assets" / "fonts"
    serif_source = source_dir / "DMSerifDisplay-Regular.woff2"
    sans_source = source_dir / "DMSans.woff2"
    if not serif_source.is_file() or not sans_source.is_file():
        raise FileNotFoundError("Bundled DM Serif Display and DM Sans font assets are required.")

    cache_dir = Path(os.environ.get(
        "VIOLIN_PRINCE_FONT_CACHE",
        str(Path.home() / ".cache" / "violin-prince" / "fonts"),
    ))
    cache_dir.mkdir(parents=True, exist_ok=True)
    outputs = {
        "serif": cache_dir / "DMSerifDisplay-Regular.ttf",
        "sans_regular": cache_dir / "DMSans-Regular.ttf",
        "sans_medium": cache_dir / "DMSans-Medium.ttf",
        "sans_bold": cache_dir / "DMSans-Bold.ttf",
    }

    if not all(path.is_file() and path.stat().st_size > 0 for path in outputs.values()):
        try:
            from fontTools.ttLib import TTFont
            from fontTools.varLib.instancer import instantiateVariableFont
        except ImportError as exc:
            raise RuntimeError(
                "fontTools with WOFF2 support is required to prepare Violin Prince typography."
            ) from exc

        serif = TTFont(str(serif_source))
        serif.flavor = None  # Convert WOFF2 to TTF without modifying font outlines.
        serif.save(str(outputs["serif"]))

        variable_sans = TTFont(str(sans_source))
        variable_sans.flavor = None
        for weight, key in ((400, "sans_regular"), (500, "sans_medium"), (700, "sans_bold")):
            instance = instantiateVariableFont(variable_sans, {"wght": weight}, inplace=False)
            instance.flavor = None
            instance.save(str(outputs[key]))

    if not all(path.is_file() and path.stat().st_size > 0 for path in outputs.values()):
        raise RuntimeError("One or more Violin Prince brand fonts could not be prepared.")

    _BRAND_FONT_CACHE = {key: str(path) for key, path in outputs.items()}
    return _BRAND_FONT_CACHE


def font(size, weight="bold", family="sans"):
    """Use DM Serif Display for headlines and weighted DM Sans for all supporting text."""
    paths = _ensure_brand_fonts()
    if family == "serif":
        return ImageFont.truetype(paths["serif"], size)

    weight_key = {"regular": "sans_regular", "medium": "sans_medium", "bold": "sans_bold"}.get(weight)
    if weight_key is None:
        raise ValueError("Unsupported DM Sans weight: " + str(weight))
    return ImageFont.truetype(paths[weight_key], size)

def make_card(source, caption, index, title="", total_scenes=3):
    """Create a full-bleed vertical cinematic frame with restrained branding."""
    image = Image.open(source).convert("RGB")
    # Use a portrait crop with a centred safe area instead of a small square inset.
    image = ImageOps.fit(image, (W, H), method=Image.Resampling.LANCZOS, centering=(0.5, 0.46))
    image = ImageEnhance.Color(image).enhance(1.02)
    image = ImageEnhance.Contrast(image).enhance(1.05)
    canvas = image.convert("RGBA")

    # Soft top and bottom gradients keep type legible without heavy boxes.
    gradient = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(gradient)
    for y in range(H):
        if y < 330:
            alpha = int(150 * (1.0 - y / 330.0))
        elif y > 850:
            alpha = int(190 * ((y - 850) / (H - 850)))
        else:
            alpha = 0
        if alpha:
            gd.line((0, y, W, y), fill=(5, 8, 14, alpha))
    canvas = Image.alpha_composite(canvas, gradient)
    draw = ImageDraw.Draw(canvas)

    gold = (235, 202, 139, 255)
    white = (255, 250, 241, 255)
    brand_font = font(16, "medium")
    draw.text((34, 36), "VIOLIN PRINCE", font=brand_font, fill=gold,
              stroke_width=1, stroke_fill=(0, 0, 0, 120))
    draw.line((34, 72, W - 34, 72), fill=(235, 202, 139, 125), width=1)

    if index == 0 and title:
        title_font = font(42, "regular", "serif")
        title_lines = []
        current = ""
        for word in str(title).strip().split():
            candidate = (current + " " + word).strip()
            bounds = draw.textbbox((0, 0), candidate, font=title_font)
            if current and bounds[2] - bounds[0] > W - 82:
                title_lines.append(current)
                current = word
            else:
                current = candidate
        if current:
            title_lines.append(current)
        title_y = 104
        for line in title_lines[:2]:
            draw.text((35, title_y + 2), line, font=title_font,
                      fill=(0, 0, 0, 210), stroke_width=1, stroke_fill=(0, 0, 0, 180))
            draw.text((34, title_y), line, font=title_font, fill=white,
                      stroke_width=1, stroke_fill=(10, 10, 14, 150))
            title_y += 51

    draw.line((34, 1190, W - 34, 1190), fill=(235, 202, 139, 115), width=1)
    draw.text((34, 1207), "ORIGINAL STORY • ORIGINAL SOUNDTRACK",
              font=font(12, "medium"), fill=(242, 230, 208, 235))
    draw.text((W - 110, 1207), f"{index + 1:02d}/{int(total_scenes):02d}",
              font=font(12, "medium"), fill=(242, 230, 208, 235))

    p = OUT / f"card-{index + 1}.png"
    canvas.convert("RGB").save(p, "PNG", optimize=True)
    return p

def make_motion_graphic_overlay(scene, index, plan, target):
    """Create a transparent, direct-on-footage information overlay for one story beat."""
    width, height = 620, 245
    image = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    gold = (235, 202, 139, 255)
    ivory = (255, 250, 241, 255)
    muted = (191, 202, 214, 255)
    # Keep the overlay transparent; accent rules and text float directly over footage.
    draw.line((30, 28, 30, height - 28), fill=gold, width=2)
    label = re.sub(r"\s+", " ", str(scene.get("graphic_label") or ("STORY BEAT " + str(index + 1)))).strip().upper()
    label = textwrap.shorten(label, width=30, placeholder="…")
    draw.text((54, 25), f"{index + 1:02d}  /  03     {label}", font=font(16, "medium"), fill=gold)

    headline = textwrap.wrap(str(scene.get("caption") or plan.get("title", "")).strip(), width=28)[:2]
    y = 66
    for line in headline:
        draw.text((54, y), line, font=font(30, "regular", "serif"), fill=ivory)
        y += 38

    detail = textwrap.wrap(str(scene.get("graphic_detail") or "").strip(), width=47)[:2]
    detail_y = 151 if len(headline) > 1 else 145
    for line in detail:
        draw.text((54, detail_y), line, font=font(17, "regular"), fill=muted)
        detail_y += 24

    # A restrained three-step progress motif makes the sequence legible without
    # adding unsupported data or pretending the story contains a measured chart.
    line_y = height - 22
    progress_count = max(1, min(4, len(plan.get("scenes") or [])))
    spacing = 24
    progress_width = (progress_count - 1) * spacing
    progress_start = width - 32 - progress_width
    if progress_count > 1:
        draw.line((progress_start, line_y, progress_start + progress_width, line_y),
                  fill=(235, 202, 139, 105), width=2)
    for step in range(progress_count):
        x = progress_start + step * spacing
        fill = gold if step <= index else (120, 133, 151, 180)
        draw.ellipse((x - 5, line_y - 5, x + 5, line_y + 5), fill=fill)
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    image.save(target, "PNG", optimize=True)
    return target


def _ass_timestamp(seconds):
    centiseconds = max(0, int(round(float(seconds) * 100)))
    hours, remainder = divmod(centiseconds, 360000)
    minutes, remainder = divmod(remainder, 6000)
    whole_seconds, fraction = divmod(remainder, 100)
    return f"{hours}:{minutes:02}:{whole_seconds:02}.{fraction:02}"


def write_kinetic_ass(cues, output_path, word_cues=None):
    """Render sentence cards whose gold karaoke fill follows model-native word onsets."""
    target = Path(output_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    header = [
        "[Script Info]",
        "Title: Violin Prince Word-Synced Captions",
        "ScriptType: v4.00+",
        f"PlayResX: {W}",
        f"PlayResY: {H}",
        "WrapStyle: 2",
        "ScaledBorderAndShadow: yes",
        "",
        "[V4+ Styles]",
        "Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding",
        "Style: VP,DM Sans,38,&H00F8F5EF,&H008BCAEB,&HCC07111F,&H00000000,-1,0,1,2.2,1.6,2,64,64,112,1",
        "",
        "[Events]",
        "Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text",
    ]
    by_sentence = {}
    for item in word_cues or []:
        if not isinstance(item, dict):
            continue
        sentence_index = int(item.get("sentence_index", -1))
        by_sentence.setdefault(sentence_index, []).append(item)

    def safe_ass_text(value):
        return str(value or "").replace("\\", r"\\").replace("{", r"\{").replace("}", r"\}")

    events = []
    for sentence_index, cue in enumerate(cues):
        words = sorted(
            by_sentence.get(sentence_index, []),
            key=lambda item: float(item.get("start", 0)),
        )
        if not words:
            raise PipelineError(
                "Word-synced captions are required; sentence-level timing fallback is disabled."
            )

        event_start = float(words[0]["start"])
        event_end = float(words[-1]["end"])
        if event_end <= event_start:
            raise PipelineError("Word-synced caption timing is invalid.")

        fragments = [r"{\fad(100,160)\blur0.25}"]
        line_length = 0
        for word in words:
            visible = safe_ass_text(word.get("text", ""))
            if not visible:
                continue
            if line_length and line_length + len(visible) > 25:
                fragments.append(r"\N")
                line_length = 0
            elif line_length:
                fragments.append(" ")

            onset = max(0, int(round((float(word["start"]) - event_start) * 100)))
            duration = max(1, int(round((float(word["end"]) - float(word["start"])) * 100)))
            fragments.append("{\\kt" + str(onset) + "\\kf" + str(duration) + "}" + visible)
            line_length += len(re.sub(r"[^A-Za-z0-9]", "", str(word.get("text", ""))))

        animated = "".join(fragments)
        events.append(
            f"Dialogue: 0,{_ass_timestamp(event_start)},{_ass_timestamp(event_end)},VP,,0,0,0,,{animated}"
        )
    if not events:
        raise PipelineError("No valid word-timed narration cues were available for captions.")
    target.write_text("\n".join(header + events) + "\n", encoding="utf-8")
    return target


def command(args):
    p = subprocess.run(args, capture_output=True, text=True)
    if p.returncode:
        raise PipelineError("FFmpeg failed: " + p.stderr[-1200:])


def validate_final_video(path):
    """Fail closed unless the encoded file meets the actual vertical MP4 contract."""
    if not path.exists() or path.stat().st_size < 150000:
        raise PipelineError("Final MP4 is missing or unexpectedly small.")
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries",
         "format=duration:stream=codec_type,width,height,sample_rate,channels,codec_name,r_frame_rate",
         "-of", "json", str(path)],
        capture_output=True, text=True
    )
    if probe.returncode:
        raise PipelineError("ffprobe could not inspect the final MP4: " + probe.stderr[-800:])
    try:
        data = json.loads(probe.stdout)
        duration = float(data.get("format", {}).get("duration", 0))
        streams = data.get("streams", [])
    except (TypeError, ValueError) as exc:
        raise PipelineError("ffprobe returned invalid MP4 metadata.") from exc

    video = next((item for item in streams if item.get("codec_type") == "video"), None)
    audio = next((item for item in streams if item.get("codec_type") == "audio"), None)
    if not video or not audio:
        raise PipelineError("Final MP4 must contain both video and mixed narration/music audio.")
    if int(video.get("width", 0)) != W or int(video.get("height", 0)) != H:
        raise PipelineError(f"Final MP4 is not the required {W}x{H} vertical format.")
    if not 23.5 <= duration <= 24.5:
        raise PipelineError(f"Final MP4 duration is outside the 24-second target: {duration:.2f}s.")
    if int(audio.get("sample_rate", 0)) < 22050:
        raise PipelineError("Final audio sample rate is unexpectedly low.")
    codec = str(video.get("codec_name") or "")
    if codec != "h264":
        raise PipelineError("Final MP4 video codec must be H.264; received " + (codec or "unknown") + ".")
    try:
        rate_num, rate_den = str(video.get("r_frame_rate", "0/1")).split("/", 1)
        frame_rate = float(rate_num) / max(0.0001, float(rate_den))
    except (TypeError, ValueError, ZeroDivisionError):
        raise PipelineError("ffprobe did not return a valid video frame rate.")
    if abs(frame_rate - float(FPS)) > 0.5:
        raise PipelineError(
            f"Final MP4 frame rate is {frame_rate:.3f} fps; expected {FPS} fps."
        )

    from media_verification import verify_final_video as verify_final_video_independently
    independent_report = verify_final_video_independently(
        path,
        expected_width=W,
        expected_height=H,
        expected_fps=FPS,
        minimum_duration=23.5,
        maximum_duration=24.5,
    )
    if independent_report.get("status") == "failed":
        raise PipelineError(
            "Independent final-media verification failed: "
            + json.dumps(independent_report.get("errors", []), ensure_ascii=False)
        )
    return {
        "duration_seconds": round(duration, 2),
        "width": int(video["width"]),
        "height": int(video["height"]),
        "video_codec": codec,
        "fps": round(frame_rate, 3),
        "audio_sample_rate": int(audio["sample_rate"]),
        "file_size_bytes": path.stat().st_size,
        "media_verification": independent_report,
    }


def make_render_contact_sheet(video_path, target_path, sample_points):
    """Freeze representative encoded frames into one review sheet for visual QA."""
    video_path = Path(video_path)
    target = Path(target_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    thumb_width, thumb_height = 320, 568
    header_height, gap, columns = 34, 18, 3
    rows = (len(sample_points) + columns - 1) // columns
    canvas_width = columns * thumb_width + (columns + 1) * gap
    canvas_height = rows * (thumb_height + header_height) + (rows + 1) * gap
    canvas = Image.new("RGB", (canvas_width, canvas_height), (8, 14, 25))
    draw = ImageDraw.Draw(canvas)
    label_face = font(14, "medium")
    border = (122, 145, 165)

    with tempfile.TemporaryDirectory(prefix="violin-prince-contact-") as temp_dir:
        for index, (label, timestamp) in enumerate(sample_points):
            sample_time = max(0.0, min(23.85, float(timestamp)))
            frame_path = Path(temp_dir) / f"frame-{index:02d}.png"
            extracted = subprocess.run(
                [
                    "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                    "-ss", f"{sample_time:.3f}", "-i", str(video_path),
                    "-frames:v", "1",
                    "-vf", f"scale={thumb_width}:{thumb_height}:force_original_aspect_ratio=increase,crop={thumb_width}:{thumb_height}",
                    str(frame_path),
                ],
                capture_output=True, text=True,
            )
            if extracted.returncode or not frame_path.is_file():
                raise PipelineError(
                    f"Could not freeze visual QA frame at {sample_time:.2f}s: "
                    + extracted.stderr[-500:]
                )
            with Image.open(frame_path) as frame:
                thumb = frame.convert("RGB")
            column, row = index % columns, index // columns
            x = gap + column * (thumb_width + gap)
            y = gap + row * (thumb_height + header_height + gap)
            draw.text((x, y + 8), f"{label}  ·  {sample_time:.2f}s",
                      font=label_face, fill=(235, 202, 139))
            canvas.paste(thumb, (x, y + header_height))
            draw.rectangle(
                (x, y + header_height, x + thumb_width - 1, y + header_height + thumb_height - 1),
                outline=border, width=1,
            )

    canvas.save(target, "PNG", optimize=True)
    return target



def scene_durations_from_narration(narration_info, total_seconds=24.0):
    """Allocate scene lengths around spoken beats, leaving a short music-only ending."""
    cues = narration_info.get("subtitle_cues", []) if isinstance(narration_info, dict) else []
    cues = sorted(
        [cue for cue in cues if isinstance(cue, dict) and "start" in cue and "end" in cue],
        key=lambda cue: float(cue.get("start", 0)),
    )
    if not cues:
        return (8.0, 8.0, round(float(total_seconds) - 16.0, 2))

    first_end = max(0.0, float(cues[0].get("end", 0)))
    last_start = max(0.0, float(cues[-1].get("start", 0)))
    first_boundary = min(max(first_end + 1.4, 4.8), 7.5)
    second_boundary = min(
        max(last_start - 0.3, first_boundary + 5.5),
        float(total_seconds) - 5.0,
    )
    first = round(first_boundary, 2)
    second = round(second_boundary - first_boundary, 2)
    third = round(float(total_seconds) - first - second, 2)
    return (first, second, third)


def camera_motion_filter(frame_count, scene_index=0, move="locked", duration_seconds=8.0):
    """Apply an optional, deterministic pan without the old repetitive zoom-push."""
    if move == "locked":
        return f"fps={FPS},setsar=1"
    if move not in {"pan_left", "pan_right", "pan_up", "pan_down"}:
        raise PipelineError(f"Unsupported reference camera move: {move}")

    # A small overscan creates room for a slow scene-specific pan. The frame
    # remains the same size; no zoompan filter or browser renderer is needed.
    margin = 36
    duration = max(0.1, float(duration_seconds))
    progress = f"(0.5-0.5*cos(PI*t/{duration:.6f}))"
    reverse_progress = f"(0.5+0.5*cos(PI*t/{duration:.6f}))"
    x = str(margin)
    y = str(margin)
    if move == "pan_left":
        x = f"{margin * 2}*{progress}"
    elif move == "pan_right":
        x = f"{margin * 2}*{reverse_progress}"
    elif move == "pan_up":
        y = f"{margin * 2}*{progress}"
    elif move == "pan_down":
        y = f"{margin * 2}*{reverse_progress}"
    return (
        f"scale={W + margin * 2}:{H + margin * 2}:flags=lanczos,"
        f"crop={W}:{H}:x='{x}':y='{y}',fps={FPS},setsar=1"
    )


def render(plan, audio_bytes, narration_path, narration_info, image_paths=None,
           audio_source="generated_ambient_fallback", performance_video_path=None):
    OUT.mkdir(parents=True, exist_ok=True)
    audio_path = WORK / "approved-audio"
    audio_path.write_bytes(audio_bytes)
    performance_video_path = Path(performance_video_path) if performance_video_path else None
    performance_video_info = (
        probe_creator_performance_video(performance_video_path)
        if performance_video_path and performance_video_path.is_file() else None
    )
    from scene_timeline import apply_scene_operations, build_scene_timeline, ScenePlanError
    from audio_analysis import analyse_audio_file
    from scene_checkpoints import scene_fingerprint, load_valid_checkpoint, save_checkpoint, retry_transient
    narration_script = str(plan.get("narration_script") or "")
    if not narration_script:
        narration_script = " ".join(
            str(cue.get("text") or "") for cue in narration_info.get("subtitle_cues", [])
            if isinstance(cue, dict)
        )
    try:
        plan = apply_scene_operations(plan, narration_script, minimum_scenes=2, maximum_scenes=4)
    except ScenePlanError as exc:
        raise PipelineError("Render scene/narration contract is invalid: " + str(exc)) from exc
    clips = []
    transition_seconds = transition_duration(plan)
    beat_analysis = analyse_audio_file(
        audio_path,
        known_bpm=(plan.get("audio_metadata") or {}).get("bpm")
        if isinstance(plan.get("audio_metadata"), dict) else None,
    )
    timeline = build_scene_timeline(
        plan["scenes"], narration_info, total_seconds=24.0,
        transition_seconds=transition_seconds, beat_analysis=beat_analysis,
    )
    scene_durations = [item["clip_duration"] for item in timeline["scenes"]]
    scene_segment_durations = [item["duration"] for item in timeline["scenes"]]
    scene_starts = [item["start"] for item in timeline["scenes"]]
    all_word_cues = narration_info.get("word_cues", [])
    scene_motion_events = []
    reused_scene_count = 0
    cache_root = OUT / "scene-render-cache"
    for i, (scene, scene_seconds, timeline_item) in enumerate(
        zip(plan["scenes"], scene_durations, timeline["scenes"])
    ):
        scene_start = scene_starts[i]
        scene_word_events = []
        assigned_sentences = set(timeline_item.get("narration_sentence_indexes", []))
        for cue in all_word_cues if isinstance(all_word_cues, list) else []:
            if not isinstance(cue, dict):
                continue
            try:
                absolute_start = float(cue.get("start"))
                absolute_end = float(cue.get("end", absolute_start))
            except (TypeError, ValueError):
                continue
            sentence_index = cue.get("sentence_index")
            if sentence_index is not None:
                if sentence_index not in assigned_sentences:
                    continue
            else:
                segment_start = scene_start + i * transition_seconds
                if not segment_start <= absolute_start < segment_start + scene_segment_durations[i]:
                    continue
            sentence_index = cue.get("sentence_index")
            if sentence_index is not None:
                if sentence_index not in assigned_sentences:
                    continue
            else:
                segment_start = scene_start + i * transition_seconds
                if not segment_start <= absolute_start < segment_start + scene_segment_durations[i]:
                    continue
            local_start = absolute_start - scene_start
            if 0.0 <= local_start < scene_seconds:
                scene_word_events.append({
                    "text": str(cue.get("text") or ""),
                    "start": round(local_start, 3),
                    "end": round(max(local_start, absolute_end - scene_start), 3),
                })
        scene_id = str(scene["id"])
        scene_motion_events.append({
            "scene_id": scene_id,
            "scene": i + 1,
            "timeline_start_seconds": round(scene_start, 3),
            "word_cue_count": len(scene_word_events),
            "narration_sentence_indexes": sorted(assigned_sentences),
        })

        visual_prompt = _scene_visual_prompt(scene, index=i, plan=plan)
        if image_paths is not None:
            image = Path(image_paths[i])
            if not image.is_file():
                raise PipelineError(f"Prepared scene image {i + 1} is missing.")
        else:
            image = make_image(visual_prompt, i, scene=scene, plan=plan)

        scene_fingerprint_value = scene_fingerprint(
            scene, image,
            renderer_version="violin-prince-legacy-motion-v3",
            render_settings={
                "fps": FPS, "width": W, "height": H,
                "frame_count": max(1, int(round(scene_seconds * FPS))),
                "scene_index": i,
                "total_scene_count": len(plan["scenes"]),
                "plan_title": str(plan.get("title") or ""),
                "plan_topic": str(plan.get("topic") or ""),
                "word_events": scene_word_events,
                "camera": scene_camera_move(plan, i),
                "visual_reference": plan.get("visual_reference") or {},
                "performance_video_fingerprint": (
                    scene_fingerprint({"performance_video": True}, performance_video_path, renderer_version="media-v1")
                    if performance_video_path and performance_video_path.is_file() and i == len(plan["scenes"]) - 1
                    else None
                ),
            },
        )
        cached_clip = load_valid_checkpoint(cache_root, scene_id, scene_fingerprint_value)
        if cached_clip:
            clips.append(cached_clip)
            reused_scene_count += 1
            continue
        card = make_card(
            image, scene["caption"], i, plan.get("title", ""),
            total_scenes=len(plan["scenes"]),
        )
        clip = OUT / f"scene-{scene_id}.mp4"
        frame_count = max(1, int(round(scene_seconds * FPS)))
        graphic_pattern = make_motion_graphic_frames(
            scene,
            i,
            plan,
            OUT / f"motion-panel-{i + 1}",
            frame_count,
            FPS,
            font,
            word_events=scene_word_events,
        )
        ambient_pattern = make_ambient_glow_frames(
            OUT / f"ambient-glow-{i + 1}", frame_count, FPS, scene_index=i
        )
        camera = camera_motion_filter(
            frame_count, i, scene_camera_move(plan, i), scene_seconds
        )
        panel_fade_out = max(0.0, scene_seconds - 0.34)
        if i == len(plan["scenes"]) - 1 and performance_video_info:
            # The real creator take becomes the visual subject of the final scene.
            # A blurred full-frame fill preserves the complete frame when the
            # source is landscape; portrait footage remains edge-to-edge.
            scene_filter = (
                f"[0:v]setpts=PTS-STARTPTS,fps={FPS},"
                f"tpad=stop_mode=clone:stop_duration={scene_seconds:.3f},"
                f"trim=duration={scene_seconds:.3f},split=2[bgsrc][fgsrc];"
                f"[bgsrc]scale={W}:{H}:force_original_aspect_ratio=increase,"
                f"crop={W}:{H},boxblur=24:10,eq=brightness=-0.18:saturation=0.70[background];"
                f"[fgsrc]scale={W}:{H}:force_original_aspect_ratio=decrease,"
                f"pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:color=0x06101D,"
                "eq=contrast=1.04:saturation=0.92[foreground];"
                "[background][foreground]overlay=0:0:shortest=1[base];"
                f"[1:v]format=rgba,fade=t=in:st=0:d=0.30:alpha=1,"
                f"fade=t=out:st={panel_fade_out:.3f}:d=0.28:alpha=1[panel];"
                "[base][panel]overlay=x='(W-w)/2':"
                "y='88-14*(1-min(1,t/0.30))':format=auto[panelled];"
                "[2:v]scale=720:1280,format=rgba,colorchannelmixer=aa=0.78[glow];"
                "[panelled][glow]overlay=0:0:format=auto,format=yuv420p[v]"
            )
            scene_args = [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-i", str(performance_video_path),
                "-start_number", "1", "-framerate", str(FPS), "-i", str(graphic_pattern),
                "-start_number", "1", "-framerate", str(FPS), "-i", str(ambient_pattern),
            ]
        else:
            scene_filter = (
                f"[0:v]{camera},format=rgba[base];"
                f"[1:v]format=rgba,fade=t=in:st=0:d=0.30:alpha=1,"
                f"fade=t=out:st={panel_fade_out:.3f}:d=0.28:alpha=1[panel];"
                "[base][panel]overlay=x='(W-w)/2':"
                "y='H-h-340-18*(1-min(1,t/0.30))':format=auto[panelled];"
                "[2:v]scale=720:1280,format=rgba,colorchannelmixer=aa=0.78[glow];"
                "[panelled][glow]overlay=0:0:format=auto,format=yuv420p[v]"
            )
            scene_args = [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-loop", "1", "-framerate", str(FPS), "-i", str(card),
                "-start_number", "1", "-framerate", str(FPS), "-i", str(graphic_pattern),
                "-start_number", "1", "-framerate", str(FPS), "-i", str(ambient_pattern),
            ]
        retry_transient(
            lambda: command(scene_args + [
                "-t", f"{scene_seconds:.3f}", "-filter_complex", scene_filter,
                "-map", "[v]", "-an", "-c:v", "libx264", "-preset", "veryfast",
                "-crf", "25", "-pix_fmt", "yuv420p", str(clip)
            ]),
            attempts=2,
        )
        cached_clip = save_checkpoint(
            cache_root, scene_id, scene_fingerprint_value, clip,
            qa_report={"status": "rendered", "duration_seconds": round(scene_seconds, 3)},
        )
        clips.append(cached_clip)

    silent = OUT / "silent.mp4"
    transition_parts = []
    previous_label = "0:v"
    for scene_index in range(1, len(clips)):
        output_label = f"v{scene_index}"
        transition_name = scene_transition(plan, scene_index - 1)
        transition_parts.append(
            f"[{previous_label}][{scene_index}:v]xfade=transition={transition_name}:"
            f"duration={transition_seconds:.3f}:offset={scene_starts[scene_index]:.3f}[{output_label}]"
        )
        previous_label = output_label
    transition_parts.append(
        f"[{previous_label}]scale={W}:{H}:flags=lanczos,fps={FPS},setsar=1,format=yuv420p[vout]"
    )
    transition_filter = ";".join(transition_parts)
    assemble_args = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error"]
    for clip_path in clips:
        assemble_args.extend(["-i", str(clip_path)])
    command(assemble_args + [
        "-filter_complex", transition_filter, "-map", "[vout]", "-an",
        "-t", "24", "-c:v", "libx264", "-preset", "veryfast",
        "-crf", "25", "-pix_fmt", "yuv420p", str(silent)
    ])
    final = OUT / "violin-prince-short.mp4"
    subtitle_path = OUT / "narration.srt"
    from voiceover import write_srt
    write_srt(narration_info.get("subtitle_cues", []), subtitle_path)
    ass_path = OUT / "narration.ass"
    write_kinetic_ass(narration_info.get("subtitle_cues", []), ass_path, narration_info.get("word_cues", []))
    bed_volume = bed_volume_for(audio_source)
    # Align a real creator performance take to the final scene regardless of count.
    performance_start = max(0.0, scene_starts[-1])
    performance_audio_seconds = (
        min(scene_segment_durations[-1], performance_video_info["duration_seconds"])
        if performance_video_info and performance_video_info.get("has_audio") else 0.0
    )
    if performance_audio_seconds >= 0.5:
        delay_ms = int(round(performance_start * 1000))
        bed_fade_start = max(0.0, performance_start - 0.25)
        take_fade_start = max(0.0, performance_audio_seconds - 0.35)
        audio_filter = (
            f"[1:a]volume={bed_volume},afade=t=out:st={bed_fade_start:.3f}:d=0.50[bed];"
            + voice_processing_filter() + ",asplit=2[voice_sc][voice_mix];"
            + f"[3:a]atrim=duration={performance_audio_seconds:.3f},asetpts=PTS-STARTPTS,"
            + "highpass=f=70,acompressor=threshold=-22dB:ratio=2.5:attack=10:release=220,"
            + f"volume={VOICE_PRIORITY_MIX['creator_take_volume']:.2f},afade=t=in:st=0:d=0.15,"
            + f"afade=t=out:st={take_fade_start:.3f}:d=0.35,adelay={delay_ms}:all=1[creator_take];"
            + "[bed][creator_take]amix=inputs=2:duration=first:dropout_transition=0[music];"
            + sidechain_music_filter("music") + ";"
            + "[duckedbed][voice_mix]amix=inputs=2:duration=longest:dropout_transition=1,"
            + "loudnorm=I=-16:TP=-1.5:LRA=11,"
            + "afade=t=in:st=0:d=0.5,afade=t=out:st=22:d=2[aout]"
        )
        audio_inputs = ["-i", str(performance_video_path)]
    else:
        audio_filter = (
            f"[1:a]volume={bed_volume}[bed];"
            + voice_processing_filter() + ",asplit=2[voice_sc][voice_mix];"
            + sidechain_music_filter() + ";"
            + "[duckedbed][voice_mix]amix=inputs=2:duration=longest:dropout_transition=1,"
            + "loudnorm=I=-16:TP=-1.5:LRA=11,"
            + "afade=t=in:st=0:d=0.5,afade=t=out:st=22:d=2[aout]"
        )
        audio_inputs = []
    font_dir = Path(_ensure_brand_fonts()["serif"]).parent.as_posix()
    video_filter = f"subtitles=work/output/narration.ass:fontsdir={font_dir},format=yuv420p"
    command([
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(silent), "-stream_loop", "-1", "-i", str(audio_path),
        "-i", str(narration_path), *audio_inputs,
        "-map", "0:v:0", "-filter_complex", audio_filter, "-map", "[aout]",
        "-t", "24", "-vf", video_filter, "-c:v", "libx264",
        "-preset", "veryfast", "-crf", "24", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(final)
    ])
    quality = validate_final_video(final)
    contact_samples = [("OPEN", 0.55)]
    for scene_index, timeline_item in enumerate(timeline["scenes"]):
        sample_time = min(
            23.65,
            max(0.15, float(timeline_item["start"]) + float(timeline_item["duration"]) * 0.55),
        )
        contact_samples.append((f"SCENE {scene_index + 1}", sample_time))
    contact_samples.append(("FINAL FRAME", 23.30))
    contact_sheet = make_render_contact_sheet(
        final, OUT / "visual-contact-sheet.png", contact_samples
    )
    narration_end = max(
        [float(cue.get("end", 0)) for cue in narration_info.get("subtitle_cues", [])]
        or [float(narration_info.get("duration_seconds", 0))]
    )
    quality.update({
        "scene_durations_seconds": list(scene_segment_durations),
        "scene_timeline": timeline,
        "music_beat_analysis": beat_analysis,
        "scene_render_checkpoints": {
            "cache_directory": "work/output/scene-render-cache",
            "reused_scene_count": reused_scene_count,
            "scene_count": len(clips),
        },
        "narration_duration_seconds": round(narration_end, 2),
        "voice_coverage_percent": round(min(100.0, narration_end / 24.0 * 100.0), 1),
        "music_only_ending_seconds": round(max(0.0, 24.0 - narration_end), 2),
        "camera_motion": "deterministic scene-specific framing",
        "motion_graphics": len(plan.get("scenes", [])),
        "motion_graphics_renderer": "word-synchronised kinetic typography with deterministic per-frame animated explainers",
        "data_driven_graphics": [
            {
                "scene": index + 1,
                "type": str((scene.get("graphic_data") or {}).get("type") or "mode_default"),
                "items": len((scene.get("graphic_data") or {}).get("items", []))
                if isinstance(scene.get("graphic_data"), dict) else 0,
            }
            for index, scene in enumerate(plan.get("scenes", []))
        ],
        "visual_engine": "legacy illustrated scene plates with frame-by-frame Pillow motion graphics and FFmpeg finishing",
        "visual_modes": [str(scene.get("visual_mode") or "waveform") for scene in plan.get("scenes", [])],
        "creative_direction_version": CREATIVE_DIRECTION_VERSION,
        "subtitle_style": "model-native word-timed karaoke typography with gold active-word fill",
        "scene_transitions": [scene_transition(plan, index) for index in range(len(plan.get("scenes", [])) - 1)],
        "scene_transition_seconds": round(transition_seconds, 3),
        "scene_transition_count": max(0, len(plan.get("scenes", [])) - 1),
        "visual_reference_language": (plan.get("visual_reference") or {}).get("visual_language", "default_brand"),
        "visual_reference_motion_profile": (plan.get("visual_reference") or {}).get("motion_profile", "not_supplied"),
        "visual_reference_adaptation_note": (plan.get("visual_reference") or {}).get("adaptation_note", "Standard Violin Prince visual direction retained."),
        "audio_source": audio_source,
        "audio_mix": "narration-forward: music bed gain 0.10-0.12, narration gain 1.40 with 2.6 kHz presence lift, stronger 16:1 voice-triggered music ducking; creator performance audio is also ducked",
        "creator_performance_video": {
            "inserted": bool(performance_video_info),
            "duration_seconds": performance_video_info.get("duration_seconds") if performance_video_info else None,
            "source_width": performance_video_info.get("width") if performance_video_info else None,
            "source_height": performance_video_info.get("height") if performance_video_info else None,
            "audio_inserted": bool(performance_audio_seconds >= 0.5),
            "timeline_start_seconds": round(performance_start, 2) if performance_video_info else None,
            "fit_mode": "aspect-preserving foreground with blurred fill" if performance_video_info else "prepared CGI scene fallback",
        },
        "word_sync_status": narration_info.get("word_sync_status", "not_checked"),
        "word_timing_method": narration_info.get("word_timing_method", "not_checked"),
        "word_timing_count": int(narration_info.get("word_timing_count", 0)),
        "motion_timing_source": "approved own-voice model-native word timestamps",
        "speech_led_motion": True,
        "motion_scene_timeline": scene_motion_events,
        "visual_review_contact_sheet": contact_sheet.name,
        "visual_review_samples": [
            {"label": label, "time_seconds": round(float(timestamp), 2)}
            for label, timestamp in contact_samples
        ],
        "creative_quality_version": 7,
    })
    (OUT / "quality_report.json").write_text(
        json.dumps(quality, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return final, quality


def upload(path):
    """Keep the finished MP4 local; GitHub Actions uploads it as an artifact."""
    if not Path(path).is_file():
        raise PipelineError("The rendered video is missing; refusing the workflow handoff.")
    return {"ok": True, "object_key": "", "media_url": ""}



PACKAGE = WORK / "package"


def _package_paths():
    PACKAGE.mkdir(parents=True, exist_ok=True)
    return {
        "plan": PACKAGE / "creative_plan.json",
        "metadata": PACKAGE / "stage.json",
        "audio": PACKAGE / "soundtrack.wav",
        "performance_video": PACKAGE / "creator-performance-video",
        "narration": PACKAGE / "narration.wav",
        "research": PACKAGE / "research.json",
        "quality_control": PACKAGE / "quality_control.json",
    }


def _read_package(require_images=False):
    paths = _package_paths()
    for key in ("plan", "metadata", "audio", "narration", "quality_control"):
        if not paths[key].is_file():
            raise PipelineError(f"Prepared package is missing {paths[key].name}. Download the correct earlier stage artifact.")
    try:
        plan = json.loads(paths["plan"].read_text(encoding="utf-8"))
        metadata = json.loads(paths["metadata"].read_text(encoding="utf-8"))
        quality = json.loads(paths["quality_control"].read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise PipelineError("Prepared package contains invalid JSON metadata.") from exc
    narration_info = metadata.get("narration_info")
    from scene_timeline import apply_scene_operations, ScenePlanError
    narration_script = str(plan.get("narration_script") or "")
    if not narration_script and isinstance(narration_info, dict):
        narration_script = " ".join(
            str(cue.get("text") or "") for cue in narration_info.get("subtitle_cues", [])
            if isinstance(cue, dict)
        )
    try:
        plan = apply_scene_operations(plan, narration_script, minimum_scenes=2, maximum_scenes=4)
    except ScenePlanError as exc:
        raise PipelineError("Prepared scene/narration contract is invalid: " + str(exc)) from exc
    paths["plan"].write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    try:
        plan["visual_reference"] = normalize_visual_reference(
            plan.get("visual_reference"), plan.get("scenes")
        )
    except (TypeError, ValueError) as exc:
        raise PipelineError("Prepared package has an invalid visual reference profile: " + str(exc)) from exc
    creative_issues = validate_creative_plan(plan)
    if creative_issues:
        raise PipelineError("Prepared package failed the Violin Prince creative-direction gate: " + " ".join(creative_issues))
    if not isinstance(plan.get("scenes"), list) or not 2 <= len(plan["scenes"]) <= 4:
        raise PipelineError("Prepared package must contain between two and four planned scenes.")
    if not isinstance(narration_info, dict) or not narration_info.get("subtitle_cues"):
        raise PipelineError("Prepared package is missing narration subtitle timings.")
    if (
        quality.get("status") != "passed"
        or quality.get("date_check", {}).get("status") != "passed"
        or quality.get("freshness", {}).get("status") != "passed"
    ):
        raise PipelineError("Story quality-control, date or seven-day freshness report is not passed; Visuals and Render are blocked.")
    sources = plan.get("sources", [])
    domains = {
        str(source.get("publisher_domain") or urlparse(source.get("url", "")).netloc).lower().removeprefix("www.")
        for source in sources if isinstance(source, dict) and is_direct_publisher_article(source)
    }
    direct_count = sum(
        1 for source in sources
        if isinstance(source, dict)
        and is_direct_publisher_article(source)
        and source.get("article_page_verified") is True
    )
    if direct_count < 2 or len(domains) < 2:
        raise PipelineError("Prepared story must retain at least two direct publisher articles from independent domains.")
    source_group = plan.get("source_group") or {}
    allowed_ids = {str(value) for value in source_group.get("source_ids", [])}
    verified_ids = {str(value) for value in source_group.get("verified_source_ids", [])}
    actual_ids = {str(source.get("source_id") or "") for source in sources if isinstance(source, dict)}
    if not allowed_ids or not verified_ids or not verified_ids.issubset(allowed_ids) or actual_ids != verified_ids:
        raise PipelineError("Prepared story citations do not match the exact verified source group.")
    freshness_sources = quality.get("freshness", {}).get("verified_sources", [])
    freshness_ids = {
        str(item.get("source_id") or "") for item in freshness_sources if isinstance(item, dict)
    }
    if (
        len(freshness_sources) < 2
        or len(freshness_ids) != len(freshness_sources)
        or freshness_ids != verified_ids
        or any(
            not isinstance(item, dict)
            or item.get("freshness_status") not in ("preferred", "acceptable")
            or item.get("age_hours") is None
            or float(item.get("age_hours")) > FRESHNESS_MAX_AGE_HOURS
            for item in freshness_sources
        )
    ):
        raise PipelineError("Prepared story does not have two dated publisher articles within the seven-day window.")
    review = metadata.get("story_review") or {}
    if require_images and review.get("approved") is not True:
        raise PipelineError("Render blocked: automated editorial quality gates did not clear this story before Visuals.")
    from scene_timeline import scene_asset_path
    image_paths = [
        scene_asset_path(str(PACKAGE), scene, index)
        for index, scene in enumerate(plan["scenes"])
    ]
    if require_images:
        for path in image_paths:
            if not path.is_file():
                raise PipelineError(f"Prepared visual package is missing {path.name}. Run the Visuals stage first.")
            try:
                with Image.open(path) as image:
                    image.verify()
                from media_verification import verify_image_asset
                asset_report = verify_image_asset(path)
                if asset_report.get("status") == "failed":
                    raise PipelineError(
                        f"Prepared visual asset {path.name} failed independent checks: "
                        + json.dumps(asset_report.get("errors", []), ensure_ascii=False)
                    )
            except PipelineError:
                raise
            except Exception as exc:
                raise PipelineError(f"Prepared visual asset {path.name} is not a valid image.") from exc
    return plan, metadata, narration_info, paths, image_paths


def _scene_visual_prompt(scene, feedback="", index=0, plan=None):
    """Build a useful Violin Prince image prompt within a bounded length."""
    raw_prompt = " ".join(str(scene.get("image_prompt", "")).split()).strip()
    if not raw_prompt:
        raise PipelineError("A planned scene has no visual prompt.")

    shot_roles = (
        "SHOT 1 — HOOK: premium macro hero; reveal one tactile detail immediately.",
        "SHOT 2 — MECHANISM: precise technical editorial; readable on a phone.",
        "SHOT 3 — PAYOFF: cinematic violin-and-bow hero shot on a clear diagonal.",
    )
    composition_treatments = (
        "Composition: one dominant subject, asymmetrical balance, layered depth and dark negative space at the top.",
        "Composition: disciplined technical grid, distinct planes, clear spacing and large components.",
        "Composition: complete violin diagonal, expressive bow/hands, warm highlights and calm lower caption space.",
    )
    scene_count = len((plan or {}).get("scenes") or []) or 3
    role_index = 0 if index <= 0 else 2 if index >= scene_count - 1 else 1
    subject = str((plan or {}).get("topic") or (plan or {}).get("title") or "the music fact")[:80]
    mode = str(scene.get("visual_mode") or ("macro_illustration" if index == 0 else "cover_performance" if index == scene_count - 1 else "waveform")).strip().casefold()
    mode_direction = VISUAL_MODE_PROMPTS.get(mode, VISUAL_MODE_PROMPTS["waveform"])

    # Keep the recognisable instrument identity, but avoid spending most of the
    # provider budget on repeated negative prompts and decorative adjectives.
    brand_direction = (
        "Premium Violin Prince visual identity: luxury music-documentary illustration, not stock. "
        "High-detail 2D painted editorial art, refined 2.5D depth, crisp contours, tactile paper and painted natural "
        "wood grain, selective micro-detail, layered foreground/midground/background, controlled chiaroscuro, warm "
        "key light and soft oxidised-teal rim. Show physically believable violin construction: a complete solid "
        "opaque amber-brown body, accurate bridge, fine strings, ebony fingerboard, bow hair and metal fittings; "
        "never hollow, wireframe or transparent. Palette: deep midnight navy, oxidised teal, antique brass, warm "
        "ivory and natural amber. No text, fake UI, logos, lyrics, watermarks, photography or CGI. This is original "
        "art direction. Respect facts. Portrait 9:16 composition."
    )
    role = shot_roles[role_index]
    composition = composition_treatments[role_index]
    fixed = f"Story subject: {subject}. {role} {composition} {mode_direction} {brand_direction}"

    # Scene description is the most important scene-specific input. Optional
    # reference notes, cover context and feedback are appended only when room
    # remains; none can make an otherwise valid prompt exceed the API limit.
    scene_text = raw_prompt[:420].rstrip()
    result = scene_text + ". " + fixed

    optional_parts = []
    reference_suffix = scene_visual_prompt_suffix(plan, index).strip()
    if reference_suffix:
        optional_parts.append(reference_suffix)
    cover_payoff = str((plan or {}).get("cover_payoff") or "").strip()
    if cover_payoff:
        optional_parts.append("Performance connection: " + cover_payoff[:100])
    clean_feedback = " ".join(str(feedback or "").split()).strip()
    if clean_feedback:
        optional_parts.append("additional visual direction: " + clean_feedback[:180])

    for addition in optional_parts:
        addition = " ".join(addition.split())
        remaining = 1800 - len(result) - 1
        if remaining <= 0:
            break
        if len(addition) > remaining:
            addition = addition[:remaining].rsplit(" ", 1)[0].rstrip(" ,;:")
        if addition:
            result += " " + addition

    if len(result) > 1800:
        raise PipelineError(
            f"Scene visual prompt exceeded the 1,800-character provider limit ({len(result)} characters)."
        )
    return result

def make_storyboard_preview(plan, image_paths, target):
    """Build a responsive review sheet for two to four independently editable scenes."""
    scenes = plan.get("scenes") or []
    if not 2 <= len(scenes) <= 4 or len(image_paths) != len(scenes):
        raise PipelineError("Storyboard preview requires two to four scenes and one image per scene.")
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    tile_width, tile_height = 360, 640
    columns = 3 if len(scenes) <= 3 else 2
    rows = (len(scenes) + columns - 1) // columns
    row_step = 760
    canvas_height = 900 if rows == 1 else 150 + rows * row_step + 90
    canvas = Image.new("RGB", (1280, canvas_height), (12, 16, 24))
    draw = ImageDraw.Draw(canvas)
    draw.text((44, 30), "VIOLIN PRINCE  /  STORYBOARD REVIEW",
              font=font(25), fill=(236, 204, 146))
    title = textwrap.shorten(str(plan.get("title", "Untitled story")), width=58, placeholder="…")
    draw.text((44, 76), title, font=font(36), fill=(255, 250, 242))
    for index, (scene, image_path) in enumerate(zip(scenes, image_paths)):
        row, column = divmod(index, columns)
        row_count = min(columns, len(scenes) - row * columns)
        gap = 56
        left = (1280 - (row_count * tile_width + (row_count - 1) * gap)) // 2 + column * (tile_width + gap)
        top = 150 + row * row_step
        with Image.open(image_path) as source:
            tile = ImageOps.fit(
                source.convert("RGB"), (tile_width, tile_height),
                method=Image.Resampling.LANCZOS, centering=(0.5, 0.45)
            )
        canvas.paste(tile, (left, top))
        draw.rectangle((left, top, left + tile_width - 1, top + tile_height - 1),
                       outline=(210, 185, 142), width=2)
        caption = "\n".join(textwrap.wrap(str(scene.get("caption", "")), width=28)[:2])
        caption_top = top + tile_height + 12
        draw.multiline_text((left, caption_top), f"SCENE {index + 1}  ·  {caption}",
                            font=font(16), fill=(245, 238, 226), spacing=3)
    draw.text((44, canvas_height - 38), "Visual preview · Final render follows the automated quality gates.",
              font=font(16), fill=(185, 194, 207))
    canvas.save(target, "PNG", optimize=True)
    return target


def _write_review_text(plan, target, performance_video_asset=None):
    performance_video_asset = performance_video_asset or {"available": False}
    lines = [
        "VIOLIN PRINCE — PRE-PRODUCTION STORY REVIEW",
        "",
        "AUTOMATED QUALITY GATE: Visuals proceed after source, date, freshness and channel-fit checks pass.",
        "This report preserves the narration, event dates, direct publisher sources and final-scene media status.",
        "CREATOR PERFORMANCE VIDEO: " + ("uploaded — " + str(performance_video_asset.get("filename") or "private video") if performance_video_asset.get("available") else "not uploaded — generated Scene 3 fallback will be used"),
        "",
        "TITLE: " + str(plan.get("title", "")),
        "TOPIC: " + str(plan.get("topic", "")),
        "APPROVED CHANNEL FORMAT: " + CHANNEL_BRIEF,
        "STORY TYPE: " + str(plan.get("story_type", "")),
        "COVER PERFORMANCE PAYOFF: " + str(plan.get("cover_payoff", "")),
        "SCENE VISUAL MODES: " + ", ".join(str(scene.get("visual_mode", "")) for scene in plan.get("scenes", [])),
        "VISUAL REFERENCE PROFILE: " + json.dumps(plan.get("visual_reference") or {"status": "not_supplied"}, ensure_ascii=False),
        "VISUAL REFERENCE ADAPTATION: " + str((plan.get("visual_reference") or {}).get("adaptation_note") or "Standard Violin Prince visual direction retained."),
        "HOOK: " + str(plan.get("hook", "")),
        "",
        "NARRATION:",
        str(plan.get("narration_script", "")),
        "",
        "DATE CHECK:",
        json.dumps((plan.get("quality_control") or {}).get("date_check", {}), ensure_ascii=False, indent=2),
        "",
        "SCENE PLAN:",
    ]
    for index, scene in enumerate(plan.get("scenes", []), start=1):
        lines.extend([
            f"{index}. {scene.get('caption', '')}",
            "   Visual direction: " + str(scene.get("image_prompt", "")),
        ])
    lines.extend(["", "FRESHNESS POLICY: Prefer sources within 50 hours; accept verified articles up to 168 hours old.", ""])
    lines.extend(["", "DIRECT PUBLISHER SOURCES:"])
    for index, source in enumerate(plan.get("sources", []), start=1):
        if isinstance(source, dict):
            lines.extend([
                f"{index}. {source.get('publisher_name') or source.get('publisher_domain') or 'Publisher'} — {source.get('title', '')}",
                "   Publisher domain: " + str(source.get("publisher_domain", "")),
                "   Published: " + str(source.get("published_at_utc") or source.get("date", "")),
                "   Freshness: " + str(source.get("freshness_status") or "checked in quality_control.json"),
                "   Direct article URL: " + str(source.get("url", "")),
                "   Evidence excerpt: " + str(source.get("evidence_excerpt", ""))[:900],
                "",
            ])
        else:
            lines.append(f"{index}. {source}")
    lines.extend([
        "",
        "QUALITY GATE:",
        json.dumps(plan.get("quality_control", {}), ensure_ascii=False, indent=2),
        "",
        "AUTOMATED EDITORIAL GATE:",
        "The standing Violin Prince channel format is approved in creative_direction.py.",
        "This story must pass its direct-source, date, freshness, narration and channel-fit checks.",
        "Visuals proceeds automatically only when those checks pass; failed checks stop the run.",
    ])
    Path(target).write_text("\n".join(lines) + "\n", encoding="utf-8")


def load_reusable_research():
    """Load a preserved research.json from a previous failed Prepare artifact, if supplied."""
    saved = WORK / "reuse" / "research.json"
    if not saved.is_file():
        return None
    try:
        items = json.loads(saved.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise PipelineError("The supplied previous-run research file is unreadable.") from exc
    if not isinstance(items, list) or not items:
        raise PipelineError("The supplied previous-run research file contains no headlines.")
    items = [
        item for item in items
        if isinstance(item, dict) and item.get("title") and item.get("url")
    ]
    if not items:
        raise PipelineError("The supplied previous-run research file has no usable titled article links.")
    readable_direct = [
        item for item in items
        if item.get("article_page_verified") is True
        and _story_article_eligibility(item)[0]
    ]
    if not readable_direct:
        log(
            "Preserved research artifact contains no readable direct publisher articles; "
            "discarding the stale lead-only cache and running fresh publisher discovery."
        )
        return None
    WORK.mkdir(exist_ok=True)
    (WORK / "research.json").write_text(
        json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    log(f"Reusing {len(items)} preserved research sources from an earlier run; research feeds will not be called again.")
    return items


def prepare_stage():
    """Create research, a source-audited story, narration and soundtrack; no visuals or MP4."""
    as_of = datetime.now(timezone.utc)
    claim_run()
    asset, audio = get_audio(prefer_creator_assets=False)
    performance_video_asset, _ = get_creator_performance_video(include_bytes=False)
    report("running", "Preparing sourced story, narration, violin bed and optional creator performance footage.")
    items = load_reusable_research()
    if items is None:
        items = research()
        log("Research sources collected: " + str(len(items)))
    # DISCOVER: consume the latest encrypted Phase 5 learning snapshot, then sample
    # a bounded English/Hindi/Bengali search mix before the editorial planner chooses.
    learning = recent_seo_learning()
    access_token = recent_youtube_access_token()
    discovery = seo_discover(
        profile=seo_load_profile(),
        api_key=os.environ.get("YOUTUBE_API_KEY", ""),
        access_token=access_token,
        learned_signals=learning,
        max_queries=6,
    )
    log(
        "SEO Discover prepared " + str(discovery.get("queries_sampled", 0)) +
        " live YouTube query samples; learned language groups used: " +
        str(len(discovery.get("learned_language_signals_used", []))) +
        "; learned search terms applied: " +
        str(len(discovery.get("learned_search_terms_used", []))) +
        ". Search volume is not available from this API."
    )
    plan, story_items, verified_sources = prepare_story_with_source_recovery(
        items,
        recent=recent_topics(),
        seo_context=compact_seo_discovery(discovery),
        max_candidates=2,
        as_of=as_of,
    )
    date_check = validate_story_dates(plan, as_of=as_of.date())
    if date_check["status"] != "passed":
        raise PipelineError(
            "Story date quality gate blocked this draft: " +
            " ".join(date_check.get("issues", [])) +
            " No narration or visuals were created."
        )
    plan["sources"] = [
        {
            "source_id": source.get("source_id", ""),
            "publisher_name": source.get("publisher_name") or source.get("publisher_domain", ""),
            "publisher_domain": source.get("publisher_domain", ""),
            "title": source.get("title", ""),
            "url": source.get("url", ""),
            "date": source.get("date", ""),
            "published_at_utc": source.get("published_at_utc") or article_freshness(source, as_of=as_of).get("published_at_utc", ""),
            "freshness_status": article_freshness(source, as_of=as_of).get("freshness_status"),
            "age_hours": article_freshness(source, as_of=as_of).get("age_hours"),
            "article_page_verified": source.get("article_page_verified") is True,
            "evidence_excerpt": str(source.get("evidence_text") or source.get("summary") or "")[:1400],
            "link_type": "publisher_article",
        }
        for source in verified_sources
    ]

    # Validate the selected story topic in the same three languages; this remains
    # read-only and cannot change video metadata or publication permissions.
    topic_queries = build_topic_queries(plan.get("topic") or plan.get("title"))
    topic_validation = seo_discover(
        profile=seo_load_profile(),
        api_key=os.environ.get("YOUTUBE_API_KEY", ""),
        access_token=access_token,
        learned_signals=learning,
        query_plan_override=topic_queries,
    )
    plan["seo_discovery_summary"] = {
        "status": discovery.get("status", "unavailable"),
        "queries_sampled": discovery.get("queries_sampled", 0),
        "topic_validation_status": topic_validation.get("status", "unavailable"),
        "topic_validation_queries_sampled": topic_validation.get("queries_sampled", 0),
        "learned_language_groups_used": len(discovery.get("learned_language_signals_used", [])),
        "learned_search_terms_applied": len(discovery.get("learned_search_terms_used", [])),
        "region_code": discovery.get("region_code", "IN"),
        "search_volume": None,
    }
    plan["seo_learning_snapshot"] = {
        "captured_at": (learning or {}).get("captured_at"),
        "sample_count": (learning or {}).get("sample_count", 0),
        "learning_ready": bool((learning or {}).get("learning_ready")),
    }
    plan["quality_control"] = build_story_quality_report(plan, verified_sources, date_check, as_of=as_of)
    plan["channel_fit"] = channel_fit_report(plan)
    plan["quality_control"]["channel_fit"] = plan["channel_fit"]
    plan["quality_control"]["creative_direction_version"] = CREATIVE_DIRECTION_VERSION
    if plan["quality_control"]["status"] != "passed":
        raise PipelineError("Story quality-control report did not pass. No narration or visuals were created.")
    topic, title = str(plan.get("topic", "")), str(plan.get("title", "Violin Prince Short"))
    from voiceover import synthesize_voiceover
    narration_path, narration_info = synthesize_voiceover(
        plan["narration_script"], OUT / "narration.wav"
    )
    paths = _package_paths()
    paths["audio"].write_bytes(audio)
    shutil.copy2(narration_path, paths["narration"])
    paths["plan"].write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    paths["research"].write_text(json.dumps(story_items, ensure_ascii=False, indent=2), encoding="utf-8")
    paths["quality_control"].write_text(
        json.dumps(plan["quality_control"], ensure_ascii=False, indent=2), encoding="utf-8"
    )
    paths["metadata"].write_text(json.dumps({
        "schema_version": 3,
        "prepared_run_id": RUN_ID,
        "asset": asset,
        "performance_video": performance_video_asset,
        "narration_info": narration_info,
        "topic": topic,
        "title": title,
        "prepared_at": as_of.isoformat(),
        "stage": "prepared",
        "story_review": {
            "status": "awaiting_automated_quality_gates",
            "approved": False,
            "approved_at": None,
            "approval_method": None,
        },
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    _write_review_text(plan, PACKAGE / "review.txt", performance_video_asset)
    log(
        "Story quality control passed: " +
        str(plan["quality_control"]["verified_source_count"]) +
        " direct publisher sources across independent domains; date checks passed."
    )
    log("Prepared package saved. Evidence and channel-fit checks passed; Visuals can proceed automatically.")
    report("prepared", "Source-audited story package passed the automated editorial gates; Visuals can proceed.", topic, title,
           metadata={"stage": "prepared", "story_review": "awaiting_automated_quality_gates",
                     "verified_sources": len(verified_sources), "date_check": "passed"})
    return 0


def visuals_stage(feedback=""):
    """Stop before package work until an approved illustration provider exists."""
    del feedback
    require_approved_illustration_provider()


def render_stage():
    """Assemble a quality-gated visual package without calling any AI service."""
    plan, metadata, narration_info, paths, image_paths = _read_package(require_images=True)
    if metadata.get("story_review", {}).get("approved") is not True:
        raise PipelineError("Render blocked: automated editorial quality gates did not approve this story.")
    topic = str(plan.get("topic", ""))
    title = str(plan.get("title", "Violin Prince Short"))
    audio = paths["audio"].read_bytes()
    if len(audio) < 4096:
        raise PipelineError("Prepared soundtrack is missing or unexpectedly small.")
    log("Rendering from the saved package and locally supplied media, if any.")
    active_audio_asset = metadata.get("asset", {})
    audio_source = str(active_audio_asset.get("audio_source", "generated_ambient_fallback"))
    private_audio_asset, private_audio_bytes = get_audio(
        prefer_creator_assets=True, allow_fallback=False
    )
    if private_audio_bytes:
        audio = private_audio_bytes
        active_audio_asset = private_audio_asset
        audio_source = str(private_audio_asset.get("audio_source", "uploaded_recording"))
        log("Using the rights-confirmed private audio asset for the final mix.")
    performance_video_asset = metadata.get("performance_video") or {"available": False}
    performance_video_path = None
    if performance_video_asset.get("available"):
        fetched_video_asset, video_bytes = get_creator_performance_video(
            include_bytes=True, asset_id=performance_video_asset.get("id")
        )
        private_media_dir = WORK / "private-media"
        private_media_dir.mkdir(parents=True, exist_ok=True)
        video_suffix = Path(fetched_video_asset.get("filename") or "creator-performance.mp4").suffix.lower()
        if video_suffix not in PERFORMANCE_VIDEO_EXTENSIONS:
            raise PipelineError("The downloaded creator performance video has an unsupported extension.")
        performance_video_path = private_media_dir / ("creator-performance" + video_suffix)
        performance_video_path.write_bytes(video_bytes)
    if not audio_source:
        audio_source = "generated_ambient_fallback"
    path, video_quality = render(
        plan, audio, paths["narration"], narration_info,
        image_paths=image_paths, audio_source=audio_source,
        performance_video_path=performance_video_path,
    )
    stored = upload(path)
    from publisher import publish_all
    publish_result = publish_all(path, stored.get("media_url", ""), plan)
    has_publication = bool(publish_result.get("results"))
    final_status = "published" if has_publication and publish_result.get("all_succeeded") else (
        "partially_published" if has_publication else "rendered"
    )
    output_metadata = {
        "run_id": RUN_ID, "topic": topic, "title": title,
        "quality_control": plan.get("quality_control", {}),
        "story_review": metadata.get("story_review", {}),
        "hook": plan.get("hook", ""), "description": plan.get("description", ""),
        "hashtags": plan.get("hashtags", []),
        "narration_script": plan.get("narration_script", ""),
        "narrative_style": plan.get("narrative_style", "documentary"),
        "narration": narration_info, "video_quality": video_quality,
        "captions": [scene["caption"] for scene in plan["scenes"]],
        "sources": plan.get("sources", []),
        "audio_asset": active_audio_asset.get("filename", paths["audio"].name),
        "performance_video_asset": {
            key: value for key, value in performance_video_asset.items()
            if key in ("id", "filename", "size_bytes", "content_type", "available", "source")
        },
        "audio_source": audio_source,
        "audio_license": active_audio_asset.get("license", ""),
        "audio_source_library": active_audio_asset.get("source_library", ""),
        "audio_attribution": active_audio_asset.get("attribution", ""),
        "duration_seconds": 24, "format": "9:16",
        "publishing_status": final_status, "publish_results": publish_result,
        "output_key": stored.get("object_key"), "prepared_run_id": metadata.get("prepared_run_id"),
        "visuals_run_id": metadata.get("visuals_run_id"),
    }
    (OUT / "metadata.json").write_text(
        json.dumps(output_metadata, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    report(final_status, "Production complete. " + json.dumps(publish_result, ensure_ascii=False)[:650],
           topic, title, stored.get("object_key", ""), stored.get("media_url", ""), output_metadata)
    analytics_result = {
        "connected": False,
        "reason": "external_media_service_removed",
        "message": "Analytics upload is not configured; use the separate read-only analytics workflow."
    }
    (OUT / "analytics.json").write_text(
        json.dumps(analytics_result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return 0


def main(stage="full", visual_feedback=""):
    try:
        from voiceover import require_approved_own_voice
        require_approved_own_voice()
        if stage == "prepare":
            require_approved_text_provider()
        elif stage == "visuals":
            require_approved_illustration_provider()
        elif stage == "full":
            require_approved_text_provider()
            require_approved_illustration_provider()
        WORK.mkdir(exist_ok=True)
        OUT.mkdir(exist_ok=True)
        if stage == "prepare":
            return prepare_stage()
        if stage == "visuals":
            return visuals_stage(visual_feedback)
        if stage == "render":
            return render_stage()
        if stage == "full":
            # One-click mode: keep each successful intermediate package before
            # continuing, so later failures never force the earlier stages to repeat.
            if prepare_stage() != 0:
                return 1
            if visuals_stage(visual_feedback) != 0:
                return 1
            return render_stage()
        raise PipelineError("Unknown pipeline stage: " + str(stage))
    except Exception as exc:
        log("Stopped safely: " + str(exc))
        report("failed", str(exc))
        return 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Violin Prince staged short-video pipeline")
    parser.add_argument(
        "--stage", choices=("full", "prepare", "visuals", "render"), default="full",
        help="prepare story/audio, generate visuals from a saved package, or render without AI calls"
    )
    args = parser.parse_args()
    try:
        exit_code = main(stage=args.stage, visual_feedback=os.environ.get("VISUAL_FEEDBACK", ""))
    except Exception as exc:
        log("Stopped safely: " + str(exc))
        report("failed", str(exc))
        exit_code = 1
    sys.exit(exit_code)

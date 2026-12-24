from urllib.parse import parse_qs, urlparse

from langchain_core.documents import Document
from youtube_transcript_api import YouTubeTranscriptApi

from ingestion.cache import get_cached_transcript, save_transcript_cache


def extract_video_id(video_url: str) -> str:
    """Extract the YouTube video ID from watch, youtu.be, or shorts URLs."""
    parsed = urlparse(video_url)
    host = (parsed.hostname or "").lower()

    if host in {"youtu.be", "www.youtu.be"}:
        return parsed.path.lstrip("/").split("/")[0]

    if host == "youtube.com" or host.endswith(".youtube.com"):
        if parsed.path.startswith("/shorts/"):
            parts = parsed.path.split("/")
            return parts[2] if len(parts) > 2 else ""
        return parse_qs(parsed.query).get("v", [""])[0]

    raise ValueError("Invalid YouTube URL")


def load_youtube_transcript(video_url: str):
    """Load transcript segments from local cache or fetch from YouTube."""
    video_id = extract_video_id(video_url)
    if not video_id:
        raise ValueError("Invalid YouTube URL")

    language = "en-hi"

    cached_segments = get_cached_transcript(video_id, language)
    if cached_segments is not None:
        print("Transcript cache hit!")
        return video_id, cached_segments

    print("Transcript cache miss. Fetching from YouTube...")

    api = YouTubeTranscriptApi()
    transcript = api.fetch(video_id, languages=["en", "hi"])
    segments = transcript.to_raw_data()

    if not segments:
        raise ValueError("No transcript found.")

    save_transcript_cache(video_id, language, segments)
    return video_id, segments


def load_youtube_documents(video_url: str) -> list[Document]:
    """Convert raw transcript segments into timestamped LangChain Documents."""
    video_id, segments = load_youtube_transcript(video_url)

    documents = []
    for segment in segments:
        start = float(segment["start"])
        documents.append(
            Document(
                page_content=segment["text"],
                metadata={
                    "video_id": video_id,
                    "start_time": start,
                    "end_time": float(start + segment["duration"]),
                    "source": video_url,
                },
            )
        )

    return documents

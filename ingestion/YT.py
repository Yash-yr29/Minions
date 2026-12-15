from urllib.parse import urlparse, parse_qs
from youtube_transcript_api import YouTubeTranscriptApi


def extract_video_id(video_url: str) -> str:            ## EXTRAT THE vedio ID 
    parsed = urlparse(video_url)

    if parsed.hostname in {"youtu.be", "www.youtu.be"}:
        return parsed.path.lstrip("/")

    if parsed.hostname and parsed.hostname.endswith("youtube.com"):
        return parse_qs(parsed.query).get("v", [""])[0]

    raise ValueError("Invalid YouTube URL")


def load_youtube_transcript(video_url: str):           ### EXTRACT THE Trancipt of vedioo !!
    video_id = extract_video_id(video_url)

    api = YouTubeTranscriptApi()
    transcript = api.fetch(video_id, languages=["en", "hi"])

    segments = transcript.to_raw_data()

    if not segments:
        raise ValueError("No transcript found.")

    return video_id, segments



from langchain_core.documents import Document


def load_youtube_documents(video_url: str) -> list[Document]:           ## LOad the data - in RAG pipeline !!!
 
    video_id, segments = load_youtube_transcript(video_url)

    documents = []

    for segment in segments:
        documents.append(
            Document(
                page_content=segment["text"],
                metadata={
                    "video_id": video_id,
                    "start_time": float(segment["start"]),
                    "end_time": float(
                        segment["start"] + segment["duration"]
                    ),
                    "source": video_url
                }
            )
        )

    return documents

from youtube_transcript_api import YouTubeTranscriptApi

from ingestion.cache import (
    get_cached_transcript,
    save_transcript_cache
)


def load_youtube_transcript(video_url: str):

    video_id = extract_video_id(video_url)
    language = "en-hi"

    # 1. Check cache
    cached_segments = get_cached_transcript(
        video_id,
        language
    )

    if cached_segments is not None:
        print("Transcript cache hit!")
        return video_id, cached_segments

    # 2. Fetch from YouTube if cache is missing
    print("Transcript cache miss. Fetching from YouTube...")

    api = YouTubeTranscriptApi()

    transcript = api.fetch(
        video_id,
        languages=["en", "hi"]
    )

    segments = transcript.to_raw_data()

    if not segments:
        raise ValueError("No transcript found.")

    # 3. Save transcript
    save_transcript_cache(
        video_id,
        language,
        segments
    )

    return video_id, segments
import json
from pathlib import Path


CACHE_DIR = Path("cache/transcripts")


def get_cached_transcript(video_id: str, language: str):
    cache_file = CACHE_DIR / f"{video_id}_{language}.json"

    if not cache_file.exists():
        return None

    with cache_file.open("r", encoding="utf-8") as file:
        return json.load(file)


def save_transcript_cache(
    video_id: str,
    language: str,
    segments: list
):
    CACHE_DIR.mkdir(parents=True, exist_ok=True)

    cache_file = CACHE_DIR / f"{video_id}_{language}.json"
    temp_file = cache_file.with_suffix(".tmp")

    with temp_file.open("w", encoding="utf-8") as file:
        json.dump(segments, file, ensure_ascii=False, indent=2)

    temp_file.replace(cache_file)
import hashlib

def generate_document_id(video_id, chunk_index, content):
    unique_content = (
        f"{video_id}|{chunk_index}|{content.strip()}"
    )

    return hashlib.sha256(
        unique_content.encode("utf-8")
    ).hexdigest()
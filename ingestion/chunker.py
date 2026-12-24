from langchain_core.documents import Document


def _boundary_overlap(text: str, overlap_chars: int) -> str:
    """Take up to overlap_chars from the end of text without cutting a word in half."""
    if overlap_chars <= 0 or len(text) <= overlap_chars:
        return text
    snippet = text[-overlap_chars:]
    first_space = snippet.find(" ")
    if first_space != -1 and first_space < len(snippet) - 1:
        return snippet[first_space + 1 :].lstrip()
    return snippet


def _overlap_start_time(segment_spans, overlap_len: int, prev_start, incoming_start):
    """Find the timestamp corresponding to the start of the overlap window."""
    if overlap_len <= 0 or not segment_spans:
        return incoming_start

    acc = 0
    chosen_start = segment_spans[-1][0]
    for seg_start, seg_len in reversed(segment_spans):
        acc += seg_len + (1 if acc > 0 else 0)
        chosen_start = seg_start
        if acc >= overlap_len:
            break

    # Ensure start_time progresses when rolling forward past a single long segment
    if prev_start is not None and chosen_start == prev_start and incoming_start is not None:
        return incoming_start
    return chosen_start


def split_documents(
    docs,
    chunk_size=1000,
    chunk_overlap=200,
):
    chunks = []
    current_parts = []
    current_spans = []  # (start_time, text_length) for segments in current chunk
    current_length = 0
    current_metadata = {}

    for doc in docs:
        text = doc.page_content.strip()
        if not text:
            continue

        seg_start = doc.metadata.get("start_time")
        seg_end = doc.metadata.get("end_time", seg_start)
        separator_length = 1 if current_parts else 0

        if current_parts and (current_length + separator_length + len(text) > chunk_size):
            chunk_text = " ".join(current_parts)
            prev_start = current_metadata.get("start_time")

            chunks.append(
                Document(
                    page_content=chunk_text,
                    metadata=docs_metadata(current_metadata),
                )
            )

            overlap_text = _boundary_overlap(chunk_text, chunk_overlap)
            next_start = _overlap_start_time(
                current_spans,
                len(overlap_text),
                prev_start,
                seg_start,
            )

            current_parts = [overlap_text] if overlap_text else []
            current_length = len(overlap_text)
            current_spans = [(next_start, len(overlap_text))] if overlap_text else []
            current_metadata = dict(doc.metadata)
            current_metadata["start_time"] = next_start
            current_metadata["end_time"] = seg_end
        elif not current_parts:
            current_metadata = dict(doc.metadata)

        current_parts.append(text)
        current_spans.append((seg_start, len(text)))
        current_length += (1 if len(current_parts) > 1 else 0) + len(text)

        current_metadata["end_time"] = doc.metadata.get(
            "end_time",
            current_metadata.get("end_time"),
        )

    if current_parts:
        chunks.append(
            Document(
                page_content=" ".join(current_parts),
                metadata=dict(current_metadata),
            )
        )

    return chunks


def docs_metadata(metadata):
    return dict(metadata)

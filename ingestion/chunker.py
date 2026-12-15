
from langchain_core.documents import Document


def split_documents(
    docs,
    chunk_size=1000,
    chunk_overlap=200
):
    chunks = []
    current_parts = []
    current_length = 0

    for doc in docs:
        text = doc.page_content.strip()

        if not text:
            continue

        # Account for the space between transcript segments
        separator_length = 1 if current_parts else 0

        # If adding this segment exceeds the target,
        # save the current chunk first.
        if current_parts and (
            current_length + separator_length + len(text) > chunk_size
        ):
            chunk_text = " ".join(current_parts)

            chunks.append(
                Document(
                    page_content=chunk_text,
                    metadata={
                        **docs_metadata(current_metadata),
                    }
                )
            )

            # Keep the last 200 characters as overlap.
            overlap_text = chunk_text[-chunk_overlap:]

            current_parts = [overlap_text]
            current_length = len(overlap_text)

            current_metadata = {
                **current_metadata,
            }

        elif not current_parts:
            current_metadata = dict(doc.metadata)

        current_parts.append(text)
        current_length += separator_length + len(text)

        # Update the end timestamp to the latest segment.
        current_metadata["end_time"] = doc.metadata.get(
            "end_time",
            current_metadata.get("end_time")
        )

    # Store the final remaining chunk.
    if current_parts:
        chunks.append(
            Document(
                page_content=" ".join(current_parts),
                metadata=dict(current_metadata)
            )
        )

    return chunks


def docs_metadata(metadata):
    return dict(metadata)

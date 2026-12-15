from langchain_chroma import Chroma
from vectorstore.document_ids import generate_document_id


def create_vectorstore(embedding_model):

    return Chroma(
        collection_name="youtube_rag",
        embedding_function=embedding_model,
        persist_directory="./chroma_db"
    )

def store_video_chunks(vectorstore, chunks, video_id, batch_size=50):

    existing = vectorstore.get(
        where={"video_id": video_id},
        include=["metadatas"]
    )

    existing_ids = set(existing["ids"])

    ids = []
    for index, chunk in enumerate(chunks):
        chunk.metadata["video_id"] = video_id

        doc_id = generate_document_id(
            video_id,
            index,
            chunk.page_content
        )
        ids.append(doc_id)

    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate chunk IDs detected!")

    new_documents = []
    new_ids = []

    for chunk, doc_id in zip(chunks, ids):
        if doc_id not in existing_ids:
            new_documents.append(chunk)
            new_ids.append(doc_id)

    for i in range(0, len(new_documents), batch_size):
        batch_docs = new_documents[i:i + batch_size]
        batch_ids = new_ids[i:i + batch_size]

        vectorstore.add_documents(
            documents=batch_docs,
            ids=batch_ids
        )

        print(
            f"Stored {min(i + batch_size, len(new_documents))}"
            f"/{len(new_documents)} new chunks"
        )

    return {
        "added": len(new_documents),
        "skipped": len(chunks) - len(new_documents),
        "total": len(chunks)
    }
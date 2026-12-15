from langchain_chroma import Chroma
from langchain_core.documents import Document
from embeddings.embed_model import get_embedding_model

embedding_model = get_embedding_model()

docs = [
    Document(
        page_content=f"Machine learning test sentence number {i}",
        metadata={"index": i}
    )
    for i in range(1069)
]

vectorstore = Chroma(
    collection_name="chroma_batch_test",
    embedding_function=embedding_model,
    persist_directory="./test_chroma_batch_db"
)

batch_size = 50

for i in range(0, len(docs), batch_size):
    batch = docs[i:i + batch_size]

    vectorstore.add_documents(batch)

    print(f"Stored: {min(i + batch_size, len(docs))}/{len(docs)}")

print("Total stored:", vectorstore._collection.count())
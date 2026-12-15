
from dotenv import load_dotenv
import os

from langchain_core.runnables import RunnableParallel
from langchain_core.output_parsers import StrOutputParser
from langchain_community.document_loaders import PyPDFLoader
from langchain_text_splitters import TextSplitter
from langchain_chroma import Chroma
from langchain_community.retrievers import WikipediaRetriever
from langchain_core.prompts import PromptTemplate
from langchain_openai import OpenAI

from ingestion.YT import load_youtube_documents, extract_video_id
from ingestion.chunker import split_documents

from embeddings.embed_model import get_embedding_model

from vectorstore.chroma_store import (
    create_vectorstore,
    store_video_chunks
)


# STEP 1: Load environment variables
load_dotenv()
api = os.getenv("OPENROUTER_API_KEY")

llm = OpenAI(
    model="openrouter/auto",
    base_url="https://openrouter.ai/api/v1",
    api_key=api
)


# STEP 2: Get YouTube URL and extract video ID
video_url = input("Enter YouTube URL: ")

video_id = extract_video_id(video_url)

# STEP 3: Load transcript
docs = load_youtube_documents(video_url)

print("Documents loaded:", len(docs))


# STEP 4: Split documents into chunks
chunks = split_documents(docs)

print("Total chunks:", len(chunks))


# STEP 5: Initialize embedding model
embedding_model = get_embedding_model()


# STEP 6: Connect to persistent ChromaDB
vectorstore = create_vectorstore(embedding_model)


# STEP 7: Store chunks in batches with stable IDs
stats = store_video_chunks(
    vectorstore=vectorstore,
    chunks=chunks,
    video_id=video_id,
    batch_size=50
)

print("\nIndexing completed!")
print("Storage statistics:", stats)

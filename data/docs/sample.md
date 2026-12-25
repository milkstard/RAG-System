# Sample document

The RAG-System project stores document chunks in ChromaDB and answers questions with a local
Gemma model served by Ollama. Embeddings are produced by EmbeddingGemma.
Re-ingesting an unchanged file is a no-op because each source is tracked by its content hash.

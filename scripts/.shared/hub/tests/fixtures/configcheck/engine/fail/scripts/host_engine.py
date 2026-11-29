"""Synthetic engine: OLLAMA_HOST used as a URL with no scheme check."""
import os

HOST = os.environ.get("OLLAMA_HOST", "127.0.0.1:11434")
URL = HOST + "/api/generate"
OPTIONS = {"num_ctx": 2048}

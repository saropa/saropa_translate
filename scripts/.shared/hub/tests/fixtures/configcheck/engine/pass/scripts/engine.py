"""Synthetic engine: OLLAMA_HOST with a scheme, num_ctx set, serve behind a prompt."""
import os
import subprocess

HOST = os.environ.get("OLLAMA_HOST", "http://localhost:11434")
if not HOST.startswith(("http://", "https://")):
    HOST = "http://" + HOST
URL = HOST + "/api/chat"
OPTIONS = {"num_ctx": 2048}


def ensure_running():
    if input("Start ollama serve now? [y/N] ").strip().lower() == "y":
        subprocess.run(["ollama", "serve"], check=False)

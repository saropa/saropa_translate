"""Synthetic engine: literal URL, no context size, starts the daemon by itself."""
import subprocess
import urllib.request

URL = "http://localhost:11434/api/chat"


def start():
    subprocess.Popen(["ollama", "serve"])


def send(body):
    return urllib.request.urlopen(URL, body)

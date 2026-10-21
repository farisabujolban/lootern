"""Loopback development entry point with interactive API documentation enabled."""

from .factory import create_app

app = create_app(enable_docs=True)

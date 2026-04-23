"""
api/index.py - Vercel serverless entry point for CoinSmith.

Vercel looks for `app` in this module and serves it as a WSGI application.
The Flask app is imported from coinsmith.web.app where all routes are defined.
"""

import sys
import os

# Ensure the repo root is on the path so `coinsmith` package is importable
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from coinsmith.web.app import app  # noqa: F401 — Vercel uses `app` as the WSGI handler

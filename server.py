#!/usr/bin/env python3
"""Local entry point: `python3 server.py` then open http://127.0.0.1:8000"""
import logging

from marketmate.app import create_app
from marketmate.config import Config

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    config = Config()
    print(f"MarketMate is ready at http://{config.host}:{config.port}")
    print("AI mode: Gemini refinement on top of rule-based engine" if config.ai_enabled
          else "AI mode: rule-based engine (set GEMINI_API_KEY to add Gemini wording)")
    create_app(config).run(host=config.host, port=config.port, debug=False, threaded=True)

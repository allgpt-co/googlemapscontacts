#!/usr/bin/env python3
"""
ONE-CLICK LAUNCHER
==================
Just run: python3 run.py

Opens the web UI at http://localhost:5000
Everything runs from the browser — no terminal commands needed.
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from database import init_db
from web_ui.app import app

if __name__ == '__main__':
    print()
    print("=" * 55)
    print("  Healthcare Facility Discovery Platform")
    print("=" * 55)
    print()
    print("  Initializing database...")
    init_db()
    print("  Database ready.")
    print()
    print("  Open in your browser:")
    print("  http://localhost:5000")
    print()
    print("  Press Ctrl+C to stop")
    print("=" * 55)
    print()
    app.run(host='0.0.0.0', port=5000, debug=False)

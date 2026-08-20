#!/usr/bin/env bash
# Convenience launcher: activates the venv (if present) and starts Streamlit.
set -e

if [ -d ".venv" ]; then
    source .venv/bin/activate
fi

streamlit run app.py

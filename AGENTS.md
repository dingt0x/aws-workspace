# Project Instructions

This file migrates the project-level working memory from Kiro into Codex.

## Python Environment

- Always use the project's local virtual environment at `.venv` when running Python scripts.
- Example: `.venv/bin/python script.py`
- When installing dependencies, prefer `uv` instead of `pip`.
- Examples: `uv add <package>` or `uv pip install <package>`

## AWS Configuration

- Use `cn-northwest-1` as the default AWS region unless the user explicitly asks for a different one.

## Temporary Scripts

- Store temporary generated scripts in a subdirectory of the current workspace named with the current date.
- Directory format: `YYYY-MM-DD/`
- Example: `2026-03-23/`
- Before creating a temporary script, check whether that day's directory already exists and create it if needed.

## Documentation

- Store generated documentation using the same date-based directory rule as temporary scripts.

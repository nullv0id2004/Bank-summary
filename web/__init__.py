"""Web frontend backend for the Bank Statement Summarizer.

A thin FastAPI layer over the existing ``src/pipeline.py``. It accepts an upload,
runs the identical CLI pipeline in a background worker (emitting per-stage
progress), renders the same 3-sheet workbook + JSON, and exposes the canonical
result as JSON for the React frontend to display.
"""

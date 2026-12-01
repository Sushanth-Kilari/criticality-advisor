"""Criticality-Aware AI Automation Advisor.

Plain code makes the safety decisions (criticality, the permitted automation level, which actions are never autonomous); Gemini, through LangChain,
only explains and tailors the analysis inside those limits. Entry points: `python -m app` (the command line, `app/cli.py`) and
`uvicorn app.main:app` (the web application). Where to start reading: `app/service.py` (one analysis end to end), `app/policy.py` (the
deterministic decisions), `app/llm.py` (the only code that talks to Gemini) and `docs/ARCHITECTURE.md`.
"""

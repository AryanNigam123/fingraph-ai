#!/usr/bin/env bash
set -e
uvicorn fingraph.api:app --host 0.0.0.0 --port 8000 &
exec streamlit run ui/streamlit_app.py --server.port "${PORT:-7860}" --server.address 0.0.0.0 \
  --server.enableCORS false --server.enableXsrfProtection false --server.headless true

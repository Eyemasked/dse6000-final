"""Cloud Run / gunicorn entry point (see Dockerfile: `gunicorn main:server`).

The dashboard itself is inflation_dashboard_v7.py; run `python fetch_dashboard_data.py`
before building the container so data/ holds the BLS CSVs.
"""
from inflation_dashboard_v7 import app, server  # noqa: F401  (gunicorn looks up `server`)

if __name__ == '__main__':
    app.run(debug=False, host='127.0.0.1', port=8057)

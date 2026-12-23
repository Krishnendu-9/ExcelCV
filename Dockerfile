# ExcelCV application image: one Streamlit process. docker-compose.yml runs several of
# these behind HAProxy; see deploy/haproxy.cfg.
FROM python:3.13-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PLAYWRIGHT_BROWSERS_PATH=/opt/playwright

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt \
    # Playwright's bundled Node needs libatomic, which the slim image leaves out.
    && apt-get update && apt-get install -y --no-install-recommends libatomic1 \
    # Headless Chromium for the resume builder's PDF export, with its system libraries.
    && python -m playwright install --with-deps chromium \
    && rm -rf /var/lib/apt/lists/*

# Run as an unprivileged user: a bug in the app cannot write to its own code.
RUN useradd --create-home --uid 10001 appuser
COPY --chown=root:root . .
RUN mkdir -p /app/data && chown appuser /app/data
USER appuser

EXPOSE 8501

HEALTHCHECK --interval=15s --timeout=5s --start-period=30s --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8501/_stcore/health', timeout=4).status == 200 else 1)"

CMD ["python", "-m", "streamlit", "run", "app.py", \
     "--server.address=0.0.0.0", "--server.port=8501", "--server.headless=true"]

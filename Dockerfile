FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt \
    && useradd --create-home --uid 10001 appuser \
    && mkdir -p /app/.data && chown appuser:appuser /app/.data
COPY --chown=appuser:appuser crypto ./crypto
COPY --chown=appuser:appuser backend ./backend
COPY --chown=appuser:appuser dashboard ./dashboard
COPY --chown=appuser:appuser producers ./producers
COPY --chown=appuser:appuser consumers ./consumers
COPY --chown=appuser:appuser db ./db
COPY --chown=appuser:appuser scripts ./scripts
USER appuser
EXPOSE 8000 8501
CMD ["python", "-m", "uvicorn", "backend.app:app", "--host", "0.0.0.0", "--port", "8000", "--timeout-graceful-shutdown", "8"]

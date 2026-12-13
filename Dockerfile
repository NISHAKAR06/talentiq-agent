FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TALENTIQ_DB_PATH=/app/data/talentiq.db

WORKDIR /app

RUN addgroup --system talentiq && adduser --system --ingroup talentiq talentiq

COPY requirements.txt pyproject.toml README.md ./
COPY src/ ./src/

RUN pip install --no-cache-dir -r requirements.txt && \
    pip install --no-cache-dir --no-deps . && \
    mkdir -p /app/data && \
    chown -R talentiq:talentiq /app

USER talentiq

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=3)"

CMD ["uvicorn", "talentiq.web.app:app", "--host", "0.0.0.0", "--port", "8000"]


FROM python:3.11-slim

WORKDIR /app
ENV PYTHONPATH=/app \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# System dependencies + fonts for WeasyPrint (ensures ₹ Rupee glyph & crisp typography)
RUN apt-get update && apt-get install -y --no-install-recommends \
    libpango-1.0-0 \
    libpangoft2-1.0-0 \
    libharfbuzz0b \
    libffi-dev \
    fonts-liberation \
    fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

# Install production Python packages only (no dev/test deps in prod image)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Create non-root user and setup writable directories
RUN groupadd -g 1000 appuser && \
    useradd -u 1000 -g appuser -d /app -s /bin/bash appuser && \
    mkdir -p /app/uploads/homework /tmp/sms_pdf_cache && \
    chown -R appuser:appuser /app /tmp/sms_pdf_cache

# Copy all backend code
COPY --chown=appuser:appuser . .

USER appuser

# Single worker by default keeps in-memory job_store/caches consistent (FastAPI is async;
# WeasyPrint renders in a separate multiprocessing pool). --proxy-headers lets rate limits
# and audit logs see real client IPs from Nginx.
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers ${WEB_CONCURRENCY:-1} --proxy-headers --forwarded-allow-ips=${FORWARDED_ALLOW_IPS:-*}"]

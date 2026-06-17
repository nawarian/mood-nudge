# Mood Nudge bot — single-stage Python slim image.
FROM python:3.12-slim

# Faster, cleaner Python in containers.
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONPATH=/app/src

WORKDIR /app

# Install dependencies first so the layer is cached across code changes.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Application code.
COPY src/ ./src/

# SQLite lives on a mounted volume (see docker-compose.yml); default path matches.
ENV DB_PATH=/data/mood.db

CMD ["python", "-m", "moodnudge.bot"]

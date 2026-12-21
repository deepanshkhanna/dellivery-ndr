FROM python:3.12-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends gosu \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --uid 10001 --create-home pilot \
    && install -d -m 0750 -o pilot -g pilot /app/data
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
ENV PORT=8000 DATABASE_PATH=/app/data/pilot.sqlite3 PYTHONUNBUFFERED=1
EXPOSE 8000
ENTRYPOINT ["/bin/sh", "/app/scripts/docker-entrypoint.sh"]
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s CMD python -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:'+os.environ.get('PORT','8000')+'/health',timeout=4).close()"

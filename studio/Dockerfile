# Студия «Без сказок»: веб-панель, API, MCP-вход для Claude и движок процессов (23.12: то, что раньше вёл n8n)
FROM node:26-slim AS node
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1
WORKDIR /srv
COPY requirements.txt .
RUN pip install -r requirements.txt
# Код узлов процессов исполняет Node той же версии, что в n8n на сервере (app/flow/box.js). Не запустился — сборка падает, работает прежняя Студия
RUN apt-get update -q && apt-get install -y -q --no-install-recommends libatomic1 && rm -rf /var/lib/apt/lists/*
COPY --from=node /usr/local/bin/node /usr/local/bin/node
RUN node -e "structuredClone({}); require('readline')" && node --version
COPY app ./app
COPY web ./web
RUN useradd -r -u 10001 studio && chown -R studio /srv
USER studio
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=10s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4)"
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*", "--timeout-graceful-shutdown", "8"]

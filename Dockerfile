# syntax=docker/dockerfile:1
# One image for the app, the worker and (target "simulator") the demo simulator.
# Base images are passed in from versions.env by the Makefile, Compose and CI.
ARG PYTHON_IMAGE=python:3.12.16-slim-trixie
ARG NODE_IMAGE=node:22.23.5-trixie

FROM ${NODE_IMAGE} AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
RUN npm run build

FROM ${PYTHON_IMAGE} AS base
ENV PYTHONPATH=/srv PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN apt-get update \
 && apt-get install -y --no-install-recommends tesseract-ocr libgl1 \
 && rm -rf /var/lib/apt/lists/* \
 && useradd --create-home --uid 10001 docchase
WORKDIR /srv
COPY requirements.txt requirements-cloud.txt requirements-voice.txt ./
ARG WITH_CLOUD=false
ARG WITH_VOICE=false
RUN pip install -r requirements.txt \
 && python -m spacy download en_core_web_sm \
 && if [ "$WITH_CLOUD" = "true" ]; then pip install -r requirements-cloud.txt; fi \
 && if [ "$WITH_VOICE" = "true" ]; then pip install -r requirements-voice.txt; fi

FROM base AS app
COPY alembic.ini ./
COPY migrations/ migrations/
COPY config/ config/
COPY simulator/scenarios/ simulator/scenarios/
COPY app/ app/
COPY --from=web /web/dist web/dist
RUN mkdir -p /srv/data && chown docchase /srv/data
USER docchase
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=3s --retries=5 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health')"
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.api.main:app --host 0.0.0.0 --port 8000 --proxy-headers"]

FROM base AS simulator
RUN pip install reportlab==5.1.3 faker==40.69.0 numpy==2.4.6
COPY config/ config/
COPY app/ app/
COPY evals/ evals/
COPY simulator/ simulator/
USER docchase
EXPOSE 8090
CMD ["uvicorn", "simulator.server:app", "--host", "0.0.0.0", "--port", "8090"]

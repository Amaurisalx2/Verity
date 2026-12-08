# Verity: API and viewer in one image. The code sandbox needs a Docker daemon and is NOT available inside this image
# unless the host's Docker socket is mounted (see docs/DEPLOY.md); without it supplied code is reported as not executed.
FROM node:22-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONUTF8=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
COPY config ./config
# editable: the app finds config/ and web/dist next to src/ (it resolves them relative to the source tree)
RUN pip install -e ".[postgres]"
COPY --from=web /web/dist ./web/dist
RUN useradd --create-home verity && mkdir -p /data/runs /data/input && chown -R verity /data /app
USER verity
VOLUME ["/data"]
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --retries=3 CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8000/api/health')"
CMD ["sei", "serve", "--runs", "/data/runs", "--host", "0.0.0.0", "--port", "8000", "--input-root", "/data/input"]

# The local mock identity provider (the template's 11-local-development.md). Never deployed.
# Published to GitHub Container Registry (README); each application mounts its permissions and
# people file and sets MOCK_IDP_CONFIG to it (README).

FROM ghcr.io/astral-sh/uv:0.13.15@sha256:9e1afff0fa28872489c48436636abdb8b81f1a7cb4ad2052e73cb28b834f0027 AS uv

FROM python:3.13-slim-bookworm@sha256:f0fa218d5b06f9b9235024fa061cde2cb141f726de52134471053d2d9b5324a3 AS build
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/opt/venv
WORKDIR /app
COPY pyproject.toml uv.lock ./
# On a network that re-signs encrypted traffic, a local build passes the machine's full certificate
# bundle as the optional corporate_ca secret, as the template's API image does
# (20-api-scaffold.md). The release build passes none. A secret mount is in no image layer.
RUN --mount=type=secret,id=corporate_ca,required=false \
    if [ -f /run/secrets/corporate_ca ]; then export SSL_CERT_FILE=/run/secrets/corporate_ca; fi \
    && uv sync --frozen --no-dev

FROM python:3.13-slim-bookworm@sha256:f0fa218d5b06f9b9235024fa061cde2cb141f726de52134471053d2d9b5324a3
# The release adds org.opencontainers.image.source, naming the repository it is built from.
LABEL org.opencontainers.image.description="Local mock OpenID Connect provider. Never deployed." \
      org.opencontainers.image.licenses="Apache-2.0"
# Debian's fixes are applied, because the base image can lag behind them for weeks and the image scan
# fails on any fixed HIGH or CRITICAL finding. The provider needs no package installer at run time,
# and pip's own vendored packages are scanned like any other, so it is removed.
RUN apt-get update \
    && apt-get upgrade --yes --no-install-recommends \
    && rm -rf /var/lib/apt/lists/* \
    && python -m pip uninstall --yes --quiet pip \
    && groupadd --system app && useradd --system --gid app --home-dir /app app
ENV PATH="/opt/venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY --from=build /opt/venv /opt/venv
COPY --chown=app:app mock_idp.py ./
USER app
EXPOSE 9000
HEALTHCHECK --interval=5s --timeout=3s --retries=5 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://localhost:9000/health', timeout=2)"]
CMD ["uvicorn", "mock_idp:app", "--host", "0.0.0.0", "--port", "9000"]

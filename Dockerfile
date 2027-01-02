# syntax=docker/dockerfile:1
#
# Two stages: dependencies are installed from the hash-locked requirements.lock into a
# virtualenv, then only that virtualenv and the application are copied into the final
# image. The final image has no pip cache, no build tools and no package manager state.
#
# CI passes BASE_IMAGE as python@sha256:<digest> so each release is built on one exact
# base image (recorded in the build provenance). The default tag is for local builds.
ARG BASE_IMAGE=python:3.14-slim

FROM ${BASE_IMAGE} AS build
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN python -m venv /opt/venv
COPY requirements.lock /tmp/requirements.lock
# --require-hashes: refuse anything not in the lock; --no-deps: the lock is complete
RUN /opt/venv/bin/pip install --require-hashes --no-deps -r /tmp/requirements.lock \
 && /opt/venv/bin/pip uninstall -y -q pip

FROM ${BASE_IMAGE}
ARG VERSION=dev
ARG COMMIT=unknown
ARG SOURCE_URL=https://github.com/rpearson-dot/world-assistant
LABEL org.opencontainers.image.title="world-assistant" \
      org.opencontainers.image.description="API gateway for everything outside the home" \
      org.opencontainers.image.source="${SOURCE_URL}" \
      org.opencontainers.image.licenses="MIT" \
      org.opencontainers.image.version="${VERSION}" \
      org.opencontainers.image.revision="${COMMIT}"

# MALLOC_ARENA_MAX: glibc gives each thread its own memory arena (up to 8 per CPU), so Python's thread pool holds far
# more memory than it uses. Two arenas keep the API and worker small at no measurable cost in speed.
ENV PATH=/opt/venv/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    MALLOC_ARENA_MAX=2 \
    WA_VERSION=${VERSION} \
    WA_COMMIT=${COMMIT}

COPY --from=build /opt/venv /opt/venv

# Nothing runs pip in the running image, so it goes: the base image's pip (and the copy ensurepip keeps)
# bundles its own msgpack, urllib3 and setuptools, which the image scan reports and which nothing here uses.
RUN /usr/local/bin/python -m pip uninstall -y -q pip \
 && rm -rf "$(/usr/local/bin/python -c 'import ensurepip, os; print(os.path.dirname(ensurepip.__file__))')/_bundled"

# Unprivileged user with no home and no shell
# Security fixes published since the base image was built (a fixable finding fails the release scan)
# poppler-utils and Tesseract read the shared inbox's PDFs and scanned letters (app/modules/inbox/docs.py), each in its own
# limited process; libheif reads an iPhone's photos for cards the same way (app/modules/cards/draw.py)
RUN apt-get update && apt-get -y upgrade \
 && apt-get install -y --no-install-recommends poppler-utils tesseract-ocr tesseract-ocr-eng libheif-examples libheif-plugin-libde265 \
 && apt-get clean && rm -rf /var/lib/apt/lists/*

RUN useradd --system --uid 10001 --no-create-home --shell /usr/sbin/nologin wa

WORKDIR /srv
COPY app ./app
# Migrations ship in the same image and are run by the `migrate` service
COPY alembic.ini ./
# Tells scripts/auto-deploy.sh whether the server's compose files are new enough for this image
COPY COMPOSE_REVISION ./
# What changed in each release, read by scripts/auto-deploy.sh for "Check for updates"
COPY CHANGELOG.md ./
COPY migrations ./migrations
# Home Assistant packages and dashboards, served by the /ha page so they always match this version
COPY homeassistant ./homeassistant

USER 10001:10001
EXPOSE 8000

# Default is the API; the worker and migrate services override the command in compose. app/serve.py runs uvicorn with
# WebSocket compression and automatic pings off, which an OCPP charger needs (see its docstring; tests/test_ocpp.py
# guards the settings).
CMD ["python", "-m", "app.serve"]

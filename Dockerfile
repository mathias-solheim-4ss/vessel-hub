# syntax=docker/dockerfile:1
#
# Build with `docker compose build`. Compose passes the sibling checkout
# ../offshore-decision-tools as the extra build context `odt`.
FROM python:3.14-slim

COPY --from=ghcr.io/astral-sh/uv:0.11.21 /uv /uvx /bin/

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:$PATH" \
    PYTHONUNBUFFERED=1

# Mirror the host layout, so the relative uv path sources in pyproject.toml resolve.
WORKDIR /workspace/vessel-hub
COPY --from=odt packages/vessel /workspace/offshore-decision-tools/packages/vessel
COPY --from=odt packages/object_storage /workspace/offshore-decision-tools/packages/object_storage

# uv.lock points at the 4subsea Azure Artifacts feed. The PAT comes in as a build
# secret (compose reads it from AZURE_ARTIFACTS_PAT). It is written to a netrc file
# on a tmpfs mount, so it never ends up in an image layer.
COPY docker/uv-sync.sh /usr/local/bin/uv-sync
COPY pyproject.toml uv.lock README.md ./
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=secret,id=azure_artifacts_pat,required=true \
    --mount=type=tmpfs,target=/run/uv-auth \
    uv-sync --frozen --no-dev --no-install-project

COPY alembic.ini ./
COPY migrations ./migrations
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=secret,id=azure_artifacts_pat,required=true \
    --mount=type=tmpfs,target=/run/uv-auth \
    uv-sync --frozen --no-dev

EXPOSE 8000
CMD ["gunicorn", "--bind=0.0.0.0:8000", "--workers=2", "vessel_hub.app:create_app()"]

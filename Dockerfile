# Hive, served from outside: the page for whoever signs in with a passkey, the hives for their agents.
# Everything that lasts is in /data: hives/ (the hives), config/ (the list, the token, access/), cache/, home/.
# docker/compose.yaml runs it behind Traefik; docs/OUTSIDE.md says how.
FROM python:3.13-slim AS build
COPY --from=ghcr.io/astral-sh/uv:0.10.7 /uv /bin/uv
ENV UV_PROJECT_ENVIRONMENT=/opt/hive UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
WORKDIR /src
COPY pyproject.toml uv.lock README.md LICENSE ./
COPY hive ./hive
RUN uv sync --frozen --no-dev --no-editable --extra mcp --extra public --extra github

FROM python:3.13-slim
RUN apt-get update && apt-get install -y --no-install-recommends git openssh-client tini \
    && rm -rf /var/lib/apt/lists/* \
    && git config --system user.name Hive && git config --system user.email hive@localhost \
    && git config --system --add safe.directory '*' \
    && useradd --uid 1000 --user-group --home-dir /data/home --no-create-home hive \
    && mkdir -p /data && chown hive:hive /data
COPY --from=build /opt/hive /opt/hive
COPY docker/entrypoint.sh /usr/local/bin/hive-entrypoint
ENV PATH=/opt/hive/bin:$PATH HOME=/data/home PYTHONUNBUFFERED=1 \
    HIVE_CONFIG=/data/config/hives.yaml HIVE_CACHE=/data/cache HIVE_HOME=/data/hives/notes
USER hive
WORKDIR /data
VOLUME /data
# 8801: from outside, for your proxy; 8800: the page with its token, publish it on 127.0.0.1 only
EXPOSE 8801 8800
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
    CMD python -c "import socket; socket.create_connection(('127.0.0.1', 8800), 3).close()"
ENTRYPOINT ["tini", "--", "hive-entrypoint"]

# CraftHearth — панель и движки Minecraft (Bedrock BDS + Java Paper) в одном образе.
FROM python:3.12-slim-bookworm

LABEL org.opencontainers.image.title="CraftHearth" \
      org.opencontainers.image.description="Веб-панель и серверы Minecraft Bedrock/Java на своём железе" \
      org.opencontainers.image.source="https://github.com/serya1c/minecraft-server"

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    DEBIAN_FRONTEND=noninteractive \
    LANG=C.UTF-8 \
    TZ=UTC \
    DATA_DIR=/data \
    PANEL_PORT=8093

# Если часы хоста отстают, apt может ругаться на Release-файлы из будущего.
ARG APT_MAX_FUTURE_TIME=10

# Java 21 для Paper берём из bookworm-backports: в базовом bookworm только 17.
# Библиотеки ниже нужны бинарю Bedrock BDS (bedrock_server).
RUN sed -i 's|http://deb.debian.org|https://deb.debian.org|g' /etc/apt/sources.list.d/debian.sources \
    && printf 'deb https://deb.debian.org/debian bookworm-backports main\n' > /etc/apt/sources.list.d/backports.list \
    && apt-get -o Acquire::Max-FutureTime=${APT_MAX_FUTURE_TIME} update \
    && apt-get install -y --no-install-recommends \
        ca-certificates curl tzdata unzip tar \
        libcurl4 libssl3 zlib1g libstdc++6 libatomic1 \
    && apt-get install -y --no-install-recommends -t bookworm-backports openjdk-21-jre-headless \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 --shell /usr/sbin/nologin crafthearth \
    && mkdir -p /data /app \
    && chown -R crafthearth:crafthearth /data /app /home/crafthearth

WORKDIR /app

COPY --chown=crafthearth:crafthearth app/ /app/

# Панель и игровые движки не должны работать от root.
USER crafthearth

EXPOSE 8093/tcp 19132/udp 25565/tcp 25575/tcp

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD curl -fsS "http://127.0.0.1:${PANEL_PORT:-8093}/health" || exit 1

VOLUME ["/data"]

CMD ["python", "server.py"]

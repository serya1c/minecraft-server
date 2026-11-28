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

# Java 21 для Paper — Temurin с Adoptium (в bookworm-backports openjdk-21 нет).
# libcurl4/libssl3/zlib1g нужны бинарю Bedrock BDS (bedrock_server).
RUN sed -i 's|http://deb.debian.org|https://deb.debian.org|g' /etc/apt/sources.list.d/debian.sources \
    && apt-get -o Acquire::Max-FutureTime=${APT_MAX_FUTURE_TIME} update \
    && apt-get install -y --no-install-recommends \
        ca-certificates curl tzdata unzip tar \
        libcurl4 libssl3 zlib1g libstdc++6 libatomic1 \
    && rm -rf /var/lib/apt/lists/* \
    && mkdir -p /opt/java \
    && curl -fsSL "https://api.adoptium.net/v3/binary/latest/21/ga/linux/x64/jre/hotspot/normal/eclipse" -o /tmp/jre.tar.gz \
    && tar -xzf /tmp/jre.tar.gz -C /opt/java --strip-components=1 \
    && rm -f /tmp/jre.tar.gz \
    && useradd --create-home --uid 10001 --shell /usr/sbin/nologin crafthearth \
    && mkdir -p /data /app \
    && chown -R crafthearth:crafthearth /data /app /home/crafthearth

# Temurin 21 из Adoptium: в bookworm-backports openjdk-21 нет, а Paper 1.21+ требует Java 21.
ENV JAVA_HOME=/opt/java \
    PATH=/opt/java/bin:$PATH

WORKDIR /app

COPY --chown=crafthearth:crafthearth app/ /app/

# Панель и игровые движки не должны работать от root.
USER crafthearth

EXPOSE 8093/tcp 19132/udp 25565/tcp 25575/tcp

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD curl -fsS "http://127.0.0.1:${PANEL_PORT:-8093}/health" || exit 1

VOLUME ["/data"]

CMD ["python", "server.py"]

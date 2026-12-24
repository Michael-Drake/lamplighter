# Both packages of Lamplighter, from the same program. python3 tools/images.py builds them, for amd64 and arm64.
#
#     docker    the Docker image
#     addon     the Home Assistant add-on: the same layers, with a wrapper in place of the plain command
#
# Lamplighter needs Python's standard library and nothing else. Nothing is compiled, so nothing differs by machine.

# What does not come from this project: Alpine Linux, its Python, and the world's time zones.
FROM alpine:3.25.1@sha256:deacde40308b959536d03736c06b3d40e090189155a25fe244ec5c606cf9dc2e AS system
RUN apk add --no-cache python3 tzdata \
 && addgroup -g 1000 lamplighter && adduser -D -H -h /data -u 1000 -G lamplighter lamplighter \
 && mkdir /data && chown lamplighter:lamplighter /data

# The program, with its bytecode made here: the containers never write to it.
FROM system AS code
COPY lamplighter /app/lamplighter
COPY LICENSE /app/LICENSE
RUN chmod -R a+rX,go-w /app && python3 -m compileall -q --invalidation-mode unchecked-hash /app

FROM system AS program
COPY --from=code /app /app
ENV PYTHONPATH=/app PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    LAMPLIGHTER_ROOT=/data LAMPLIGHTER_HEALTH=/tmp/lamplighter-health
VOLUME /data
EXPOSE 8790
# Lamplighter writes its own address in that file; /health answers 200 while the frames go out.
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --start-interval=2s \
    CMD wget -q -T 4 -O /dev/null "$(cat /tmp/lamplighter-health)" || exit 1
ARG VERSION=unknown
LABEL org.opencontainers.image.title="Lamplighter" \
      org.opencontainers.image.description="Light shows for Twinkly tree strings, on a schedule made fresh each day" \
      org.opencontainers.image.url="https://github.com/duckin-alabcoat/lamplighter" \
      org.opencontainers.image.source="https://github.com/duckin-alabcoat/lamplighter" \
      org.opencontainers.image.vendor="Lamplighter" \
      org.opencontainers.image.licenses="MIT" \
      org.opencontainers.image.version="$VERSION"

# The add-on starts as root, to take over the storage the Supervisor made as root; addon.py then becomes the user above.
FROM program AS addon
ARG VERSION=unknown
ARG HASS_ARCH=unknown
ENV LAMPLIGHTER_PACKAGE=addon
LABEL io.hass.type="app" io.hass.version="$VERSION" io.hass.arch="$HASS_ARCH"
CMD ["python3", "-m", "lamplighter.homeassistant.addon"]

FROM program AS docker
ENV LAMPLIGHTER_PACKAGE=docker
USER lamplighter
ENTRYPOINT ["python3", "-m", "lamplighter"]
CMD ["serve"]

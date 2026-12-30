# Build from the root of the extracted bundle with Docker BuildKit.
ARG BASE_IMAGE=ubuntu:22.04
FROM ${BASE_IMAGE} AS runtime
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates python3 libgl1 libglib2.0-0 libgomp1 tzdata && \
    rm -rf /var/lib/apt/lists/* && \
    groupadd --gid 10001 modu && useradd --uid 10001 --gid 10001 --create-home modu && \
    install -d -o modu -g modu -m 0700 /data
# No service manager in here: backup and restore must not look for the settings of an installed service.
ENV MV_DATA=/data MODU_SERVICE_ENV=/dev/null PYTHONDONTWRITEBYTECODE=1
ARG DEVICE=cpu
ARG OPTIONS
RUN --network=none --mount=type=bind,source=.,target=/bundle,readonly \
    /bundle/install /opt/modu "$DEVICE" --no-init $OPTIONS && \
    cp -a /bundle/notices /opt/modu/third-party-notices && \
    cp /bundle/SBOM.json /opt/modu/
WORKDIR /opt/modu
USER 10001:10001
EXPOSE 8443
VOLUME ["/data"]
STOPSIGNAL SIGTERM
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s \
    CMD [".team-backend/bin/python", "deploy/offline/health.py"]
ENTRYPOINT ["deploy/offline/start"]
CMD ["--host", "0.0.0.0", "--cert", "/data/tls/server.crt", "--key", "/data/tls/server.key"]

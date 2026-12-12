# Trusted VeriAnvil sandbox runtime: Python 3.12 + pytest. Built from this repository ONLY.
# Benchmark packages can never supply or influence this image (no Dockerfiles from packages are ever built).
FROM python:3.12.7-slim

LABEL evalforge.runtime="py312-pytest-1" \
      org.opencontainers.image.title="evalforge-runtime-py312" \
      org.opencontainers.image.description="Network-less pytest sandbox runtime for VeriAnvil"

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1

COPY requirements.txt /tmp/requirements.txt
RUN pip install -r /tmp/requirements.txt && rm /tmp/requirements.txt \
 && groupadd --gid 10001 sandbox && useradd --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin sandbox \
 && mkdir -p /opt/evalforge && chmod 755 /opt/evalforge

# Trusted harness: root-owned, not writable by the sandbox user.
COPY entry.py evalforge_plugin.py /opt/evalforge/
RUN chmod 644 /opt/evalforge/*.py

USER 10001:10001
WORKDIR /
ENTRYPOINT ["python", "-B", "/opt/evalforge/entry.py"]

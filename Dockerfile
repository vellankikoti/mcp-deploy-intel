FROM python:3.11-slim AS builder
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --prefix=/install "."

FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN apt-get update && apt-get install -y --no-install-recommends \
      curl ca-certificates gnupg \
    && ARCH=$(dpkg --print-architecture) \
    && curl -LO "https://dl.k8s.io/release/v1.30.1/bin/linux/${ARCH}/kubectl" \
    && install -m 0755 kubectl /usr/local/bin/kubectl \
    && rm -rf /var/lib/apt/lists/* kubectl
COPY --from=builder /install /usr/local
RUN useradd -m -u 10001 di && mkdir -p /home/di/.kube && chown -R di /home/di
USER 10001
ENTRYPOINT ["deploy-intel"]
CMD ["--help"]

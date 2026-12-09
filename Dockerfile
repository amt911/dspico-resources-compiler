# Debian bookworm-slim, multi-arch INDEX digest (amd64 + arm64), resolved 2026-12-09.
# Never paste a per-architecture digest here: tests/test_image_digests.py checks it against Docker Hub.
FROM debian:bookworm-slim@sha256:e67eeead736ff7bbe258ef088bff683635c561b1fcfefad0806c1df4ab49ce0e AS base

ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update \
	 && apt-get install -y --no-install-recommends \
		 python3 \
		 python3-venv \
		 ca-certificates \
		 git \
	 && rm -rf /var/lib/apt/lists/*

FROM base AS test

RUN apt-get update \
	 && apt-get install -y --no-install-recommends shellcheck \
	 && rm -rf /var/lib/apt/lists/*

COPY requirements-test.txt /tmp/requirements-test.txt
RUN python3 -m venv /opt/venv \
	 && /opt/venv/bin/pip install --no-cache-dir -r /tmp/requirements-test.txt
ENV PATH=/opt/venv/bin:$PATH

COPY . /src
WORKDIR /src
CMD ["python3", "-m", "pytest"]

# BlocksDS 1.20.0 from its author's official image (tag slim-v1.20.0, index digest resolved
# 2026-12-09; the index covers amd64 and arm64). The bootloader does not link against BlocksDS 2.x.
FROM docker.io/skylyrac/blocksds:slim-v1.20.0@sha256:67f6bf754734018e2f6e97b35f6a83f818a4690aa1c2abe86a07042ce9c36ce8 AS blocksds

FROM base AS toolchain

ARG TARGETARCH
ARG DOTNET_VERSION=9.0.321

RUN apt-get update \
	&& apt-get install -y --no-install-recommends \
		cmake \
		gcc-arm-none-eabi \
		libnewlib-arm-none-eabi \
		libstdc++-arm-none-eabi-newlib \
		build-essential \
		curl \
		libicu72 \
		libssl3 \
		zlib1g \
	&& rm -rf /var/lib/apt/lists/*

# TARGETARCH is only set by buildx/buildah multi-platform builds; a plain build uses the host arch.
RUN set -eux; \
	arch="${TARGETARCH:-$(dpkg --print-architecture)}"; \
	case "$arch" in \
		amd64) dn_arch=x64; dn_sha=612bae8e90be6e69b65b904647b88a28d0d8c4d79ed4b208d9fdfa61ab34be57e6fd018ab46c3897dc08aad203380130e6af3e748f742a09aa11f8f189cab7e8 ;; \
		arm64) dn_arch=arm64; dn_sha=5b47e5f85c5841d1d189a264e133860d74307f48537232a03ac3bd39d2ba41413a87bf27d7a74579e175d7456932c0841718103d69e1ebcf6539cf463c0f14ef ;; \
		*) echo "unsupported architecture: $arch" >&2; exit 1 ;; \
	esac; \
	curl -fsSL "https://builds.dotnet.microsoft.com/dotnet/Sdk/${DOTNET_VERSION}/dotnet-sdk-${DOTNET_VERSION}-linux-${dn_arch}.tar.gz" -o /tmp/dotnet.tgz; \
	echo "${dn_sha}  /tmp/dotnet.tgz" | sha512sum -c -; \
	mkdir -p /usr/share/dotnet; \
	tar -xzf /tmp/dotnet.tgz -C /usr/share/dotnet; \
	ln -sfn /usr/share/dotnet/dotnet /usr/local/bin/dotnet; \
	rm /tmp/dotnet.tgz

COPY --from=blocksds /opt/wonderful /opt/wonderful
# The runtime UID is arbitrary: the whole tree must be world-readable (asserted, not fixed by a chmod layer).
RUN test -z "$(find /opt/wonderful \( ! -perm -o+r -o -type d ! -perm -o+x \) -print -quit)" \
	&& ln -sfn /opt/wonderful/thirdparty/blocksds /opt/blocksds

# What the official image exports; the Python runner does not use a login shell.
ENV WONDERFUL_TOOLCHAIN="/opt/wonderful" \
	BLOCKSDS="/opt/wonderful/thirdparty/blocksds/core" \
	BLOCKSDSEXT="/opt/wonderful/thirdparty/blocksds/external"
ENV PATH="/opt/wonderful/bin:${PATH}"
ENV DLDITOOL="/opt/wonderful/thirdparty/blocksds/core/tools/dlditool/dlditool"

FROM toolchain AS app

ENV HOME=/tmp/home \
	DOTNET_CLI_HOME=/tmp/home \
	NUGET_PACKAGES=/tmp/home/.nuget/packages \
	DOTNET_CLI_TELEMETRY_OPTOUT=1 \
	PYTHONPATH=/opt/dspico \
	PYTHONDONTWRITEBYTECODE=1

RUN mkdir -p /tmp/home /work /cache \
	&& chmod 1777 /tmp/home /work /cache

COPY --chmod=a+rX dspico_build /opt/dspico/dspico_build
COPY --chmod=a+rX components.lock.json /opt/dspico/components.lock.json
RUN { echo "blocksds $(cat $BLOCKSDS/version.txt)"; dotnet --version; arm-none-eabi-gcc --version | head -1; } > /etc/dspico-toolchain.txt

WORKDIR /work
ENTRYPOINT ["python3", "-m", "dspico_build"]

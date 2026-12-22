# Rattle at a pinned commit, with an unofficial prebuilt compiler whose hash matches
# the independent bootstraps reported in github.com/anthropics/rattle/issues/13.
# Only the compiler is taken: no recorded proofs or caches.
FROM --platform=linux/amd64 ubuntu:24.04
SHELL ["/bin/bash", "-euo", "pipefail", "-c"]

RUN apt-get update && apt-get install -y --no-install-recommends \
      ca-certificates curl gcc g++ git libc6-dev python3 unzip zip zstd && rm -rf /var/lib/apt/lists/*

RUN curl -fsSL -o /usr/local/bin/bazel https://github.com/bazelbuild/bazel/releases/download/9.3.1/bazel-9.3.1-linux-x86_64 \
 && echo "7f775b54bbec487efaf0f49ccda1d2ed02cd34f582edfdd6aeeec76e39ef585c  /usr/local/bin/bazel" | sha256sum -c - \
 && chmod 755 /usr/local/bin/bazel

RUN git init -q /rattle && cd /rattle \
 && git fetch -q --depth 1 https://github.com/anthropics/rattle 3237c1496bb7566637d2bacf51c67d8c984d4e56 \
 && git checkout -q FETCH_HEAD

RUN mkdir -p /rattle/rattle/build && cd /tmp \
 && curl -fsSL -o r.tar.zst https://github.com/Abreto/rattle-prebuilt/releases/download/build-3237c1496/rattle-3237c1496-x86_64-linux.tar.zst \
 && echo "fcec0b030477421eee3fcfed62a8ffec79705e6d007699c8fb0bc8937a4d7d55  r.tar.zst" | sha256sum -c - \
 && tar --zstd -xf r.tar.zst -C /rattle/rattle/build rattle && rm r.tar.zst \
 && echo "f33002fbf311d44a0c1d4df229dbcbed5bdb06e401a992fb12f615fdc35747e0  /rattle/rattle/build/rattle" | sha256sum -c -

# Proving uses at least 12 threads upstream. Four need less memory and do not change what is checked.
RUN sed -i 's/^_PROOF_THREADS = 12$/_PROOF_THREADS = 4/' /rattle/rattle/bazel/proofs.bzl \
 && grep -qx '_PROOF_THREADS = 4' /rattle/rattle/bazel/proofs.bzl

WORKDIR /rattle/rattle
CMD ["sleep", "infinity"]

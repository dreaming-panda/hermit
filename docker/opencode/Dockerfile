# The OpenCode agent's container (hermit/environment/docker.py): Ubuntu 24.04, python3 (for the session's scripts),
# ripgrep, git (OpenCode reads a project's repository) and the machine's own OpenCode, its release binary (one file),
# copied here first:
#
#   cp "$(command -v opencode)" docker/opencode/opencode
#   docker build --build-context codex=docker/codex -t hermit-opencode:2.2.6 docker/opencode
#
# A run names the tag it built (environment.image, or a CLI model endpoint's container.image); a session given none
# takes HERMIT_OPENCODE_IMAGE, else hermit-opencode:2.2.6 (docker.py's default).
#
# OpenCode has no sandbox of its own for the session's commands: the container is their boundary (its files are the
# workspace, the session's home and the task's mounts; its only way out is the egress proxy, which lets through the
# model's host), so the container keeps Docker's default seccomp and AppArmor profiles and gets no SYS_ADMIN, unlike
# Codex's and Claude Code's, whose bubblewrap needs them. The egress proxy's script is the Codex images'
# (docker/codex/egress_proxy.py, the `codex` build context), so an egress container can run this image too. The CLI
# does not update itself here (OPENCODE_DISABLE_AUTOUPDATE): the image is the version it is named for.
ARG BASE=ubuntu:24.04
FROM ${BASE}
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends python3 \
        ca-certificates ripgrep git && rm -rf /var/lib/apt/lists/*
COPY --chmod=755 opencode /usr/local/bin/opencode
ENV PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin \
    OPENCODE_DISABLE_AUTOUPDATE=1 \
    SSL_CERT_FILE=/etc/ssl/certs/ca-certificates.crt \
    PYTHONDONTWRITEBYTECODE=1
COPY --from=codex egress_proxy.py /opt/egress_proxy.py
ENTRYPOINT []
CMD ["opencode", "--version"]

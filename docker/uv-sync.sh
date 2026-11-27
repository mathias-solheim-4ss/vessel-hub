#!/bin/sh
# Run `uv sync` with credentials for the 4subsea Azure Artifacts feed.
# Build-time only: the PAT is a BuildKit secret and the netrc file lives on a tmpfs.
set -eu
printf 'machine pkgs.dev.azure.com\nlogin VssSessionToken\npassword %s\n' \
    "$(cat /run/secrets/azure_artifacts_pat)" > /run/uv-auth/netrc
NETRC=/run/uv-auth/netrc exec uv sync "$@"

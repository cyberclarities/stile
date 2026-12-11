#!/bin/sh
# Generate an SPDX 2.3 SBOM for the stile image as built on this host.
#
#   ./sbom.sh                 scans stile:local
#   ./sbom.sh some/image:tag  scans another local image
#
# Writes two files to sbom/, named for the image ID so each build gets its
# own record:
#   stile-<id>.spdx.json   SPDX JSON, for tools (Dependency-Track, grype, audits)
#   stile-<id>.spdx        SPDX tag-value, for people
#
# Scan the image that was built here, not the Dockerfile. The Dockerfile pulls
# nginx-unprivileged:stable-alpine and "apk add openssl" without versions, so
# the real package list only exists in the built image. Two builds a month
# apart can carry different packages. The image ID in the file name says which
# build the SBOM describes.
#
# syft runs in its own container and reads a "docker save" archive. It is not
# handed /var/run/docker.sock, because access to that socket is root on this
# host. If syft is installed locally, it is used instead.
#
# SYFT_IMAGE picks the syft container. It defaults to anchore/syft:latest; set
# it to a pinned tag or digest when you want repeatable output.
set -eu

IMAGE=${1:-stile:local}
SYFT_IMAGE=${SYFT_IMAGE:-anchore/syft:latest}
cd "$(dirname "$0")"
OUT=$PWD/sbom

if ! id=$(docker image inspect --format '{{.Id}}' "$IMAGE" 2>/dev/null); then
    echo "sbom: image $IMAGE not found. Build it first: docker compose build" >&2
    exit 1
fi
short=$(echo "$id" | sed 's/^sha256://' | cut -c1-12)
base=$(basename "$(echo "$IMAGE" | cut -d: -f1)")-$short
mkdir -p "$OUT"

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT INT TERM
docker save -o "$work/image.tar" "$IMAGE"
chmod 0644 "$work/image.tar"

if command -v syft >/dev/null 2>&1; then
    SYFT_CHECK_FOR_APP_UPDATE=false syft scan "docker-archive:$work/image.tar" --source-name "$IMAGE" \
        -o "spdx-json=$OUT/$base.spdx.json" \
        -o "spdx-tag-value=$OUT/$base.spdx"
else
    docker run --rm --network none \
        --user "$(id -u):$(id -g)" \
        --tmpfs /tmp -e HOME=/tmp -e SYFT_CHECK_FOR_APP_UPDATE=false \
        -v "$work:/in:ro" -v "$OUT:/out" \
        "$SYFT_IMAGE" scan docker-archive:/in/image.tar --source-name "$IMAGE" \
        -o spdx-json=/out/$base.spdx.json \
        -o spdx-tag-value=/out/$base.spdx
fi

echo "sbom: $IMAGE ($short)"
echo "  $OUT/$base.spdx.json"
echo "  $OUT/$base.spdx"

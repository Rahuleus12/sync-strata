#!/usr/bin/env bash
# Build the NemoChonk (Mistral 5 Nano) engine kit (Linux, NVIDIA CUDA) inside this checkout.
#
#   tools/build_nemochonk_kit.sh [--src <upstream Strata checkout>] [--archs "120a"] [--jobs N] [--clean]
#
# What it makes (nothing outside this checkout is written):
#   build/engine-nemochonk/         the CMake build tree
#   build/kit-linux-nemochonk/      the kit: bin/strata-nemochonk, bin/ncx (the .strata pack runtime), serve/ (upstream Strata's
#                                   server, which knows NemoChonk's chat format, with its strata_control/), BUILD.json
#
# The engine is upstream Strata's own (github.com/Niko1221/Strata, engine/src/nemochonk: a standalone CMake build with no
# third-party runtime but zstd and OS threads).  This fork's engine (sync-strata-engine) has no NemoChonk path, so the kit is
# upstream's engine beside the app's, started by the launcher's nemochonk_up() (sync_launch.py) the way the Inkling kit is.
# The source: $STRATA_SRC, else --src, else ../upstream-strata (a checkout of tag v0.2.35 or later), else cloned (shallow, v0.2.35).
# Needs CUDA 12.8+ (nvcc; 13 is what the kit is tried with), CMake 3.24+ and Ninja.  The app's serve runs the kit with the
# bundled python, which needs zstandard (the .strata manifest reader; tools/install_nemochonk_kit.sh checks it).
#
# Default: this PC's GPU architecture (nvidia-smi's compute capability, with the family "a" target on Blackwell: 120a, which
# brings the block-scaled MXFP4 matmuls).  --archs "75;80;86;89;90;120a" builds upstream's full 6-SM fatbin (slower to build).
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SRC=""
ARCHS=""
JOBS="$(nproc)"
CLEAN=0
TAG="${STRATA_TAG:-v0.2.35}"
while [ $# -gt 0 ]; do
  case "$1" in
    --src) SRC="$2"; shift ;;
    --archs) ARCHS="$2"; shift ;;
    --jobs|-j) JOBS="$2"; shift ;;
    --clean) CLEAN=1 ;;
    -h|--help) sed -n '2,19p' "$0"; exit 0 ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
  shift
done

has_nemo() { [ -f "$1/engine/src/nemochonk/CMakeLists.txt" ] && [ -f "$1/terminal/serve/server.py" ] && [ -d "$1/terminal/strata_control" ]; }
if [ -z "$SRC" ]; then
  if has_nemo "$HERE/../upstream-strata"; then SRC="$(cd "$HERE/../upstream-strata" && pwd)"
  elif has_nemo "$HERE/engine"; then SRC="$(cd "$HERE/engine" && pwd)"
  else
    SRC="$HERE/../upstream-strata"
    echo "cloning upstream Strata $TAG into $SRC (shallow)..." >&2
    git clone --depth 1 --branch "$TAG" https://github.com/Niko1221/Strata "$SRC"
  fi
fi
has_nemo "$SRC" || { echo "$SRC has no engine/src/nemochonk + terminal/serve: not an upstream Strata checkout with NemoChonk" >&2; exit 1; }

NVCC="${NVCC:-$(command -v nvcc || echo /opt/cuda/bin/nvcc)}"
[ -x "$NVCC" ] || { echo "nvcc not found (set NVCC or put CUDA on PATH)" >&2; exit 1; }
if [ -z "$ARCHS" ]; then
  cc="$(nvidia-smi --query-gpu=compute_cap --format=csv,noheader 2>/dev/null | tr -d '.' | sort -u | head -1 || true)"
  case "$cc" in
    12*) ARCHS="120a" ;;      # Blackwell (RTX 50): the family target with the block-scaled MMA path
    10*) ARCHS="100a" ;;
    9*) ARCHS="90a" ;;
    "") echo "warning: nvidia-smi did not answer; building 120a" >&2; ARCHS="120a" ;;
    *) ARCHS="$cc" ;;
  esac
fi

BDIR="$HERE/build/engine-nemochonk"
KIT="$HERE/build/kit-linux-nemochonk"
[ "$CLEAN" = 1 ] && rm -rf "$BDIR"
mkdir -p "$BDIR"

# the standalone build: strata-nemochonk (the --serve / HTTP engine) and ncx (the .strata pack runtime beside it)
cmake -G Ninja -S "$SRC/engine/src/nemochonk" -B "$BDIR" -DCMAKE_BUILD_TYPE=Release \
  "-DCMAKE_CUDA_ARCHITECTURES=$ARCHS" \
  -DCMAKE_BUILD_WITH_INSTALL_RPATH=ON -DCMAKE_SKIP_BUILD_RPATH=OFF '-DCMAKE_INSTALL_RPATH=$ORIGIN'
cmake --build "$BDIR" --target strata-nemochonk ncx -j "$JOBS"

ver="$("$BDIR/strata-nemochonk" --version 2>/dev/null | awk '{print $2}')"
rm -rf "$KIT"
mkdir -p "$KIT/bin" "$KIT/serve"
cp "$BDIR/strata-nemochonk" "$BDIR/ncx" "$KIT/bin/"
# the .strata pack runtime under the name upstream's serve knows a NemoChonk engine by (serve/nemochonk_kind.is_nemochonk_exe:
# the program's name starts with strata-nemochonk): a .strata pack runs on ncx, and the serve gives it the NemoChonk line protocol only under that name
ln -s ncx "$KIT/bin/strata-nemochonk-ncx"
# upstream's server: its serve/ package, the strata_control/ it decides the engine kind by (nemochonk_family, nemochonk_fit),
# tools/ (strata_tokenizer.py and the rest), strata_cli/ (two lazy imports of the server) and data/ (the sources tables);
# no tests, no caches
for d in serve strata_control strata_cli tools data; do
  [ -d "$SRC/terminal/$d" ] && cp -r "$SRC/terminal/$d" "$KIT/serve/"
done
cp "$SRC/terminal/requirements.txt" "$KIT/serve/" 2>/dev/null || true
cp "$SRC/LICENSE" "$KIT/serve/LICENSE-Strata.txt" 2>/dev/null || true
find "$KIT" -name "__pycache__" -type d -prune -exec rm -rf {} +
find "$KIT/serve" -maxdepth 2 -name "tests" -type d -prune -exec rm -rf {} +
cuda="$(nvcc --version | sed -n 's/.*release \([0-9.]*\)\..*/\1/p' | head -1)"
printf '{\n "version": "%s",\n "shape": "nemochonk",\n "binary": "strata-nemochonk-ncx",\n "binaries": ["strata-nemochonk", "ncx", "strata-nemochonk-ncx -> ncx"],\n "source": "upstream Niko1221/Strata %s engine/src/nemochonk (standalone CMake; ncx = the .strata pack runtime, strata-nemochonk = the GGUF engine); serve + strata_control + tools + data from its terminal/",\n "platform": "linux-x86_64",\n "archs": "%s",\n "cuda": "%s",\n "built": "%s"\n}\n' \
  "${ver:-?}" "$TAG" "$ARCHS" "${cuda:-?}" "$(date +%Y-%m-%d)" > "$KIT/BUILD.json"
echo "kit: $KIT  (strata-nemochonk ${ver:-?}, archs $ARCHS, CUDA ${cuda:-?})"
echo "install it into the app: tools/install_nemochonk_kit.sh"

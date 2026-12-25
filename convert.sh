#!/usr/bin/env bash

SRC="$(realpath -q "$1")"
DST="$(realpath -q "$2")"

DEPS="$(realpath "$(dirname "$0")/deps")"

missing=()
deps() {
    msg=""
    for dep in "$@"; do
        if type -p "$dep" >/dev/null; then
            return 0
        fi
        msg+="$dep OR "
    done
    missing+=("${msg% OR }")
}

deps curl wget
deps unar
deps rm
deps realpath
deps cp
deps python3.14

if [[ "${#missing}" != 0 ]]; then
    for msg in "${missing[@]}"; do
        echo "Missing dependency: $msg"
    done
    exit 1
fi

set -e

usage() {
    echo "Usage: $0 SRC DST"
    echo "SRC should be the path to the base Outer Wilds installation (with OuterWilds.exe)"
    echo "DST should be the path to the patched Outer Wilds installation (will be created)"
    exit 1
}

log() {
    echo -en '\x1b[32m'
    echo "$@"
    echo -en '\x1b[0m'
}

download() {
    URL="$1"
    OUT="$2"
    if type -p wget >/dev/null; then
        wget "$URL" -O "$OUT"
    elif type -p curl >/dev/null; then
        curl -sSL "$URL" -o "$OUT"
    else
        echo "Error: need wget or curl to download files"
        return 1
    fi
}

[[ -d "$SRC" && -f "$SRC/OuterWilds.exe" && "$#" == 2 ]] || usage

if [[ -e "$DST" ]]; then
    echo -n "$DST already exists. Should it be deleted? [y/N] "
    if ! read -r line || [[ "${line@L}" != y ]]; then
        echo "Not confirmed"
        exit 1
    fi
    rm -rf "$DST"
fi

SCRATCH="/tmp/scratch"
mkdir -p "$SCRATCH"

log "Copying installation"
mkdir "$DST"
cd "$DST"
cp -r "$SRC/OuterWilds_Data" "."
rm OuterWilds_Data/Plugins/x86_64/*.dll

log "Setting up temporary python venv"
# VENV="$SCRATCH/env"
# [[ -d "$VENV" ]] || python3 -m venv "$VENV"
# . "$VENV/bin/activate"
# pip install "$DEPS"/unitypy*.whl
# export PYTHONPATH="$PYTHONPATH:$DEPS"
# export LD_LIBRARY_PATH="$LD_LIBRARY_PATH:$DEPS"
# export PATH="$PATH:$DEPS"

# log "Patching directx shaders to vulkan"
# python3 -m shader_conversion "$SRC/OuterWilds_Data" "$DST/OuterWilds_Data" --compiler "$(realpath "$DEPS/unify-shaderc")" --cache "$SCRATCH/cache"

if ! [[ -d "$SCRATCH/runtime" ]]; then
    log "Downloading unity linux runtime"
    download "https://download.unity3d.com/download_unity/78d14dfa024b/TargetSupportInstaller/UnitySetup-Linux-Mono-Support-for-Editor-2019.4.39f1.exe" "$SCRATCH/runtime-installer.exe"
    unar -q -o "$SCRATCH/runtime" "$SCRATCH/runtime-installer.exe"
fi

log "Adding unity linux runtime"
MONO="$(find "$SCRATCH/runtime" -name linux64_withgfx_development_mono)"
cp "$MONO/"{LinuxPlayer,LinuxPlayer_s.debug,UnityPlayer.so,UnityPlayer_s.debug} .
chmod +x LinuxPlayer
mv LinuxPlayer OuterWilds.x86_64
mv LinuxPlayer_s.debug OuterWilds_s.debug
cp "$MONO/Data/Managed/"* OuterWilds_Data/Managed
cp "$MONO/Data/Resources/unity default resources" OuterWilds_Data/Resources
cp -r "$MONO/Data/MonoBleedingEdge" OuterWilds_Data/

if ! [[ -d "$SCRATCH/goldberg" ]]; then
    log "Downloading goldberg steam api stubs"
    download "https://gitlab.com/Mr_Goldberg/goldberg_emulator/-/jobs/4247811310/artifacts/download" "$SCRATCH/goldberg.zip"
    unar -q -o "$SCRATCH/goldberg" "$SCRATCH/goldberg.zip"
fi

log "Adding goldberg steam api stubs"
cp "$(find "$SCRATCH/goldberg" -name x86_64)"/libsteam_api.so "OuterWilds_Data/Plugins/x86_64/libsteam_api64.so"


log "Finishing up"
cp "$DEPS/libpreload.so" "libpreload.so"
cp "$DEPS/launch.sh" "OuterWilds"
chmod -R +w .

log 'All done!'
rm -rf "$SCRATCH"

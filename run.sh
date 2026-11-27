#!/usr/bin/env bash

SRC="$(realpath -q "$1")"
DST="$(realpath -q "$2")"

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

[[ -d "$SRC" && -f "$SRC/OuterWilds.exe" && "$#" == 2 ]] || usage

if [[ -e "$DST" ]]; then
    echo -n "$DST already exists. Should it be deleted? [y/N] "
    if ! read -r line || [[ "${line@L}" != y ]]; then
        echo "Not confirmed"
        exit 1
    fi
    rm -rf "$DST"
fi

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


log "Making copy of installation data"
mkdir "$DST"
cd "$DST"
cp -r "$SRC/OuterWilds_Data" "$DST"

log "Downloading unity linux runtime"
download "https://download.unity3d.com/download_unity/78d14dfa024b/TargetSupportInstaller/UnitySetup-Linux-Mono-Support-for-Editor-2019.4.39f1.exe" runtime-installer.exe

log "Adding unity linux runtime"
unar -q -o runtime runtime-installer.exe
rm -f runtime-installer.exe
MONO="$(find runtime -name linux64_withgfx_development_mono)"
cp "$MONO/"{LinuxPlayer,LinuxPlayer_s.debug,UnityPlayer.so,UnityPlayer_s.debug} .
mv LinuxPlayer OuterWilds.x86_64
mv LinuxPlayer_s.debug OuterWilds_s.debug
cp "$MONO/Data/Managed/"* OuterWilds_Data/Managed
cp "$MONO/Data/Resources/unity default resources" OuterWilds_Data/Resources
cp -r "$MONO/Data/MonoBleedingEdge" OuterWilds_Data/
rm -rf runtime

log "Downloading goldberg steam api stubs"
download "https://gitlab.com/Mr_Goldberg/goldberg_emulator/-/jobs/4247811310/artifacts/download" goldberg.zip

log "Adding goldberg steam api stubs"
unar -q -o goldberg goldberg.zip
rm -f goldberg.zip
cp "$(find goldberg -name x86_64)"/libsteam_api.so OuterWilds_Data/MonoBleedingEdge/x86_64/libsteam_api64.so
rm -rf goldberg

log "Converting shaders to vulkan"
echo "...TODO"
exit 1

#!/bin/sh

dir="$(dirname "$0")"
if [ -n "$LD_PRELOAD" ]; then
    export LD_PRELOAD="$LD_PRELOAD:"
fi
export LD_PRELOAD="$LD_PRELOAD$dir/libpreload.so"
export SDL_VIDEODRIVER=x11
exec "$dir/OuterWilds.x86_64" -force-vulkan -force-gfx-without-build -force-gfx-direct "$@"

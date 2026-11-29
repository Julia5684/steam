#!/bin/sh
# Sourced by the three command names in bin/. Keep the caller's working directory.
steam_flow="$(dirname "$0")/../scripts/flow.py"
steam_command=${0##*/}
steam_probe='import os,sys; sys.stdout.write(os.name); sys.exit(sys.version_info < (3,10))'
if [ -n "${STEAM_PYTHON:-}" ]; then
    steam_python=$STEAM_PYTHON
    if command -v cygpath >/dev/null 2>&1; then
        steam_python=$(cygpath -u -- "$steam_python") || exit 1
    fi
    steam_flag=''
    steam_host=$("$steam_python" -c "$steam_probe") || exit 1
else
    for steam_python in py python3 python; do
        steam_flag=''
        if [ "$steam_python" = py ]; then steam_flag=-3; fi
        steam_host=$("$steam_python" $steam_flag -c "$steam_probe" 2>/dev/null) && break
        steam_host=''
    done
    if [ -z "$steam_host" ]; then
        echo 'Python 3.10+ required. Set STEAM_PYTHON to an installed interpreter.' >&2
        exit 1
    fi
fi
if [ "$steam_host" = nt ] && command -v cygpath >/dev/null 2>&1; then
    steam_flow=$(cygpath -aw -- "$steam_flow") || exit 1
    # Convert only the parsed workspace. Preserve slash-prefixed prompts literally.
    export STEAM_CYGPATH=1 MSYS2_ARG_CONV_EXCL='*'
fi
exec "$steam_python" $steam_flag "$steam_flow" "$steam_command" "$@"

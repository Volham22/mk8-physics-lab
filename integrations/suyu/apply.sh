#!/bin/sh
set -eu

if [ "$#" -ne 1 ]; then
    printf '%s\n' 'Usage: apply.sh /path/to/suyu-checkout' >&2
    exit 2
fi
integration=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
checkout=$1
revision=2b16baf506886ab7df9c4df0b48ae43e047aa593
patch=$integration/suyu-v0.0.3.patch

if [ "$(git -C "$checkout" rev-parse HEAD)" != "$revision" ]; then
    printf 'Expected Suyu revision %s\n' "$revision" >&2
    exit 1
fi
if ! git -C "$checkout" apply --reverse --check "$patch" 2>/dev/null; then
    git -C "$checkout" apply "$patch"
fi
install -m 0644 "$integration/mk8lab_bridge.cpp" "$integration/mk8lab_bridge.h" "$checkout/src/suyu_cmd/"
install -m 0644 "$integration/integrity_storage_test.cpp" "$checkout/src/tests/"

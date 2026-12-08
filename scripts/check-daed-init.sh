#!/usr/bin/env bash
# Inspect procd arguments without starting the service or changing local state.
set -euo pipefail
cd "$(dirname "$0")/.."
record=()
fixture_enabled=1
config_load() { [[ "$1" == daed ]]; }
config_get_bool() { printf -v "$1" '%s' "$fixture_enabled"; }
config_get() { printf -v "$1" '%s' '0.0.0.0:12023'; }
ip() { printf '%s\n' 'default via 192.0.2.1'; }
mkdir() { [[ "$*" == '-p /etc/daed-rust' || "$*" == '-p /tmp/log/daed' ]]; }
chmod() { [[ "$*" == '700 /etc/daed-rust' ]]; }
procd_open_instance() { :; }
procd_close_instance() { :; }
procd_set_param() {
    if [[ "$1" == command ]]; then shift; record=("$@"); fi
}
function /usr/bin/daed { record=("$@"); }
source "${1:-PATCH/daed-pkg/daed/files/etc/init.d/daed}"
start_service
[[ "${record[*]}" == '/usr/bin/daed run -c /etc/daed-rust/ --state /etc/daed-rust/daed.db --listen 0.0.0.0:12023 --web-root /usr/share/daed/web --control /var/run/daed.sock' ]]
reload_service
[[ "${record[*]}" == 'reload --control /var/run/daed.sock --timeout 60s' ]]
fixture_enabled=0
record=()
start_service
[[ "${#record[@]}" == 0 ]]
echo 'PASS: Rust daed procd start, reload socket, custom listen port and disabled service.'

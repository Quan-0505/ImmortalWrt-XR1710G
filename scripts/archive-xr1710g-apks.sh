#!/usr/bin/env bash
# Collect built APKs from both device profiles after their manifests have passed.
set -euo pipefail
out=$(realpath -m "${1:?archive path required}")
shift
arch=aarch64_cortex-a53
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
root="$stage/custom-feeds"
mkdir -p "$root"
feeds=(app_airoha pon_drivers onu_config easytier openwrt_bandix luci_app_bandix helloworld pushbot ac_agent)
shopt -s nullglob
store_apk() {
    local source=$1 group=$2 dest
    dest="$root/$group/${source##*/}"
    mkdir -p "$root/$group"
    if [[ -e $dest ]]; then
        cmp "$source" "$dest"
    else
        cp "$source" "$dest"
    fi
}
for packages in "$@"; do
    test -d "$packages/$arch"
    for feed in "${feeds[@]}"; do
        for apk in "$packages/$arch/$feed"/*.apk; do store_apk "$apk" "$feed"; done
    done
    for group in base xr1710g packages luci; do
        for apk in "$packages/$arch/$group"/*.apk; do
            case ${apk##*/} in
            daed-*) store_apk "$apk" packages ;;
            luci-app-daed-*|luci-i18n-footstrap-zh-cn-*) store_apk "$apk" luci ;;
            appdpi-*|luci-app-appdpi-*|luci-i18n-appdpi-*|luci-theme-vantage-*|luci-app-vantage-*|luci-i18n-vantage-*)
                store_apk "$apk" base ;;
            esac
        done
    done
done
test -n "$(find "$root" -type f -name '*.apk' -print -quit)"
printf '%s\n' 'XR1710G 自定义软件包。安装时使用与设备固件同一构建的软件包。' > "$root/README.txt"
(
    cd "$root"
    find . -type f -name '*.apk' -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS
    sha256sum --check --strict SHA256SUMS
)
tar -czf "$out" -C "$stage" custom-feeds

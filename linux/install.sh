#!/bin/sh
# RelayProof · Linux x86-64 · per-user installer
set -eu
umask 077
fail() {
    printf '%s\n' "$1" >&2
    if [ -n "$DISPLAY_VALUE" ] && command -v zenity >/dev/null; then
        zenity --error --title=RelayProof --text="$1" 2>/dev/null || true
    fi
    exit 1
}
DISPLAY_VALUE=$(printenv DISPLAY || true)
[ "$(id -u)" != 0 ] || fail '请使用自己的桌面账户安装，无需 sudo。'
[ "$(uname -s)/$(uname -m)" = Linux/x86_64 ] || fail '需要 Ubuntu 或 Debian x86-64。'
case "$*" in
    ""|--no-launch) ;;
    *) printf '%s\n' '直接运行可安装并启动，使用 --no-launch 可只安装。'; exit 2 ;;
esac
data=$(printenv XDG_DATA_HOME || true)
[ -n "$data" ] || data="$HOME/.local/share"
app="$data/relayproof"
mkdir -p "$data/applications"
stage=$(mktemp -d "$data/.relayproof-install.XXXXXXXX")
cleanup() { rm -rf -- "$stage"; }
trap cleanup EXIT
trap 'exit 1' HUP INT TERM
printf '%s\n' '正在校验 RelayProof Linux 1.0.0 安装包…'
line=$(awk '/^__RELAYPROOF_ARCHIVE__$/{print NR+1;exit}' "$0")
[ -n "$line" ] || fail '安装包不完整。'
tail -n +"$line" -- "$0" > "$stage/payload.tar"
actual=$(sha256sum "$stage/payload.tar" | cut -d ' ' -f1)
[ "$actual" = '@@SHA256@@' ] || fail '安装包校验失败，请重新复制。'
tar -xf "$stage/payload.tar" -C "$stage" --no-same-owner -- RelayProof relayproof.svg LICENSE
chmod 700 "$stage/RelayProof"
mkdir -p "$app"
for file in relayproof.svg LICENSE RelayProof; do
    mv -f -- "$stage/$file" "$app/$file"
done
cat > "$stage/relayproof.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=RelayProof
Comment=按名称接续反重力与 Codex 任务
Exec="$app/RelayProof"
Path=$app
Icon=$app/relayproof.svg
StartupWMClass=RelayProof
Terminal=false
Categories=Development;
StartupNotify=false
DESKTOP
install -m 600 "$stage/relayproof.desktop" "$data/applications/relayproof.desktop"
desktop=""
if command -v xdg-user-dir >/dev/null; then
    desktop=$(xdg-user-dir DESKTOP 2>/dev/null || true)
fi
case "$desktop" in
    "$HOME"/*)
        if [ -d "$desktop" ]; then
            install -m 700 "$stage/relayproof.desktop" "$desktop/RelayProof.desktop"
            gio set "$desktop/RelayProof.desktop" metadata::trusted true 2>/dev/null || true
        fi ;;
esac
if command -v update-desktop-database >/dev/null; then
    update-desktop-database "$data/applications" >/dev/null 2>&1 || true
fi
cleanup
trap - EXIT HUP INT TERM
printf '%s\n' '已安装 RelayProof。可在应用菜单中搜索 RelayProof。'
if [ "$*" != "--no-launch" ] && [ -n "$DISPLAY_VALUE$(printenv WAYLAND_DISPLAY || true)" ]; then
    nohup "$app/RelayProof" </dev/null >/dev/null 2>&1 &
fi
exit 0
__RELAYPROOF_ARCHIVE__

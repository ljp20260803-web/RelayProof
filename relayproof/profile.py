"""Desktop credentials and opt-in local history. No key in reports or settings."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from .exchange import ENDPOINTS
from .report import public
from .sessions import SessionEntry, clean_user_text, extract_handoff, session_index  # noqa: F401
from .workflow import Halt, child_env


def home():
    if os.name == "nt":
        folder = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "RelayProof"
    else:
        folder = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "relayproof"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    return folder.resolve()


def write_private(target, data):
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as tmp:
        tmp.write(data)
    try:
        os.replace(tmp.name, target)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def protect(value, decrypt=False):
    import ctypes as c
    from ctypes.wintypes import DWORD

    class Blob(c.Structure):
        _fields_ = [("size", DWORD), ("ptr", c.c_void_p)]

    buf = c.create_string_buffer(value)
    src = Blob(len(value), c.cast(buf, c.c_void_p))
    out = Blob()
    crypto = c.windll.crypt32
    fn = crypto.CryptUnprotectData if decrypt else crypto.CryptProtectData
    if not fn(c.byref(src), None, None, None, None, 1, c.byref(out)):
        raise Halt("Windows DPAPI 无法访问凭据")
    try:
        return c.string_at(out.ptr, out.size)
    finally:
        c.windll.kernel32.LocalFree(c.c_void_p(out.ptr))


def _secret_service(provider, value):
    """Use the bundled D-Bus client on Linux desktops without secret-tool."""
    from contextlib import closing

    try:
        import secretstorage

        attrs = {"application": "relayproof", "provider": provider}
        with closing(secretstorage.dbus_init()) as bus:
            if value is None:
                item = next(secretstorage.search_items(bus, attrs), None)
                return item.get_secret().decode() if item else ""
            if value:
                collection = secretstorage.get_default_collection(bus)
                collection.create_item("RelayProof " + provider, attrs, value.encode(), replace=True)
            else:
                for item in secretstorage.search_items(bus, attrs):
                    item.delete()
            return ""
    except Exception:
        raise Halt("无法使用系统密钥库，请检查桌面密钥环是否已启动并解锁") from None


def store_key(provider, value=None, *, timeout=30):
    """None reads, empty string forgets, other values save with OS protection."""
    if provider not in ENDPOINTS:
        raise Halt("Unknown provider")
    if os.name == "nt":
        path = home() / (provider + ".dpapi")
        if value is None:
            return protect(path.read_bytes(), True).decode() if path.is_file() else ""
        if value:
            write_private(path, protect(value.encode()))
        else:
            path.unlink(missing_ok=True)
        return ""
    tool = shutil.which("secret-tool", path="/usr/bin:/bin")
    if not tool:
        return _secret_service(provider, value)
    args = ["lookup"] if value is None else (["store", "--label=RelayProof " + provider]
                                              if value else ["clear"])
    env = child_env()
    if getattr(sys, "frozen", False):
        env["LD_LIBRARY_PATH"] = env.get("LD_LIBRARY_PATH_ORIG", "")
    result = subprocess.run([tool, *args, "application", "relayproof", "provider", provider],
                            input=value or "", text=True, env=env, capture_output=True, timeout=timeout)
    if value is None and result.returncode == 1 and not result.stderr.strip():
        return ""
    if result.returncode:
        raise Halt("请先解锁系统密钥环，或选择仅本次使用")
    return result.stdout.strip() if value is None else ""


def activate(provider, value):
    if not value or not value.isascii() or not value.isprintable() or any(c.isspace() for c in value):
        raise Halt("请输入有效密钥，无需 Bearer 前缀")
    os.environ[ENDPOINTS[provider][1]] = value


def restore_saved_keys():
    """Load saved desktop credentials without replacing explicit session settings."""
    failed = []
    for provider, (_, variable) in ENDPOINTS.items():
        if os.getenv(variable):
            continue
        try:
            value = store_key(provider, timeout=1.5)
            if value:
                activate(provider, value)
        except (OSError, ValueError, Halt, subprocess.SubprocessError):
            failed.append(provider)
    return failed


def history_dir():
    folder = home() / "runs"
    folder.mkdir(mode=0o700, exist_ok=True)
    return folder


def remember(report, root, dialogue=None):
    handoffs = {key: step["notes"][0][:1800] for key, step in report.steps.items()
                if not key.startswith("Verify") and step["notes"]}
    data = {"project": str(root), "task": public(report.task)[:1500],
            "status": report.status, "handoffs": handoffs}
    if dialogue:
        tail, room = [], 400000
        for role, body in reversed(dialogue[-1000:]):
            if room <= 0:
                break
            text = public(body)[-room:]
            tail.append([role, text])
            room -= len(text)
        data["dialogue"] = tail[::-1]
    write_private(report.path.with_name("summary.json"),
                  json.dumps(data, ensure_ascii=False).encode())


def previous(root):
    for path in sorted(history_dir().glob("*/summary.json"), key=lambda p: p.stat().st_mtime,
                       reverse=True):
        try:
            data = json.loads(path.read_text("utf8"))
            if data.get("project") == str(root):
                return path.with_name("report.html"), json.dumps(
                    {k: data[k] for k in ("task", "status", "handoffs")}, ensure_ascii=False, indent=2)
        except (OSError, ValueError, KeyError, AttributeError):
            continue
    raise Halt("本项目暂无保存的历史")


def open_bundle(data, code):
    """Decrypt a portable profile. Never accept URLs or executable configuration."""
    import base64

    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    try:
        if not data.startswith(b"RP01") or not 32 < len(data) <= 16384:
            raise ValueError
        # The unlock code encodes 256 random bits. No user-chosen passwords.
        key = base64.b64decode(code.strip() + "=", altchars=b"-_", validate=True)
        if len(key) != 32:
            raise ValueError
        plain = AESGCM(key).decrypt(data[4:16], data[16:], data[:4])
        values = json.loads(plain)
        if not isinstance(values, dict) or set(values) not in ({"openai", "sta1n"},
                                                                 {"openai", "sta1n", "aliyun"}):
            raise ValueError
        for value in values.values():
            if (not isinstance(value, str) or not value or not value.isascii()
                    or not value.isprintable() or any(c.isspace() for c in value)):
                raise ValueError
        return values
    except (ValueError, InvalidTag, RecursionError):
        raise Halt("解锁码不正确或配置已损坏") from None


def task_index():
    """Local labels and directories only, never open a chat transcript."""
    return [
        (e.updated_at, e.source, e.title, e.folder, e.aliases)
        for e in session_index() if e.kind != "antigravity"
    ]


def save_team(team):
    write_private(home() / "team.json", json.dumps(team, ensure_ascii=False).encode())


def saved_team():
    try:
        return json.loads((home() / "team.json").read_text("utf8"))
    except (OSError, ValueError):
        return None

"""Authenticated model lists, bounded retries and account-specific private caches."""

import hashlib
import http.client
import json
import os
import socket
import ssl
import time
import urllib.error
import urllib.request

from .desktop_proxy import desktop_proxy
from .exchange import ENDPOINTS, api_opener
from .profile import home, write_private
from .workflow import Halt

LIMIT = 4_000_000
MAX_AGE = 7 * 24 * 3600


class AccessDenied(Halt):
    """Do not offer a stale list after the server rejects the current credentials."""


def _names(values):
    if not isinstance(values, list):
        return []
    return list(dict.fromkeys(n for n in values if isinstance(n, str) and n.isprintable() and 0 < len(n) <= 256))


def _cache_path(provider):
    return home() / f"models-{provider}.json"


def _account(provider):
    base, variable = ENDPOINTS[provider]
    key = os.getenv(variable, "")
    return hashlib.sha256((base + "\0" + key).encode()).hexdigest() if key else ""


def cached_catalog(provider):
    """Trust only recent data belonging to the selected account."""
    try:
        account = _account(provider)
        path = _cache_path(provider)
        if not account or path.is_symlink() or not path.is_file():
            return []
        info = path.stat()
        if info.st_nlink != 1 or info.st_size > LIMIT or not 0 <= time.time() - info.st_mtime <= MAX_AGE:
            return []
        data = json.loads(path.read_text(encoding="utf8"))
        if isinstance(data, dict) and data.get("account") == account:
            return _names(data.get("models"))
    except (OSError, ValueError, RecursionError):
        pass
    return []


def cache_catalog(provider, names):
    """Update only after the UI has checked the credential generation."""
    try:
        account = _account(provider)
        path = _cache_path(provider)
        if not names or not account:
            path.unlink(missing_ok=True)
            return
        data = json.dumps({"account": account, "models": _names(names)}, ensure_ascii=False).encode()
        if len(data) <= LIMIT:
            write_private(path, data)
    except OSError:
        pass  # A read-only profile must not prevent a live lookup.


def catalog(provider):
    """Retry only transient GET failures. Never retry a generation request here."""
    if provider not in ENDPOINTS:
        raise Halt("此平台已从桌面端移除，请重新选择模型")
    base, variable = ENDPOINTS[provider]
    key = os.getenv(variable)
    if not key:
        raise AccessDenied("尚未载入密钥，请在「API 平台连接」中设置")
    url = base + "models"
    proxy = None
    for attempt in range(2):
        # urllib may mutate the request when tunnelling. Start each attempt clean.
        request = urllib.request.Request(
            url, headers={"Authorization": "Bearer " + key, "Accept": "application/json"}
        )
        try:
            with api_opener(proxy=proxy).open(request, timeout=12) as response:
                data = response.read(LIMIT + 1)
                if len(data) <= LIMIT and isinstance(response.length, int) and response.length > 0:
                    raise http.client.IncompleteRead(data, response.length)
            if len(data) > LIMIT:
                raise Halt("模型目录超过大小限制，请手动输入模型 ID")
            result = json.loads(data)
            rows = result.get("data") if isinstance(result, dict) else None
            if not isinstance(rows, list):
                raise Halt("平台返回的目录格式不正确，请稍后刷新")
            names = _names([row.get("id") for row in rows if isinstance(row, dict)])
            if not names:
                raise Halt("账号目录为空，请检查模型权限或手动输入 ID")
            return names
        except urllib.error.HTTPError as exc:
            code = exc.code
            exc.close()
            if code in (401, 403):
                hint = "密钥未通过认证" if code == 401 else "账号无权访问目录"
                raise AccessDenied(f"HTTP {code} · {hint}，请检查平台连接") from None
            if code == 429:
                raise Halt("HTTP 429 · 目录请求受限，请稍后刷新") from None
            if code not in (408, 500, 502, 503, 504):
                raise Halt(f"HTTP {code} · 无法读取平台目录") from None
            reason = f"平台暂时不可用（HTTP {code}）"
        except (ValueError, RecursionError):
            raise Halt("目录响应不是有效的 JSON，请检查网络或代理") from None
        except (OSError, http.client.HTTPException) as exc:
            cause = getattr(exc, "reason", exc)
            if isinstance(cause, ssl.SSLCertVerificationError):
                raise Halt("服务器证书验证失败，请检查系统时间和网络") from None
            if isinstance(cause, TimeoutError):
                reason = "目录请求超时"
            elif isinstance(cause, socket.gaierror):
                reason = "无法解析平台域名"
            elif isinstance(cause, ssl.SSLError):
                reason = "TLS 连接中断"
            elif isinstance(cause, http.client.IncompleteRead):
                reason = "模型目录接收不完整"
            elif isinstance(cause, ConnectionRefusedError):
                reason = "目录连接被拒绝"
            elif isinstance(cause, ConnectionResetError):
                reason = "目录连接被重置"
            else:
                reason = "目录连接中断"
            if not attempt:
                proxy = desktop_proxy(url)
        if attempt:
            retry = "已通过系统代理重试" if proxy else "已重试一次"
            raise Halt(f"{reason}，{retry}，请检查网络或代理")
        time.sleep(0.6)

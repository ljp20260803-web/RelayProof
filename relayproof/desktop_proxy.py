"""Local Linux desktop proxy for API calls and catalog recovery."""

import ast
import fnmatch
import subprocess
import sys
import urllib.request
from urllib.parse import urlsplit

from .workflow import child_env


def _setting(section, key):
    # Read individual settings only. Never request proxy credentials.
    result = subprocess.run(
        ["/usr/bin/gsettings", "get", "org.gnome.system.proxy" + section, key],
        env=child_env(), capture_output=True, text=True, check=True, timeout=1,
    )
    return ast.literal_eval(result.stdout.strip().removeprefix("@as "))


def desktop_proxy(url):
    """Respect explicitly configured routes and GNOME exclusions. Only use local proxies."""
    if not sys.platform.startswith("linux"):
        return None
    host = urlsplit(url).hostname
    env = urllib.request.getproxies()
    if not host or env.get("https") or urllib.request.proxy_bypass_environment(host, env):
        return None
    try:
        if _setting("", "mode") != "manual":
            return None
        ignored = _setting("", "ignore-hosts")
        if not isinstance(ignored, list) or any(
            fnmatch.fnmatchcase(host, rule.lower()) or host.endswith("." + rule.lower().lstrip("."))
            for rule in ignored if isinstance(rule, str)
        ):
            return None
        proxy = _setting(".https", "host")
        section = ".https" if proxy else ".http"
        if not proxy:
            proxy = _setting(section, "host")
        if proxy not in ("localhost", "127.0.0.1", "::1"):
            return None
        port = _setting(section, "port")
        if type(port) is int and 0 < port <= 65535:
            return f"http://{'[::1]' if proxy == '::1' else proxy}:{port}"
    except (OSError, ValueError, SyntaxError, subprocess.SubprocessError):
        pass
    return None

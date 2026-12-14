"""Entry point for the Windows and Linux standalone builds."""
import os
import sys
import tempfile
from pathlib import Path

from relayproof.cli import main
from relayproof.desktop import Desktop


def smoke():
    """Exercise the actual bundled Tk application without credentials or external tools."""
    import tkinter as tk

    with tempfile.TemporaryDirectory() as tmp:
        for key in list(os.environ):
            if key.upper().endswith("_API_KEY"):
                os.environ.pop(key)
        os.environ.update(PATH="", LOCALAPPDATA=tmp, XDG_STATE_HOME=tmp)
        root = tk.Tk()
        app = Desktop(root)
        result = [1]

        def check():
            if app.running:
                root.after(80, check)
                return
            if (app.status.get() == "通过" and app.path is not None and app.path.is_file()
                    and "Verification exit 0" in app.log.get("1.0", "end")
                    and all(s.get() == "OpenAI API" for s, _, _ in app.rows.values())):
                result[0] = 0
            root.destroy()

        root.after(200, lambda: app.start(True))
        root.after(500, check)
        root.after(20000, root.destroy)
        root.mainloop()
        return result[0]


if __name__ == "__main__":
    if getattr(sys, "frozen", False):
        import certifi
        os.environ.setdefault("SSL_CERT_FILE", certifi.where())
    if sys.argv[1:] == ["--smoke-test"]:
        raise SystemExit(smoke())
    raise SystemExit(main(sys.argv[1:] or ["gui"]))

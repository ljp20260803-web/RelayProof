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
        assert app.permission.get() == "请求批准" and app.read_limit.get() == "2"
        app.permission.set("完全访问权限")
        app.project.set(tmp)
        assert app.permission.get() == "请求批准"
        app.read_limit.set("0")
        app.preset(True)
        assert [s.get() for s, _, _ in app.rows.values()] == ["STA1N"] * 2 + ["OpenAI API"] * 2
        assert "gemini" in app.rows["Plan"][1].get() and "claude" in app.rows["Refine"][1].get()
        assert app.proof.get() == "无本地实测"
        app.task.insert("1.0", "first\nsecond")
        assert app.task.get("1.0", "end-1c").splitlines() == ["first", "second"]
        app.toggle_budget()
        app.toggle_budget()
        app.preset(True, aliyun=True)
        assert app.rows["Review"][0].get() == "阿里云"
        assert app.rows["Review"][1].get() == "kimi-k3.1-pro"
        app.cache["sta1n"] = ["gemini-test-a", "gemini-test-b", "claude-test"]
        app.populate("sta1n")
        member = app.add_member("Plan")
        query, results, confirm = app.browse_models(member)
        assert results.size() == 3
        query.set("gemini")
        assert results.size() == 2
        confirm()
        assert len(app.rows[member][1]["values"]) == 3
        assert app.chosen()[member] == "sta1n:gemini-test-a"
        from relayproof.planning import MODES
        assert app.mode.get() == MODES[1] and "最多 7 次" in app.call_count.get()
        app.mode.set(MODES[0])
        assert "最多 5 次" in app.call_count.get()
        app.mode.set(MODES[2])
        assert "最多 9 次" in app.call_count.get()
        app.mode.set(MODES[3])
        app.custom.set("5")
        assert "最多 13 次" in app.call_count.get()
        app.save_selection()
        app.mode.set(MODES[1])
        app.remove_member(member)
        assert app.restore_selection() and len(app.rows) == 5
        assert app.mode.get() == MODES[3] and app.custom.get() == "5"
        app.preset(False)
        result = [1]

        def check():
            if app.running:
                root.after(80, check)
                return
            if (app.status.get() == "通过" and app.path is not None and app.path.is_file()
                    and "跳过 6 次规划调用" in app.log.get("1.0", "end")
                    and "Verification exit 0" in app.log.get("1.0", "end")
                    and "退出码 0" in app.proof.get()
                    and all(app.log.tag_ranges(tag) for tag in ("proof", "model", "change"))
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

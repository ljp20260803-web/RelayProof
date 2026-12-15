"""Standalone Linux entry point. No user credentials are embedded in the executable."""

import os
import sys

import certifi

import desktop_app


def check_qt():
    from PyQt5.QtWidgets import QApplication, QPushButton

    from relayproof.desktop_qt import Window
    from relayproof.ui_sessions import SessionPicker

    app = QApplication(sys.argv[:1])
    window = Window()
    window.show()
    app.processEvents()
    labels = {b.text().strip() for b in window.findChildren(QPushButton)}
    assert {"反重力任务", "Codex 任务"} <= labels and SessionPicker
    print("Qt OK", window.connected.text())
    window.close()
    return 0


def check_catalogs():
    """Run the same authenticated, read-only catalog refresh as the Qt picker."""
    from PyQt5.QtCore import QTimer
    from PyQt5.QtWidgets import QApplication

    from relayproof.desktop_qt import Window
    from relayproof.exchange import ENDPOINTS

    app = QApplication(sys.argv[:1])
    window = Window()
    pending = {name for name, (_, var) in ENDPOINTS.items() if os.getenv(var)}
    if not pending:
        print("未载入平台密钥")
        return 1
    errors = []

    def done(provider, version, items, error, denied):
        if provider not in pending:
            return
        if error:
            errors.append(provider)
        print(provider, error or f"{len(items)} 个模型", flush=True)
        pending.remove(provider)
        if not pending:
            app.quit()

    window.catalog_result.connect(done)
    for provider in sorted(pending):
        window.load(provider)
    QTimer.singleShot(45000, app.quit)
    app.exec_()
    for provider in sorted(pending):
        print(provider, "目录刷新超时")
    return int(bool(pending or errors))


def main():
    os.environ.setdefault("SSL_CERT_FILE", certifi.where())
    if sys.argv[1:] == ["--version"]:
        print("RelayProof Linux 1.0.0")
        return 0
    if sys.argv[1:] == ["--check-catalogs"]:
        return check_catalogs()
    if sys.argv[1:] == ["--last-chat"]:
        from relayproof.desktop_qt import launch_qt
        return launch_qt(resume=True)
    if sys.argv[1:] == ["--check-qt"]:
        return check_qt()
    if sys.argv[1:] == ["--smoke-test"]:
        return desktop_app.smoke()
    return desktop_app.main(sys.argv[1:] or ["gui"])


if __name__ == "__main__":
    raise SystemExit(main())

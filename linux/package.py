"""Package the public Linux desktop from an explicit list of three files."""

import argparse
import hashlib
import io
import os
import tarfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def build(binary, output):
    if output.exists():
        raise SystemExit("输出文件已存在，请使用其他文件名。")
    with io.BytesIO() as buf:
        with tarfile.open(fileobj=buf, mode="w", format=tarfile.USTAR_FORMAT) as tar:
            for path in (binary, ROOT / "linux/relayproof.svg", ROOT / "LICENSE"):
                if not path.is_file() or path.is_symlink():
                    raise ValueError(path)
                info = tar.gettarinfo(str(path), arcname=path.name)
                info.uid = info.gid = 0
                info.uname = info.gname = ""
                with path.open("rb") as source:
                    tar.addfile(info, source)
        data = buf.getvalue()
    template = (ROOT / "linux/install.sh").read_bytes()
    header = template.replace(b"@@SHA256@@", hashlib.sha256(data).hexdigest().encode())
    with tempfile.NamedTemporaryFile(dir=output.parent) as tmp:
        tmp.write(header)
        tmp.write(data)
        tmp.flush()
        os.fchmod(tmp.fileno(), 0o700)
        os.link(tmp.name, output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.binary.name != "RelayProof" or not args.binary.is_file():
        parser.error("请指定 PyInstaller 生成的 RelayProof 可执行文件")
    build(args.binary, args.output)

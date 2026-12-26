"""Offline PEP 517 wheel backend. No build-time downloads or third-party code."""
import base64
import csv
import hashlib
import io
from pathlib import Path
import tarfile
import zipfile

ROOT = Path(__file__).parent
NAME = "athena_codejudge-0.1.0"


def build_wheel(wheel_directory, config_settings=None, metadata_directory=None):
    target = Path(wheel_directory) / (NAME + "-py3-none-any.whl")
    files = {str(p.relative_to(ROOT / "src")): p.read_bytes()
             for p in sorted((ROOT / "src").rglob("*"))
             if p.is_file() and p.suffix in {".py", ".json"}}
    info = NAME + ".dist-info/"
    files[info + "METADATA"] = b"Metadata-Version: 2.1\nName: athena-codejudge\nVersion: 0.1.0\nRequires-Python: >=3.11\nSummary: Local static coding evaluation\n\n"
    files[info + "WHEEL"] = b"Wheel-Version: 1.0\nGenerator: codejudge_build\nRoot-Is-Purelib: true\nTag: py3-none-any\n"
    files[info + "entry_points.txt"] = b"[console_scripts]\nathena-judge = codejudge.cli:main\n"
    record = io.StringIO()
    writer = csv.writer(record, lineterminator="\n")
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in sorted(files.items()):
            archive.writestr(name, data)
            digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode()
            writer.writerow((name, "sha256=" + digest, len(data)))
        writer.writerow((info + "RECORD", "", ""))
        archive.writestr(info + "RECORD", record.getvalue())
    return target.name


def build_sdist(sdist_directory, config_settings=None):
    target = Path(sdist_directory) / (NAME + ".tar.gz")
    with tarfile.open(target, "w:gz") as archive:
        for path in sorted(ROOT.rglob("*")):
            relative = path.relative_to(ROOT)
            if path.is_file() and not any(p in {"__pycache__", "dist", ".venv", "node_modules"} for p in relative.parts):
                archive.add(path, arcname=str(Path(NAME) / relative), recursive=False)
    return target.name

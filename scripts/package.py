"""Build and inspect reproducible runtime and source archives from explicit allowlists."""

from __future__ import annotations

import ast
import hashlib
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path, PurePosixPath
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import yaml

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT.parent / "dist"
NAME = "astrbot_plugin_yunqi"
MAX_BYTES = 16_000_000
FILES = (
    "main.py",
    "__init__.py",
    "metadata.yaml",
    "CHANGELOG.md",
    "requirements.txt",
    "LICENSE",
    "README.md",
    "README.webp",
    "NOTICE.md",
    "logo.png",
)
SOURCE = (
    "AGENTS.md",
    "ruff.toml",
    ".gitattributes",
    ".gitignore",
    "scripts/package.py",
    "frontend/package.json",
    "frontend/pnpm-lock.yaml",
    "frontend/index.html",
    "frontend/vite.config.ts",
    "frontend/tsconfig.json",
)
SUFFIXES = {
    "yunqi": {".py"},
    "yunqi/storage/migrations": {".sql"},
    "resources": {".json"},
    "docs": {".md"},
    "docs/zh/assets": {".webp"},
    "views/dashboard": {".js", ".css", ".html", ".png", ".svg", ".webp", ".woff2"},
}
DEVELOPMENT = {
    "frontend/src": {".ts", ".vue", ".svg", ".webp", ".css"},
    "frontend/public": {".svg"},
    "frontend/tests": {".ts"},
    "tests": {".py"},
}


def collect(source: bool) -> list[Path]:
    """Collect only plugin source, user documentation and compiled resources."""
    items = {ROOT / path for path in FILES}
    folders = SUFFIXES.copy()
    if source:
        items.update(ROOT / path for path in SOURCE)
        folders.update(DEVELOPMENT)
    for folder, ext in folders.items():
        for path in (ROOT / folder).rglob("*"):
            if path.is_file() and path.suffix in ext:
                items.add(path)
    for path in items:
        if (
            path.is_symlink()
            or not path.is_file()
            or not path.resolve().is_relative_to(ROOT)
        ):
            raise ValueError(f"Invalid input {path}")
        if path.suffix == ".py":
            ast.parse(path.read_bytes(), filename=str(path))
        if path.suffix == ".json":
            json.loads(path.read_text("utf-8"))
    return sorted(items, key=lambda p: p.relative_to(ROOT).as_posix())


def inspect_zip(archive: Path, prefix: str, items: list[Path]) -> None:
    """Check distributable bytes, archive paths and every file against its input."""
    expected = {prefix + p.relative_to(ROOT).as_posix(): p for p in items}
    size = archive.stat().st_size
    with ZipFile(archive) as z:
        if size >= MAX_BYTES:
            largest = sorted(z.infolist(), key=lambda i: i.compress_size, reverse=True)[:10]
            for i in largest:
                print(f"{i.compress_size:>10,}  {i.filename}")
            raise ValueError(
                f"Release too large: {size:,} bytes (must be below {MAX_BYTES:,})"
            )
        entries = [i.filename for i in z.infolist() if not i.is_dir()]
        if (
            len(entries) != len(expected)
            or set(entries) != expected.keys()
            or z.testzip() is not None
        ):
            raise ValueError(
                f"Archive mismatch: {sorted(set(entries) ^ expected.keys())[:10]}"
            )
        for entry, path in expected.items():
            if z.read(entry) != path.read_bytes():
                raise ValueError(f"File changed during packaging: {entry}")
    print(
        f"{archive.stem}  {len(items)} files  {size:,} bytes  {size / 1e6:.6f} MB  margin {MAX_BYTES - size:,} bytes"
    )


def bundle(version: str, *, source: bool) -> Path:
    """Write a fixed-layout archive, check CRCs and verify its exact file list."""
    target = DIST / f"{NAME}-v{version}{'-source' if source else ''}.zip"
    temp = target.with_suffix(".part")
    items = collect(source)
    try:
        with ZipFile(temp, "w", compression=ZIP_DEFLATED, compresslevel=9) as z:
            for path in items:
                name = (PurePosixPath(NAME) / path.relative_to(ROOT).as_posix()).as_posix()
                info = ZipInfo(name, (2026, 1, 1, 0, 0, 0))
                info.create_system = 3
                info.external_attr = 0o100644 << 16
                z.writestr(
                    info, path.read_bytes(), compress_type=ZIP_DEFLATED, compresslevel=9
                )
        inspect_zip(temp, NAME + "/", items)
        temp.replace(target)
    finally:
        temp.unlink(missing_ok=True)
    return target


def market_preview(version: str) -> Path:
    """Simulate the Git archive in an isolated index without touching the developer's repo."""
    target = DIST / f"{NAME}-v{version}-market-local.zip"
    prefix = NAME + "-main/"
    with tempfile.TemporaryDirectory(prefix="market-", dir=DIST) as folder:
        checkout = Path(folder) / "repo"
        checkout.mkdir()
        for file in collect(True):
            out = checkout / file.relative_to(ROOT)
            out.parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(file, out)

        def git(*args: str) -> str:
            return subprocess.run(
                ["git", "-c", "core.autocrlf=false", "-c", "core.safecrlf=false", *args],
                cwd=checkout,
                check=True,
                stdout=subprocess.PIPE,
                text=True,
            ).stdout.strip()

        git("init", "-q")
        git("add", "-f", "--all", "--", ".")
        tree = git("write-tree")
        temp = Path(folder) / target.name
        git(
            "archive",
            "--format=zip",
            "--prefix=" + prefix,
            "--mtime=2026-01-01T00:00:00Z",
            "--output=" + str(temp),
            tree,
        )
        inspect_zip(temp, prefix, collect(False))
        temp.replace(target)
    return target


def main() -> None:
    """Reject incomplete builds and keep metadata, runtime and UI versions in sync."""
    metadata = yaml.safe_load((ROOT / "metadata.yaml").read_text("utf-8"))
    version = str(metadata["version"])
    if not re.fullmatch(r"\d+\.\d+\.\d+", version) or metadata["name"] != NAME:
        raise ValueError("Unexpected metadata")
    if json.loads((ROOT / "frontend/package.json").read_text("utf8"))["version"] != version:
        raise ValueError("Dashboard version differs from plugin metadata")
    if f'VERSION = "{version}"' not in (ROOT / "yunqi/__init__.py").read_text("utf8"):
        raise ValueError("Runtime version differs from plugin metadata")
    index = ROOT / "views/dashboard/index.html"
    html = index.read_text("utf-8")
    refs = re.findall(r'(?:src|href)="([^"]+)"', html)
    if not refs or any(
        not r.startswith("./") or not (index.parent / r).is_file() for r in refs
    ):
        raise ValueError("Compile the dashboard with pnpm build first")
    # Follow Vite's static and lazy chunk references as well as CSS assets.
    queue = [(index.parent / r).resolve() for r in refs]
    seen = set()
    while queue:
        file = queue.pop()
        if file in seen:
            continue
        if not file.is_relative_to(index.parent) or not file.is_file():
            raise ValueError(f"Broken dashboard dependency: {file.name}")
        seen.add(file)
        if file.suffix in {".css", ".js"}:
            for item in re.findall(
                r"""["'`(]((?:\./|assets/|(?=[\w.-]+-[\w-]{8}\.))[\w./-]+\.(?:js|css|svg|png|webp|woff2))["'`)]""",
                file.read_text("utf8"),
            ):
                queue.append(
                    (
                        (index.parent if item.startswith("assets/") else file.parent) / item
                    ).resolve()
                )
    stale = {f for f in (index.parent / "assets").rglob("*") if f.is_file()} - seen
    if stale:
        raise ValueError(f"Unreachable dashboard files: {sorted(stale)}")
    for folder in ("frontend/src", "frontend/public"):
        if any(
            f.stat().st_mtime_ns > index.stat().st_mtime_ns
            for f in (ROOT / folder).rglob("*")
            if f.is_file()
        ):
            raise ValueError("Dashboard sources are newer than the compiled bundle")
    if (
        not (ROOT / "resources/prompts.json").is_file()
        or not (ROOT / "resources/examples.json").is_file()
    ):
        raise ValueError("Missing prompts")
    scripts = sorted((ROOT / "yunqi/storage/migrations").glob("*.sql"))
    if len(scripts) < 23 or any(
        not f.name.startswith(f"{i:03d}_") for i, f in enumerate(scripts, 1)
    ):
        raise ValueError("Incomplete migration chain")
    DIST.mkdir(parents=True, exist_ok=True)
    if (ROOT / "_conf_schema.json").exists():
        raise ValueError("Remove the obsolete host schema before packaging")
    outputs = [
        bundle(version, source=False),
        bundle(version, source=True),
    ]
    market_preview(version)
    (DIST / "SHA256SUMS.txt").write_text(
        "".join(
            f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n" for p in outputs
        ),
        encoding="ascii",
        newline="\n",
    )


if __name__ == "__main__":
    main()

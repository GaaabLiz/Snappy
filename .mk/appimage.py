"""Build a pinned x86_64 AppImage from a PyInstaller one-file executable."""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

APPIMAGETOOL_VERSION = "1.9.1"
APPIMAGETOOL_SHA256 = "ed4ce84f0d9caff66f50bcca6ff6f35aae54ce8135408b3fa33abfc3cb384eb0"
RUNTIME_VERSION = "20251108"
RUNTIME_SHA256 = "2fca8b443c92510f1483a883f60061ad09b46b978b2631c807cd873a47ec260d"
CHUNK_SIZE = 1024 * 1024


def _download_tool(url: str, target: Path, expected_digest: str) -> Path:
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.is_file() and _sha256(target) == expected_digest:
        return target

    temporary = target.with_suffix(target.suffix + ".part")
    digest = hashlib.sha256()
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "python-ci-make-template"})
        with (
            urllib.request.urlopen(request, timeout=60) as response,
            temporary.open("wb") as output,
        ):
            if urlparse(response.geturl()).scheme != "https":
                raise RuntimeError(f"Refusing a non-HTTPS AppImage tool URL: {response.geturl()}")
            while chunk := response.read(CHUNK_SIZE):
                output.write(chunk)
                digest.update(chunk)
        if digest.hexdigest() != expected_digest:
            raise RuntimeError(f"SHA-256 mismatch for {target.name}.")
        temporary.replace(target)
        target.chmod(target.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        return target
    finally:
        temporary.unlink(missing_ok=True)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(CHUNK_SIZE):
            digest.update(chunk)
    return digest.hexdigest()


def _escape_desktop(value: str) -> str:
    return value.replace("\\", "\\\\").replace("\n", " ").replace("\r", " ")


def build_appimage(
    executable: Path,
    icon: Path,
    output: Path,
    *,
    app_id: str,
    app_name: str,
    version: str,
    repository_url: str,
    source_date_epoch: int,
) -> None:
    if not executable.is_file():
        raise FileNotFoundError(f"PyInstaller executable not found: {executable}")
    if not icon.is_file() or icon.suffix.lower() != ".png":
        raise ValueError(f"AppImage icon must be an existing PNG file: {icon}")
    parsed_repository = urlparse(repository_url.rstrip("/"))
    if parsed_repository.scheme != "https" or parsed_repository.netloc != "github.com":
        raise ValueError("PROJECT_REPOSITORY_URL must be an HTTPS GitHub repository URL.")
    if not app_id or any(
        character not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-"
        for character in app_id
    ):
        raise ValueError(
            "The app identifier may contain only letters, numbers, underscores, and hyphens."
        )

    build_dir = Path("build") / "appimage"
    tool_dir = build_dir / "tools"
    appimagetool = _download_tool(
        f"https://github.com/AppImage/appimagetool/releases/download/{APPIMAGETOOL_VERSION}/appimagetool-x86_64.AppImage",
        tool_dir / "appimagetool-x86_64.AppImage",
        APPIMAGETOOL_SHA256,
    )
    runtime = _download_tool(
        f"https://github.com/AppImage/type2-runtime/releases/download/{RUNTIME_VERSION}/runtime-x86_64",
        tool_dir / "runtime-x86_64",
        RUNTIME_SHA256,
    )

    build_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="appdir-", dir=build_dir) as temporary_dir:
        app_dir = Path(temporary_dir) / f"{app_id}.AppDir"
        binary_dir = app_dir / "usr" / "bin"
        applications_dir = app_dir / "usr" / "share" / "applications"
        icons_dir = app_dir / "usr" / "share" / "icons" / "hicolor" / "256x256" / "apps"
        binary_dir.mkdir(parents=True)
        applications_dir.mkdir(parents=True)
        icons_dir.mkdir(parents=True)

        shutil.copy2(executable, binary_dir / app_id)
        shutil.copy2(icon, icons_dir / f"{app_id}.png")
        shutil.copy2(icon, app_dir / ".DirIcon")
        app_run = app_dir / "AppRun"
        app_run.write_text(
            "#!/bin/sh\n"
            'APPDIR="$(dirname "$(readlink -f "$0")")"\n'
            f'exec "$APPDIR/usr/bin/{app_id}" "$@"\n',
            encoding="utf-8",
        )
        app_run.chmod(0o755)

        desktop_file = (
            "[Desktop Entry]\n"
            "Type=Application\n"
            f"Name={_escape_desktop(app_name)}\n"
            "Exec=AppRun\n"
            f"Icon={app_id}\n"
            "Terminal=false\n"
            "Categories=Utility;\n"
            f"X-AppImage-Version={version}\n"
        )
        (app_dir / f"{app_id}.desktop").write_text(desktop_file, encoding="utf-8")
        (applications_dir / f"{app_id}.desktop").write_text(desktop_file, encoding="utf-8")

        for path in app_dir.rglob("*"):
            if path.is_file() and not path.is_symlink():
                path.chmod(path.stat().st_mode & 0o755 | 0o644)
            os.utime(path, (source_date_epoch, source_date_epoch), follow_symlinks=False)
        os.utime(app_dir, (source_date_epoch, source_date_epoch))

        output.parent.mkdir(parents=True, exist_ok=True)
        update_info = (
            f"zsync|{repository_url.rstrip('/')}/releases/download/v{version}/{output.name}.zsync"
        )
        command = [
            str(appimagetool),
            "--appimage-extract-and-run",
            "--runtime-file",
            str(runtime),
            "--no-appstream",
            "--updateinformation",
            update_info,
            str(app_dir),
            str(output),
        ]
        environment = os.environ.copy()
        environment["ARCH"] = "x86_64"
        environment["SOURCE_DATE_EPOCH"] = str(source_date_epoch)
        subprocess.run(command, env=environment, check=True)
    if not output.is_file() or not output.with_name(output.name + ".zsync").is_file():
        raise RuntimeError("appimagetool did not create both the AppImage and zsync files.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--executable", type=Path, required=True)
    parser.add_argument("--icon", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--app-id", required=True)
    parser.add_argument("--app-name", required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--repository-url", required=True)
    parser.add_argument("--source-date-epoch", type=int, required=True)
    args = parser.parse_args()
    try:
        build_appimage(
            args.executable,
            args.icon,
            args.output,
            app_id=args.app_id,
            app_name=args.app_name,
            version=args.version,
            repository_url=args.repository_url,
            source_date_epoch=args.source_date_epoch,
        )
    except Exception as error:
        print(f"[appimage] Error: {error}", file=sys.stderr)
        return 1
    print(f"[appimage] Built {args.output} and its zsync update metadata.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from . import APP_NAME, GITHUB_REPO, __version__, __version_code__

UPDATE_JSON_URL = (
    f"https://github.com/{GITHUB_REPO}/releases/latest/download/update.json"
)
RELEASES_API_URL = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
DEFAULT_EXE_NAME = f"{APP_NAME}.exe"
USER_AGENT = f"{APP_NAME}/{__version__}"


@dataclass(frozen=True)
class UpdateInfo:
    version_name: str
    version_code: int
    download_url: str
    sha256: str
    notes: str
    release_url: str
    mandatory: bool = False


def parse_semver(version: str) -> tuple[int, ...]:
    cleaned = version.strip().lstrip("vV")
    parts: list[int] = []
    for piece in cleaned.split("."):
        digits = "".join(ch for ch in piece if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple(parts) or (0,)


def is_newer_version(
    remote_version_name: str,
    remote_version_code: int,
    current_version_name: str = __version__,
    current_version_code: int = __version_code__,
) -> bool:
    if remote_version_code > 0 and current_version_code > 0:
        if remote_version_code != current_version_code:
            return remote_version_code > current_version_code
    return parse_semver(remote_version_name) > parse_semver(current_version_name)


def _http_get_json(url: str, timeout: float = 8.0) -> dict:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8")
        return json.loads(raw)


def _parse_update_json(data: dict) -> UpdateInfo | None:
    version_name = str(data.get("versionName") or data.get("version") or "").strip()
    if not version_name:
        return None
    try:
        version_code = int(data.get("versionCode") or 0)
    except (TypeError, ValueError):
        version_code = 0

    exe_name = str(data.get("exe") or data.get("asset") or DEFAULT_EXE_NAME).strip()
    download_url = str(
        data.get("downloadUrl")
        or f"https://github.com/{GITHUB_REPO}/releases/download/v{version_name.lstrip('vV')}/{exe_name}"
    ).strip()
    sha256 = str(data.get("sha256") or "").strip().lower()
    notes = str(data.get("notes") or "").strip()
    release_url = str(
        data.get("releaseUrl")
        or f"https://github.com/{GITHUB_REPO}/releases/tag/v{version_name.lstrip('vV')}"
    ).strip()
    mandatory = bool(data.get("mandatory", False))

    return UpdateInfo(
        version_name=version_name.lstrip("vV"),
        version_code=version_code,
        download_url=download_url,
        sha256=sha256,
        notes=notes,
        release_url=release_url,
        mandatory=mandatory,
    )


def _parse_github_release_api(data: dict) -> UpdateInfo | None:
    tag = str(data.get("tag_name") or "").strip()
    if not tag:
        return None
    version_name = tag.lstrip("vV")
    assets = data.get("assets") or []
    download_url = ""
    for asset in assets:
        name = str(asset.get("name") or "")
        if name.lower() == DEFAULT_EXE_NAME.lower() or name.lower().endswith(".exe"):
            download_url = str(asset.get("browser_download_url") or "")
            if name.lower() == DEFAULT_EXE_NAME.lower():
                break
    if not download_url:
        return None

    body = str(data.get("body") or "").strip()
    notes = " · ".join(
        line.strip().lstrip("-* ").strip()
        for line in body.splitlines()
        if line.strip() and not line.strip().startswith("#")
    )[:300]

    return UpdateInfo(
        version_name=version_name,
        version_code=0,
        download_url=download_url,
        sha256="",
        notes=notes,
        release_url=str(data.get("html_url") or f"https://github.com/{GITHUB_REPO}/releases/latest"),
        mandatory=False,
    )


def check_for_updates(
    timeout: float = 8.0,
    current_version: str = __version__,
    current_version_code: int = __version_code__,
    update_json_url: str = UPDATE_JSON_URL,
    releases_api_url: str = RELEASES_API_URL,
) -> UpdateInfo | None:
    """Verifica se há versão mais recente no GitHub Releases. Retorna UpdateInfo ou None."""
    info: UpdateInfo | None = None
    last_error: Exception | None = None

    try:
        data = _http_get_json(update_json_url, timeout=timeout)
        info = _parse_update_json(data)
    except Exception as exc:
        last_error = exc

    if info is None:
        try:
            api_data = _http_get_json(releases_api_url, timeout=timeout)
            info = _parse_github_release_api(api_data)
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return None
            raise RuntimeError(f"Erro ao consultar atualizações (HTTP {exc.code}).") from exc
        except Exception as exc:
            if isinstance(last_error, urllib.error.HTTPError) and last_error.code == 404:
                return None
            raise RuntimeError(f"Não foi possível conectar ao servidor de atualizações: {exc}") from exc

    if info is None:
        return None

    if not is_newer_version(
        info.version_name,
        info.version_code,
        current_version_name=current_version,
        current_version_code=current_version_code,
    ):
        return None

    return info


def compute_sha256(file_path: str | Path) -> str:
    h = hashlib.sha256()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest().lower()


def verify_sha256(file_path: str | Path, expected_sha256: str) -> bool:
    expected = expected_sha256.strip().lower()
    if not expected:
        return True
    return compute_sha256(file_path) == expected


def download_update(
    info: UpdateInfo,
    dest_path: str | Path | None = None,
    progress_callback: Callable[[int, int], None] | None = None,
    timeout: float = 30.0,
) -> Path:
    """Baixa o executável da nova versão e valida o SHA-256 (se informado)."""
    if dest_path is None:
        tmp_dir = Path(tempfile.mkdtemp(prefix="posterprintjm_update_"))
        target = tmp_dir / DEFAULT_EXE_NAME
    else:
        target = Path(dest_path)
        target.parent.mkdir(parents=True, exist_ok=True)

    req = urllib.request.Request(
        info.download_url,
        headers={"User-Agent": USER_AGENT},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        total_bytes = int(resp.headers.get("Content-Length") or 0)
        downloaded = 0
        with open(target, "wb") as out:
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                out.write(chunk)
                downloaded += len(chunk)
                if progress_callback:
                    progress_callback(downloaded, total_bytes)

    if info.sha256 and not verify_sha256(target, info.sha256):
        try:
            target.unlink(missing_ok=True)
        except OSError:
            pass
        raise ValueError(
            "A verificação de integridade (SHA-256) do arquivo baixado falhou. "
            "A atualização foi cancelada por segurança."
        )

    return target


def is_frozen_executable() -> bool:
    return bool(getattr(sys, "frozen", False))


def apply_windows_exe_update(new_exe_path: Path) -> None:
    """Agenda a substituição do executável atual após o encerramento e reinicia o app."""
    if not is_frozen_executable():
        raise RuntimeError(
            "A substituição automática só se aplica quando o app está rodando como .exe."
        )

    current_exe = Path(sys.executable).resolve()
    pid = os.getpid()
    updater_bat = new_exe_path.parent / "apply_update.bat"

    bat_content = (
        "@echo off\r\n"
        "setlocal\r\n"
        f"set PID={pid}\r\n"
        f'set "SRC={new_exe_path}"\r\n'
        f'set "DST={current_exe}"\r\n'
        ":wait_loop\r\n"
        'tasklist /FI "PID eq %PID%" 2>NUL | find /I "%PID%" >NUL\r\n'
        "if not errorlevel 1 (\r\n"
        "  timeout /t 1 /nobreak >NUL\r\n"
        "  goto wait_loop\r\n"
        ")\r\n"
        'copy /Y "%SRC%" "%DST%" >NUL\r\n'
        'if errorlevel 1 (\r\n'
        "  timeout /t 2 /nobreak >NUL\r\n"
        '  copy /Y "%SRC%" "%DST%" >NUL\r\n'
        ")\r\n"
        'start "" "%DST%"\r\n'
        'del /F /Q "%SRC%" >NUL 2>&1\r\n'
        'del /F /Q "%~f0" >NUL 2>&1\r\n'
    )
    updater_bat.write_text(bat_content, encoding="utf-8")

    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    subprocess.Popen(
        ["cmd.exe", "/c", str(updater_bat)],
        creationflags=creationflags,
        close_fds=True,
    )

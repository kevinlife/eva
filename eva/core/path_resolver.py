"""多儲存池路徑解析與 Linux / Windows UNC / macOS SMB 雙向合成工具。"""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path, PurePosixPath
import sqlite3
from typing import Any, Sequence


def normalize_relpath(rel_path: str) -> str:
    """正規化相對路徑為不含頭尾斜線的 POSIX 格式。"""
    s = (rel_path or "").replace("\\", "/").strip()
    while "//" in s:
        s = s.replace("//", "/")
    return s.strip("/")


def derive_container_mount_prefix(
    db_jcd_path: str | Path | None,
    runtime_avs_root: Path,
) -> tuple[PurePosixPath, PurePosixPath] | None:
    """依 DB 內 JCD_AVS 主機路徑與執行期 EVA_AVS_ROOT 推導容器父層掛載對應前綴。

    例：db='/vol02/1000-0-85ffee02/AVS'、runtime='/app/avs/1000-0-85ffee02/AVS'
    會回傳 (PurePosixPath('/vol02'), PurePosixPath('/app/avs'))。
    """
    if not db_jcd_path:
        return None
    raw_db = str(db_jcd_path).strip().rstrip("/")
    raw_rt = str(runtime_avs_root).strip().rstrip("/")
    if not raw_db or not raw_rt or raw_db == raw_rt:
        return None

    db_posix = PurePosixPath(raw_db)
    rt_posix = PurePosixPath(raw_rt)
    if not db_posix.is_absolute() or not rt_posix.is_absolute():
        return None

    host_parts = db_posix.parts
    cont_parts = rt_posix.parts
    host_idx = len(host_parts)
    cont_idx = len(cont_parts)
    matched = 0
    while host_idx >= 2 and cont_idx >= 2 and host_parts[host_idx - 1] == cont_parts[cont_idx - 1]:
        host_idx -= 1
        cont_idx -= 1
        matched += 1

    if matched == 0:
        return None
    host_prefix = PurePosixPath(*host_parts[:host_idx])
    cont_prefix = PurePosixPath(*cont_parts[:cont_idx])
    if host_prefix == PurePosixPath("/") or cont_prefix == PurePosixPath("/"):
        return None
    return host_prefix, cont_prefix


def resolve_runtime_root_path(
    root_code: str,
    nas_linux_path: str,
    *,
    avs_root: Path,
    cover_dir: Path,
    extra_roots: Sequence[Any] = (),
    mount_prefix_map: tuple[PurePosixPath, PurePosixPath] | None = None,
) -> Path:
    """將 storage_roots 紀錄的主機路徑對應為目前執行環境（主機或容器）可存取的路徑。"""
    rc = (root_code or "").strip().upper()
    if rc == "EVA_COVERS":
        return cover_dir
    if rc == "JCD_AVS":
        return avs_root
    for er in extra_roots:
        if str(getattr(er, "root_code", "")).strip().upper() == rc:
            er_path = getattr(er, "nas_linux_path", None)
            if er_path:
                return Path(er_path)
    if mount_prefix_map is not None and nas_linux_path:
        host_prefix, cont_prefix = mount_prefix_map
        try:
            rel = PurePosixPath(str(nas_linux_path)).relative_to(host_prefix)
            if Path(cont_prefix).is_dir():
                return Path(cont_prefix / rel)
        except (ValueError, OSError):
            pass
    return Path(nas_linux_path)


def is_storage_root_mounted(path: Path, *, expected_files: int = 0) -> bool:
    """判斷儲存池是否實際在線可讀，並排除 DB 預期有檔但實際為空的佔位目錄。"""
    try:
        if not path.is_dir():
            return False
        if next(path.iterdir(), None) is not None:
            return True
        if os.path.ismount(path):
            return True
        return expected_files <= 0
    except OSError:
        return False


@dataclass(frozen=True)
class StorageRootInfo:
    root_id: int
    root_code: str
    nas_linux_path: str
    smb_unc_path: str | None
    macos_smb_path: str | None
    pool_group: str | None
    is_active: int
    is_legacy: int


class PathResolver:
    """透過 storage_roots 動態合成實體 Linux / SMB 路徑。"""

    def __init__(self, roots: list[StorageRootInfo]) -> None:
        self.by_id = {r.root_id: r for r in roots}
        self.by_code = {r.root_code: r for r in roots}

    @classmethod
    def from_db(cls, conn: sqlite3.Connection) -> PathResolver:
        rows = conn.execute(
            """
            SELECT root_id, root_code, nas_linux_path, smb_unc_path, macos_smb_path,
                   pool_group, is_active, is_legacy
            FROM storage_roots
            ORDER BY root_id
            """
        ).fetchall()
        roots = [
            StorageRootInfo(
                root_id=int(r["root_id"]),
                root_code=str(r["root_code"]),
                nas_linux_path=str(r["nas_linux_path"]),
                smb_unc_path=r["smb_unc_path"],
                macos_smb_path=r["macos_smb_path"],
                pool_group=r["pool_group"],
                is_active=int(r["is_active"]),
                is_legacy=int(r["is_legacy"]),
            )
            for r in rows
        ]
        return cls(roots)

    def get_root(self, root_or_code: int | str) -> StorageRootInfo:
        if isinstance(root_or_code, int):
            return self.by_id[root_or_code]
        return self.by_code[root_or_code]

    def render_paths(self, root_or_code: int | str, relative_path: str) -> dict[str, str | None]:
        root = self.get_root(root_or_code)
        rel = normalize_relpath(relative_path)
        linux = f"{root.nas_linux_path.rstrip('/')}/{rel}" if rel else root.nas_linux_path.rstrip("/")
        smb_unc = None
        if root.smb_unc_path:
            base_unc = root.smb_unc_path.rstrip("\\")
            rel_win = rel.replace("/", "\\")
            smb_unc = f"{base_unc}\\{rel_win}" if rel else base_unc
        macos_smb = None
        if root.macos_smb_path:
            base_mac = root.macos_smb_path.rstrip("/")
            macos_smb = f"{base_mac}/{rel}" if rel else base_mac
        return {"linux": linux, "smb_unc": smb_unc, "macos_smb": macos_smb}

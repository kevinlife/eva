"""多儲存池路徑解析與 Linux / Windows UNC / macOS SMB 雙向合成工具。"""

from __future__ import annotations

from dataclasses import dataclass
import sqlite3


def normalize_relpath(rel_path: str) -> str:
    """正規化相對路徑為不含頭尾斜線的 POSIX 格式。"""
    s = (rel_path or "").replace("\\", "/").strip()
    while "//" in s:
        s = s.replace("//", "/")
    return s.strip("/")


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

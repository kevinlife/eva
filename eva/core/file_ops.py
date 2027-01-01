"""檔案指紋（quick_hash / sha256）與安全搬移引擎（同池原子 rename / 跨池校驗搬移）。"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
import shutil

QUICK_HASH_CHUNK = 65536
SHA256_CHUNK = 1024 * 1024


def compute_quick_hash(path: Path) -> str:
    """計算極速指紋：SHA-256('size:<n>:' + 檔頭 64KB + 檔尾 64KB)。"""
    st = path.stat()
    size = st.st_size
    h = hashlib.sha256()
    h.update(f"size:{size}:".encode("ascii"))
    with open(path, "rb") as fh:
        h.update(fh.read(QUICK_HASH_CHUNK))
        if size > QUICK_HASH_CHUNK:
            fh.seek(max(QUICK_HASH_CHUNK, size - QUICK_HASH_CHUNK))
            h.update(fh.read(QUICK_HASH_CHUNK))
    return h.hexdigest()


def compute_sha256(path: Path) -> str:
    """計算完整檔案 SHA-256 hex digest。"""
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            buf = fh.read(SHA256_CHUNK)
            if not buf:
                break
            h.update(buf)
    return h.hexdigest()


def safe_move_file(src: Path, dst: Path) -> tuple[str, str | None]:
    """安全搬移檔案，拒絕覆蓋既有目的檔。

    回傳 (mode, sha256)：
    - 同檔案系統 (st_dev 相同)：os.rename() 原子搬移，回傳 ('atomic_rename', None)
    - 跨檔案系統：複製至 .{name}.eva_tmp → 驗證 size + SHA-256 → 原子更名 → 刪除原檔
    """
    if not src.exists():
        raise FileNotFoundError(f"來源檔案不存在：{src}")
    if dst.exists():
        raise FileExistsError(f"目的檔案已存在，拒絕覆蓋：{dst}")

    dst.parent.mkdir(parents=True, exist_ok=True)
    src_stat = src.stat()
    dst_parent_stat = dst.parent.stat()

    if src_stat.st_dev == dst_parent_stat.st_dev:
        os.rename(src, dst)
        return "atomic_rename", None

    src_sha = compute_sha256(src)
    tmp_dst = dst.parent / f".{dst.name}.eva_tmp"
    try:
        shutil.copy2(src, tmp_dst)
        if tmp_dst.stat().st_size != src_stat.st_size:
            raise IOError(f"跨池複製大小不符：{tmp_dst}")
        tmp_sha = compute_sha256(tmp_dst)
        if tmp_sha != src_sha:
            raise IOError(f"跨池複製 SHA-256 不符：{tmp_dst}")
        os.rename(tmp_dst, dst)
    except Exception:
        if tmp_dst.exists():
            tmp_dst.unlink(missing_ok=True)
        raise

    src.unlink()
    return "cross_pool_verified", src_sha

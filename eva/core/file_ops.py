"""檔案指紋（quick_hash / sha256）與安全搬移引擎（同池原子 rename / 跨池校驗搬移）。"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
import shutil
import time
from typing import Callable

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


def safe_move_file_with_progress(
    src: Path,
    dst: Path,
    *,
    progress_cb: Callable[[int, str], None] | None = None,
) -> tuple[str, str | None, float]:
    """安全搬移檔案（含即時進度回呼與跨池完整 SHA-256 重讀校驗）。

    回傳 (mode, sha256, elapsed_sec)：
    - 同檔案系統 (st_dev 相同)：os.rename() 原子搬移，回傳 ('atomic_rename', None, elapsed)
    - 跨檔案系統：串流複製至 .{name}.eva_tmp（同步計算來源 SHA-256）→ 校驗大小 →
      完整重讀目的檔計算 SHA-256 驗證 → 原子更名 → 刪除原檔。
    """
    t0 = time.perf_counter()
    if not src.exists():
        raise FileNotFoundError(f"來源檔案不存在：{src}")
    if dst.exists():
        raise FileExistsError(f"目的檔案已存在，拒絕覆蓋：{dst}")

    dst.parent.mkdir(parents=True, exist_ok=True)
    src_stat = src.stat()
    dst_parent_stat = dst.parent.stat()

    if src_stat.st_dev == dst_parent_stat.st_dev:
        os.rename(src, dst)
        if progress_cb is not None:
            progress_cb(int(src_stat.st_size), "renamed")
        return "atomic_rename", None, time.perf_counter() - t0

    src_hasher = hashlib.sha256()
    tmp_dst = dst.parent / f".{dst.name}.eva_tmp"
    try:
        with open(src, "rb") as f_src, open(tmp_dst, "wb") as f_dst:
            while True:
                buf = f_src.read(SHA256_CHUNK)
                if not buf:
                    break
                f_dst.write(buf)
                src_hasher.update(buf)
                if progress_cb is not None:
                    progress_cb(len(buf), "copying")
            f_dst.flush()
            try:
                os.fsync(f_dst.fileno())
            except OSError:
                pass
        try:
            shutil.copystat(src, tmp_dst)
        except OSError:
            pass

        if tmp_dst.stat().st_size != src_stat.st_size:
            raise IOError(f"跨池複製大小不符：{tmp_dst}")

        src_sha = src_hasher.hexdigest()
        if progress_cb is not None:
            progress_cb(0, "verifying")
        tmp_sha = compute_sha256(tmp_dst)
        if tmp_sha != src_sha:
            raise IOError(f"跨池複製 SHA-256 校驗不符：{tmp_dst}")

        os.rename(tmp_dst, dst)
    except Exception:
        if tmp_dst.exists():
            tmp_dst.unlink(missing_ok=True)
        raise

    src.unlink()
    return "cross_pool_verified", src_sha, time.perf_counter() - t0

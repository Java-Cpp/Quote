"""企业透明加密（DLP）文件识别。

典型场景：公司电脑装有透明加密客户端（如武汉风奥「金甲 EDS」，密文文件尾部带
``Forworld Encrypt File System`` 标记），图纸被加密保护，只有公司授权进程能读到明文。
文件被拷出后仍保持密文（通常开头约 4KB 被加密），服务器端无法解析真实内容。

这里只做识别并给出可操作提示，不尝试绕过加密。
"""
from __future__ import annotations

import re
from pathlib import Path

FORWORLD_MARKER = b"Forworld Encrypt File System"
_AC_VERSION_RE = re.compile(rb"AC10\d\d")


def detect_dlp_encryption(file_path: str | Path) -> dict | None:
    """检测文件是否被透明加密系统保护；命中返回信息字典，否则返回 None。"""
    p = Path(file_path)
    if not p.exists():
        return None
    try:
        with p.open("rb") as f:
            head = f.read(64)
            f.seek(0, 2)
            size = f.tell()
            tail_len = min(size, 4096)
            f.seek(max(0, size - tail_len))
            tail = f.read(tail_len)
    except OSError:
        return None

    if FORWORLD_MARKER not in tail:
        return None

    ver = None
    m = _AC_VERSION_RE.search(tail)
    if m:
        ver = m.group(0).decode("ascii", "ignore")
    return {
        "vendor": "Forworld",
        "product": "Forworld Encrypt File System（风奥 金甲 EDS 透明加密）",
        "original_version": ver,
        "head": head,
    }


def dlp_encrypted_message(kind_label: str, info: dict) -> str:
    """生成面向采购员/管理员的明确可操作提示。"""
    extra = f"（原始版本 {info['original_version']}）" if info.get("original_version") else ""
    return (
        f"该 {kind_label} 文件被企业透明加密软件保护{extra}：{info['product']}。"
        "文件开头约 4KB 为密文，服务器端读不到真实内容——并非文件损坏或格式不支持。"
        "请在装有加密客户端的公司电脑上通过「解密/外发」流程导出明文副本，或另存为通用格式后再上传；"
        "2D 图纸可直接上传未加密的 PDF 版本。"
    )

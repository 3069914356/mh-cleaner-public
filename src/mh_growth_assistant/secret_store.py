from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes


class SecretStoreError(RuntimeError):
    pass


class _DataBlob(ctypes.Structure):
    _fields_ = (("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_byte)))


CRYPTPROTECT_UI_FORBIDDEN = 0x01


def _blob_from_bytes(data: bytes) -> tuple[_DataBlob, object]:
    buffer = ctypes.create_string_buffer(data)
    blob = _DataBlob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_byte)))
    return blob, buffer


def _require_windows() -> None:
    if sys.platform != "win32":
        raise SecretStoreError("API Key安全存储仅支持Windows DPAPI")


def protect_secret(secret: str) -> bytes:
    """Encrypt a secret for the current Windows user with DPAPI."""
    _require_windows()
    value = str(secret or "")
    if not value:
        raise SecretStoreError("API Key不能为空")
    input_blob, input_buffer = _blob_from_bytes(value.encode("utf-8"))
    output_blob = _DataBlob()
    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    success = crypt32.CryptProtectData(
        ctypes.byref(input_blob),
        "梦幻账号成长投资助手".encode("utf-16-le"),
        None,
        None,
        None,
        CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(output_blob),
    )
    _ = input_buffer
    if not success:
        raise SecretStoreError(f"API Key加密失败，Windows错误码：{ctypes.get_last_error()}")
    try:
        return ctypes.string_at(output_blob.pbData, output_blob.cbData)
    finally:
        kernel32.LocalFree(output_blob.pbData)


def unprotect_secret(ciphertext: bytes) -> str:
    """Decrypt a DPAPI payload for the current Windows user."""
    _require_windows()
    if not ciphertext:
        raise SecretStoreError("没有可读取的API Key")
    input_blob, input_buffer = _blob_from_bytes(bytes(ciphertext))
    output_blob = _DataBlob()
    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    success = crypt32.CryptUnprotectData(
        ctypes.byref(input_blob),
        None,
        None,
        None,
        None,
        CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(output_blob),
    )
    _ = input_buffer
    if not success:
        raise SecretStoreError(f"API Key解密失败，Windows错误码：{ctypes.get_last_error()}")
    try:
        return ctypes.string_at(output_blob.pbData, output_blob.cbData).decode("utf-8")
    finally:
        kernel32.LocalFree(output_blob.pbData)


def secret_hint(secret: str) -> str:
    value = str(secret or "")
    if len(value) <= 8:
        return "已保存（隐藏）"
    return f"{value[:3]}***{value[-4:]}"

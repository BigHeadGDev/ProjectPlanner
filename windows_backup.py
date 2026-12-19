"""Optional local account-bound copy. Ordinary portable ZIPs stay unchanged."""
import ctypes as ct
import os

MAGIC = b"ProjectPlanner.WindowsBackup.1\0"


class Blob(ct.Structure):
    _fields_ = [("size", ct.c_uint32), ("data", ct.c_void_p)]


def transform(data, *, decrypt=False):
    if os.name != "nt":
        raise ValueError("Windows에서만 지원합니다.")
    if decrypt:
        if not data.startswith(MAGIC):
            raise ValueError("Windows 보호 사본의 헤더를 확인하세요.")
        data = data[len(MAGIC):]
    crypt = ct.WinDLL("crypt32", use_last_error=True)
    kernel = ct.WinDLL("kernel32", use_last_error=True)
    source = ct.create_string_buffer(data)
    salt = ct.create_string_buffer(MAGIC)
    src = Blob(len(data), ct.addressof(source))
    entropy = Blob(len(MAGIC), ct.addressof(salt))
    dest = Blob()
    action = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    action.argtypes = [ct.POINTER(Blob), ct.c_void_p, ct.POINTER(Blob),
                       ct.c_void_p, ct.c_void_p, ct.c_uint32, ct.POINTER(Blob)]
    kernel.LocalFree.argtypes = [ct.c_void_p]
    kernel.LocalFree.restype = ct.c_void_p
    if not action(ct.byref(src), None, ct.byref(entropy), None, None, 1, ct.byref(dest)):
        raise ValueError("보호 사본을 처리하지 못했습니다. 원래 PC와 Windows 계정, 파일 손상을 확인하세요.")
    try:
        result = ct.string_at(dest.data, dest.size)
        return result if decrypt else MAGIC + result
    finally:
        kernel.LocalFree(dest.data)

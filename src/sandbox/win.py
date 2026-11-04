"""
sandbox_win.py - Lancia un processo in un AppContainer SENZA capability.
Risultato: niente internet, niente loopback, niente accesso ai file dell'utente
(salvo le cartelle a cui concedi esplicitamente l'accesso).
Non richiede privilegi di amministratore. Solo Windows 8+.

Uso dall'host:
    sb = SandboxedProcess([sys.executable, "-m", "myapp.worker"],
                          read_dirs=[APP_DIR, MODEL_DIR], cwd=APP_DIR)
    out, err, code = sb.communicate(json.dumps(dati))
"""
import ctypes
import json
import msvcrt
import os
import subprocess
import sys
import threading
from ctypes import wintypes as wt
from base import Sandbox

userenv = ctypes.WinDLL("userenv", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)

PROFILE_NAME = "MyApp.ModelWorker"          # <-- cambia con il nome della tua app
HRESULT_ALREADY_EXISTS = 0x800700B7
PROC_THREAD_ATTRIBUTE_SECURITY_CAPABILITIES = 0x00020009
EXTENDED_STARTUPINFO_PRESENT = 0x00080000
CREATE_NO_WINDOW = 0x08000000
STARTF_USESTDHANDLES = 0x00000100
HANDLE_FLAG_INHERIT = 0x00000001
INFINITE = 0xFFFFFFFF


# ---------- strutture Win32 ----------
class SID_AND_ATTRIBUTES(ctypes.Structure):
    _fields_ = [("Sid", ctypes.c_void_p), ("Attributes", wt.DWORD)]


class SECURITY_CAPABILITIES(ctypes.Structure):
    _fields_ = [
        ("AppContainerSid", ctypes.c_void_p),
        ("Capabilities", ctypes.POINTER(SID_AND_ATTRIBUTES)),
        ("CapabilityCount", wt.DWORD),
        ("Reserved", wt.DWORD),
    ]


class SECURITY_ATTRIBUTES(ctypes.Structure):
    _fields_ = [
        ("nLength", wt.DWORD),
        ("lpSecurityDescriptor", ctypes.c_void_p),
        ("bInheritHandle", wt.BOOL),
    ]


class STARTUPINFOW(ctypes.Structure):
    _fields_ = [
        ("cb", wt.DWORD), ("lpReserved", wt.LPWSTR), ("lpDesktop", wt.LPWSTR),
        ("lpTitle", wt.LPWSTR), ("dwX", wt.DWORD), ("dwY", wt.DWORD),
        ("dwXSize", wt.DWORD), ("dwYSize", wt.DWORD),
        ("dwXCountChars", wt.DWORD), ("dwYCountChars", wt.DWORD),
        ("dwFillAttribute", wt.DWORD), ("dwFlags", wt.DWORD),
        ("wShowWindow", wt.WORD), ("cbReserved2", wt.WORD),
        ("lpReserved2", ctypes.c_void_p), ("hStdInput", ctypes.c_void_p),
        ("hStdOutput", ctypes.c_void_p), ("hStdError", ctypes.c_void_p),
    ]


class STARTUPINFOEXW(ctypes.Structure):
    _fields_ = [("StartupInfo", STARTUPINFOW), ("lpAttributeList", ctypes.c_void_p)]


class PROCESS_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("hProcess", ctypes.c_void_p), ("hThread", ctypes.c_void_p),
        ("dwProcessId", wt.DWORD), ("dwThreadId", wt.DWORD),
    ]


# ---------- prototipi (importante su Windows 64 bit) ----------
userenv.CreateAppContainerProfile.argtypes = [
    wt.LPCWSTR, wt.LPCWSTR, wt.LPCWSTR, ctypes.c_void_p, wt.DWORD,
    ctypes.POINTER(ctypes.c_void_p)]
userenv.CreateAppContainerProfile.restype = ctypes.c_long
userenv.DeriveAppContainerSidFromAppContainerName.argtypes = [
    wt.LPCWSTR, ctypes.POINTER(ctypes.c_void_p)]
userenv.DeriveAppContainerSidFromAppContainerName.restype = ctypes.c_long

advapi32.ConvertSidToStringSidW.argtypes = [ctypes.c_void_p, ctypes.POINTER(wt.LPWSTR)]
advapi32.ConvertSidToStringSidW.restype = wt.BOOL

kernel32.CreatePipe.argtypes = [
    ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(ctypes.c_void_p),
    ctypes.POINTER(SECURITY_ATTRIBUTES), wt.DWORD]
kernel32.CreatePipe.restype = wt.BOOL
kernel32.SetHandleInformation.argtypes = [ctypes.c_void_p, wt.DWORD, wt.DWORD]
kernel32.SetHandleInformation.restype = wt.BOOL
kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
kernel32.InitializeProcThreadAttributeList.argtypes = [
    ctypes.c_void_p, wt.DWORD, wt.DWORD, ctypes.POINTER(ctypes.c_size_t)]
kernel32.InitializeProcThreadAttributeList.restype = wt.BOOL
kernel32.UpdateProcThreadAttribute.argtypes = [
    ctypes.c_void_p, wt.DWORD, ctypes.c_size_t, ctypes.c_void_p,
    ctypes.c_size_t, ctypes.c_void_p, ctypes.c_void_p]
kernel32.UpdateProcThreadAttribute.restype = wt.BOOL
kernel32.DeleteProcThreadAttributeList.argtypes = [ctypes.c_void_p]
kernel32.CreateProcessW.argtypes = [
    wt.LPCWSTR, wt.LPWSTR, ctypes.c_void_p, ctypes.c_void_p, wt.BOOL, wt.DWORD,
    ctypes.c_void_p, wt.LPCWSTR, ctypes.c_void_p, ctypes.c_void_p]
kernel32.CreateProcessW.restype = wt.BOOL
kernel32.WaitForSingleObject.argtypes = [ctypes.c_void_p, wt.DWORD]
kernel32.GetExitCodeProcess.argtypes = [ctypes.c_void_p, ctypes.POINTER(wt.DWORD)]
kernel32.LocalFree.argtypes = [ctypes.c_void_p]


def _check(ok, what):
    if not ok:
        raise ctypes.WinError(ctypes.get_last_error(), what)


# ---------- profilo AppContainer ----------
def get_appcontainer_sid(name=PROFILE_NAME):
    """Crea il profilo (o recupera quello esistente). Ritorna il puntatore al SID."""
    sid = ctypes.c_void_p()
    hr = userenv.CreateAppContainerProfile(
        name, name, "Sandbox senza rete per inferenza locale", None, 0, ctypes.byref(sid))
    if (hr & 0xFFFFFFFF) == HRESULT_ALREADY_EXISTS:
        hr = userenv.DeriveAppContainerSidFromAppContainerName(name, ctypes.byref(sid))
    if hr != 0:
        raise OSError(f"AppContainer profile fallito, HRESULT=0x{hr & 0xFFFFFFFF:08X}")
    return sid


def sid_to_string(sid):
    s = wt.LPWSTR()
    _check(advapi32.ConvertSidToStringSidW(sid, ctypes.byref(s)), "ConvertSidToStringSid")
    value = s.value
    kernel32.LocalFree(ctypes.cast(s, ctypes.c_void_p))
    return value


def grant_access(sid_str, path, write=False):
    """Concede all'AppContainer l'accesso a una cartella (ereditato dai figli).
    Serve l'accesso in lettura a interprete/eseguibile, librerie e pesi del modello."""
    perm = "(OI)(CI)M" if write else "(OI)(CI)RX"
    subprocess.run(
        ["icacls", str(path), "/grant", f"*{sid_str}:{perm}"],
        check=True, capture_output=True, creationflags=CREATE_NO_WINDOW)


# ---------- lancio del processo ----------
def _make_pipe(child_reads):
    """Pipe con l'estremita' del figlio ereditabile e quella del padre no."""
    sa = SECURITY_ATTRIBUTES(ctypes.sizeof(SECURITY_ATTRIBUTES), None, True)
    r, w = ctypes.c_void_p(), ctypes.c_void_p()
    _check(kernel32.CreatePipe(ctypes.byref(r), ctypes.byref(w), ctypes.byref(sa), 0),
           "CreatePipe")
    parent_end, child_end = (w, r) if child_reads else (r, w)
    _check(kernel32.SetHandleInformation(parent_end, HANDLE_FLAG_INHERIT, 0),
           "SetHandleInformation")
    return parent_end.value, child_end.value


class SandboxedProcess:
    def __init__(self, argv, read_dirs=(), write_dirs=(), cwd=None, env_extra=None):
        self.sid = get_appcontainer_sid()
        sid_str = sid_to_string(self.sid)
        for d in read_dirs:
            grant_access(sid_str, d)
        for d in write_dirs:
            grant_access(sid_str, d, write=True)

        # pipe stdin / stdout / stderr
        in_parent, in_child = _make_pipe(child_reads=True)
        out_parent, out_child = _make_pipe(child_reads=False)
        err_parent, err_child = _make_pipe(child_reads=False)

        # attributo: SECURITY_CAPABILITIES con zero capability
        caps = SECURITY_CAPABILITIES(self.sid, None, 0, 0)
        size = ctypes.c_size_t(0)
        kernel32.InitializeProcThreadAttributeList(None, 1, 0, ctypes.byref(size))
        attr_buf = ctypes.create_string_buffer(size.value)
        attr_ptr = ctypes.addressof(attr_buf)
        _check(kernel32.InitializeProcThreadAttributeList(attr_ptr, 1, 0, ctypes.byref(size)),
               "InitializeProcThreadAttributeList")
        _check(kernel32.UpdateProcThreadAttribute(
            attr_ptr, 0, PROC_THREAD_ATTRIBUTE_SECURITY_CAPABILITIES,
            ctypes.byref(caps), ctypes.sizeof(caps), None, None),
            "UpdateProcThreadAttribute")

        si = STARTUPINFOEXW()
        si.StartupInfo.cb = ctypes.sizeof(STARTUPINFOEXW)
        si.StartupInfo.dwFlags = STARTF_USESTDHANDLES
        si.StartupInfo.hStdInput = in_child
        si.StartupInfo.hStdOutput = out_child
        si.StartupInfo.hStdError = err_child
        si.lpAttributeList = attr_ptr

        env_block = None
        if env_extra:
            env = {**os.environ, **env_extra}
            env_block = ctypes.create_unicode_buffer(
                "\0".join(f"{k}={v}" for k, v in env.items()) + "\0\0")

        cmdline = ctypes.create_unicode_buffer(subprocess.list2cmdline(argv))
        pi = PROCESS_INFORMATION()
        ok = kernel32.CreateProcessW(
            None, cmdline, None, None, True,
            EXTENDED_STARTUPINFO_PRESENT | CREATE_NO_WINDOW | 0x400,  # 0x400 = UNICODE_ENVIRONMENT
            ctypes.addressof(env_block) if env_block else None,
            str(cwd) if cwd else None,
            ctypes.byref(si), ctypes.byref(pi))
        err = ctypes.get_last_error()
        kernel32.DeleteProcThreadAttributeList(attr_ptr)
        # il padre non deve tenere aperte le estremita' del figlio, o non arriva mai EOF
        for h in (in_child, out_child, err_child):
            kernel32.CloseHandle(h)
        if not ok:
            for h in (in_parent, out_parent, err_parent):
                kernel32.CloseHandle(h)
            raise ctypes.WinError(err, "CreateProcessW (AppContainer)")

        kernel32.CloseHandle(pi.hThread)
        self._hproc = pi.hProcess
        self.pid = pi.dwProcessId
        self.stdin = os.fdopen(msvcrt.open_osfhandle(in_parent, os.O_WRONLY), "wb")
        self.stdout = os.fdopen(msvcrt.open_osfhandle(out_parent, os.O_RDONLY), "rb")
        self.stderr = os.fdopen(msvcrt.open_osfhandle(err_parent, os.O_RDONLY), "rb")

    def communicate(self, data: str):
        """Scrive l'input, chiude stdin, legge stdout/stderr fino a EOF."""
        err_chunks = []
        t = threading.Thread(target=lambda: err_chunks.append(self.stderr.read()), daemon=True)
        t.start()
        try:
            self.stdin.write(data.encode("utf-8"))
        finally:
            self.stdin.close()
        out = self.stdout.read()
        t.join()
        kernel32.WaitForSingleObject(self._hproc, INFINITE)
        code = wt.DWORD()
        kernel32.GetExitCodeProcess(self._hproc, ctypes.byref(code))
        kernel32.CloseHandle(self._hproc)
        return out.decode("utf-8", "replace"), b"".join(err_chunks).decode("utf-8", "replace"), code.value



class WindowsSandbox(Sandbox):
    def run(self, argv, stdin_data, read_dirs=(), write_dirs=(), cwd=None):
        sb = SandboxedProcess(
            argv, read_dirs=read_dirs, write_dirs=write_dirs, cwd=cwd,
            env_extra={"PYTHONDONTWRITEBYTECODE": "1"})
        return sb.communicate(stdin_data)
    


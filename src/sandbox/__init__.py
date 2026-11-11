import sys

def get_sandbox():
    if sys.platform == "win32":
        from .win import WindowsSandbox; return WindowsSandbox()
    if sys.platform == "darwin":
        from .mac import MacSandbox; return MacSandbox()
    if sys.platform.startswith("linux"):
        from .linux import LinuxSandbox; return LinuxSandbox()
    raise RuntimeError("Piattaforma non supportata: rifiuto di procedere.")

def apply_worker_restrictions():
    """Il worker la chiama come PRIMA istruzione. No-op su Windows."""
    if sys.platform == "linux": from .linux import self_restrict; self_restrict()
    elif sys.platform == "darwin": from .mac import self_restrict; self_restrict()
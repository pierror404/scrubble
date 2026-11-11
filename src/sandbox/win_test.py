from win import SandboxedProcess

"""Esempio d'uso datato in partenza, e non necessario. solo interessante per vedere il funzionamento. con l'utilizzo di interfacce 
si va verso la modularità e l'uso di:
get_sandbox().run(...),"""

# ---------- esempio d'uso (host) + worker ----------
def selftest_worker():
    """Gira DENTRO la sandbox: se riesce a connettersi, la sandbox non funziona."""
    import socket
    try:
        socket.create_connection(("1.1.1.1", 53), timeout=3).close()
        print("NETWORK_OPEN")
    except OSError:
        print("NETWORK_BLOCKED")


def verify_sandbox(app_dir):
    sb = SandboxedProcess([sys.executable, __file__, "--selftest"],
                          read_dirs=[app_dir], cwd=app_dir,
                          env_extra={"PYTHONDONTWRITEBYTECODE": "1"})
    out, err, _ = sb.communicate("")
    return out.strip() == "NETWORK_BLOCKED"


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        selftest_worker()
        sys.exit(0)

    APP_DIR = os.path.dirname(os.path.abspath(__file__))
    if not verify_sandbox(APP_DIR):
        sys.exit("Sandbox di rete non affidabile su questo sistema: rifiuto di elaborare dati.")
    print("Sandbox verificata: il worker non ha accesso alla rete.")
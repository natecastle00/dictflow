"""Auto-atualização do DictFlow via GitHub. Funciona com git clone ou com ZIP (sem git)."""
import io
import logging
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile

logger = logging.getLogger("DictFlow")
REPO = "natecastle00/dictflow"
ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
VERSION_FILE = os.path.join(ROOT, ".version")
KEEP = {".env", "config.json", "dictionary.json", "history.txt"}  # nunca sobrescritos
SKIP_DIRS = {".git", "__pycache__", ".update-backup", ".voice-radar"}
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
IS_GIT = os.path.isdir(os.path.join(ROOT, ".git"))


def _get(url, accept=None, timeout=10):
    h = {"User-Agent": "dictflow-updater"}
    if accept:
        h["Accept"] = accept
    with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=timeout) as r:
        return r.read()


def _git(*a, timeout=120):
    return subprocess.run(["git", "-C", ROOT, *a], capture_output=True, text=True, timeout=timeout,
                          creationflags=NOWIN)


def local_version():
    if IS_GIT:
        r = _git("rev-parse", "HEAD", timeout=10)
        if r.returncode == 0:
            return r.stdout.strip()
    try:
        return open(VERSION_FILE).read().strip()
    except OSError:
        return ""


def remote_version():
    return _get(f"https://api.github.com/repos/{REPO}/commits/main", "application/vnd.github.sha").decode().strip()


def check():
    """Retorna (local, remoto, tem_atualizacao)."""
    loc, rem = local_version(), remote_version()
    if not rem or loc == rem:
        return loc, rem, False
    if IS_GIT and _git("merge-base", "--is-ancestor", rem, "HEAD", timeout=10).returncode == 0:
        return loc, rem, False  # clone local já contém o remoto (ex.: máquina de desenvolvimento)
    return loc, rem, True


def apply_zip_bytes(data, root):
    """Valida e copia o código novo por cima de root, preservando arquivos do usuário. Aborta sem mexer em nada se houver erro de sintaxe."""
    with tempfile.TemporaryDirectory() as tmp:
        zipfile.ZipFile(io.BytesIO(data)).extractall(tmp)
        src = os.path.join(tmp, os.listdir(tmp)[0])
        files = []
        for dp, dn, fn in os.walk(src):
            dn[:] = [d for d in dn if d not in SKIP_DIRS]
            for f in fn:
                p = os.path.join(dp, f)
                rel = os.path.relpath(p, src)
                if f.endswith(".py"):
                    with open(p, encoding="utf-8") as fh:
                        compile(fh.read(), rel, "exec")  # SyntaxError aborta antes de copiar
                if f in KEEP and os.path.exists(os.path.join(root, rel)):
                    continue
                files.append(rel)
        bk = os.path.join(root, ".update-backup")
        shutil.rmtree(bk, ignore_errors=True)
        for rel in files:
            dst = os.path.join(root, rel)
            if os.path.exists(dst):
                os.makedirs(os.path.dirname(os.path.join(bk, rel)), exist_ok=True)
                shutil.copy2(dst, os.path.join(bk, rel))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(os.path.join(src, rel), dst)
    return len(files)


def apply(remote):
    if IS_GIT:
        r = _git("pull", "--ff-only")
        if r.returncode != 0:
            raise RuntimeError("git pull falhou: " + (r.stderr or r.stdout)[:200])
    else:
        apply_zip_bytes(_get(f"https://codeload.github.com/{REPO}/zip/{remote}", timeout=60), ROOT)
        with open(VERSION_FILE, "w") as f:
            f.write(remote)
    try:
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", "-r",
                        os.path.join(ROOT, "dictation", "requirements.txt")],
                       capture_output=True, timeout=300, creationflags=NOWIN)
    except Exception as e:
        logger.warning(f"pip falhou (segue com as dependências atuais): {e}")


def restart():
    """Sobe uma nova instância 2s depois (dá tempo da atual soltar o atalho e a bandeja). O chamador encerra o processo."""
    exe = sys.executable
    if os.name == "nt":
        w = os.path.join(os.path.dirname(exe), "pythonw.exe")
        exe = w if os.path.exists(w) else exe
        kw = {"creationflags": NOWIN | 0x00000008}  # sem janela + desanexado
    else:
        kw = {"start_new_session": True}
    script = os.path.abspath(sys.argv[0])
    code = ("import time,subprocess,sys,os;time.sleep(2);"
            "kw={'creationflags':0x08000008} if os.name=='nt' else {'start_new_session':True};"
            "subprocess.Popen(sys.argv[1:],cwd=os.path.dirname(sys.argv[2]),**kw)")
    subprocess.Popen([exe, "-c", code, exe, script], cwd=os.path.dirname(script), **kw)

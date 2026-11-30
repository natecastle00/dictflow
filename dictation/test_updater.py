import io, os, tempfile, zipfile
import updater

root = tempfile.mkdtemp()
d = os.path.join(root, "dictation"); os.makedirs(d)
def w(p, s): open(os.path.join(d, p), "w").write(s)
def r(p): return open(os.path.join(d, p)).read()
w("dictation.py", "OLD=1\n"); w(".env", "KEY=x\n"); w("config.json", "{}")

def mk(files):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for k, v in files.items():
            z.writestr("dictflow-abc/" + k, v)
    return b.getvalue()

updater.apply_zip_bytes(mk({"dictation/dictation.py": "NEW=1\n", "dictation/config.json": '{"x":1}',
                            "dictation/new.py": "A=1\n"}), root)
assert r("dictation.py") == "NEW=1\n" and r("new.py") == "A=1\n"
assert r(".env") == "KEY=x\n" and r("config.json") == "{}"          # arquivos do usuário intactos
assert open(os.path.join(root, ".update-backup", "dictation", "dictation.py")).read() == "OLD=1\n"
try:
    updater.apply_zip_bytes(mk({"dictation/dictation.py": "def (:\n"}), root)
    raise SystemExit("deveria abortar")
except SyntaxError:
    pass
assert r("dictation.py") == "NEW=1\n"                                 # erro de sintaxe não aplica nada
print("ok")

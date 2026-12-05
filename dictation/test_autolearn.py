"""Testes do aprendizado automático e do atalho. Sem rede e sem tocar no dictionary.json/config.json reais.

Rodar de dentro de dictation/:  python test_autolearn.py
O último bloco abre uma janela pequena por ~2 s para provar o worker UIA de verdade (pula se não conseguir foco).
"""
import json
import os
import sys
import tempfile
import threading
import time

from autolearn import AutoLearner, UIAFieldReader, find_corrections
from dictionary import Dictionary

tmp = tempfile.mkdtemp()
WIN = sys.platform == "win32"

# ===================================================== find_corrections =====================================
fc = find_corrections
assert fc("Oi fala com a Triste agora", "Oi fala com a Trinity agora", "fala com a Triste agora") == [("Triste", "Trinity")]
assert fc("o New é legal", "o Neo é legal", "o New é legal") == [("New", "Neo")]
assert fc("eu uso o Geve todo dia", "eu uso o Jev todo dia", "eu uso o Geve todo dia") == [("Geve", "Jev")]
# "bom" -> "ótimo": palavras diferentes, não é erro de reconhecimento
assert fc("isso é bom mesmo", "isso é ótimo mesmo", "isso é bom mesmo") == []
# reescrita: tudo mudou, ou mais de 3 trocas
assert fc("a b c d e f g h", "x y z w v u t s", "a b c d e f g h") == []
assert fc("Triste Geve New Triste Geve", "Trinity Jev Neo Trinity Jev", "Triste Geve New Triste Geve") == []
# só maiúscula, acento, plural simples
assert fc("Neo é legal", "neo é legal", "Neo é legal") == []
assert fc("fala com Neo", "fala com Néo", "fala com Neo") == []
assert fc("os carros novos", "os carro novos", "os carros novos") == []
# trecho FORA do ditado: o usuário mexeu em outra parte do campo
assert fc("texto New antigo. fala com a Triste", "texto Neo antigo. fala com a Triste", "fala com a Triste") == []
# texto novo antes/depois do trecho não atrapalha, e o ditado precisa estar no campo
assert fc("fala com a Triste", "fala com a Trinity e mais coisa depois", "fala com a Triste") == [("Triste", "Trinity")]
assert fc("outra coisa", "outra coisa", "fala com a Triste") == []
# dígitos, URL e e-mail nunca
assert fc("veja exemplo.com agora", "veja exemplu.com agora", "veja exemplo.com agora") == []
assert fc("ligue 1234 hoje", "ligue 1235 hoje", "ligue 1234 hoje") == []
assert fc("mande para joao@site.com ok", "mande para joai@site.com ok", "mande para joao@site.com ok") == []
# par silenciado pelo usuário
assert fc("fala com a Triste", "fala com a Trinity", "fala com a Triste", ignored=[["triste", "trinity"]]) == []
# acentos e codificação
assert fc("a ação New York", "a ação Neo York", "a ação New York") == [("New", "Neo")]

# ===================================================== atalho: parser, hit-test, probe ======================
if WIN:
    from platform_support import win
    pk = win.parse_hotkey
    assert pk("ctrl+shift+f9") == (frozenset({"ctrl", "shift"}), 0x78)
    assert pk("f9") == (frozenset(), 0x78)                      # formato antigo continua válido
    assert pk(" Ctrl + Shift + F12 ") == (frozenset({"ctrl", "shift"}), 0x7B)
    assert pk("f24") == (frozenset(), 0x87) and pk("f1") == (frozenset(), 0x70)
    assert pk("ctrl+k") == (frozenset({"ctrl"}), ord("K"))
    assert pk("ctrl+shift+scrolllock") == (frozenset({"ctrl", "shift"}), 0x91)
    assert pk("insert")[1] == 0x2D and pk("pause")[1] == 0x13
    for bad in ("", "off", None, "f25", "f0", "ctrl+", "+f9", "ctrl++f9", "ctrl+shift", "bogus", "ctrl+bogus+f9",
                "ctrl+win+f9", "win+f9", "win", "ctrl+win",          # Win é a gravação
                "f8", "ctrl+f8", "ctrl+shift+f8",                    # F8 alterna a gravação
                "alt+k", "ctrl+alt+k",                               # AltGr do ABNT2
                "k", "shift+k",
                "alt+f4", "ctrl+alt+f4", "ctrl+c", "ctrl+v", "ctrl+x", "ctrl+z", "ctrl+a", "ctrl+shift+z"):                                     # letra sem Ctrl digitaria o texto
        assert pk(bad) is None, bad
    spec = pk("ctrl+shift+f9")
    hm = win.hotkey_matches
    F9 = 0x78
    assert hm(spec, F9, True, True, False, False)
    assert not hm(spec, F9, True, False, False, False)           # Ctrl+F9 de outro app: não engole
    assert not hm(spec, F9, False, True, False, False)           # Shift+F9
    assert not hm(spec, F9, False, False, False, False)          # F9 puro
    assert not hm(spec, F9, True, True, True, False)             # Ctrl+Shift+Alt+F9
    assert not hm(spec, F9, True, True, False, True)             # com Win
    assert not hm(spec, 0x79, True, True, False, False)          # outra tecla
    assert not hm(None, F9, True, True, False, False)            # atalho desligado
    assert hm(pk("f9"), F9, False, False, False, False) and not hm(pk("f9"), F9, True, False, False, False)
    # set_correct_hotkey em tempo de execução (sem instalar o gancho)
    hk = win.Hotkeys(lambda: None, lambda: None, lambda: None, on_correct=lambda: None, correct_hotkey="ctrl+shift+f9")
    assert hk.correct_spec == spec
    assert hk.set_correct_hotkey("ctrl+shift+f12") and hk.correct_spec == (frozenset({"ctrl", "shift"}), 0x7B)
    assert not hk.set_correct_hotkey("ctrl+win+f9") and hk.correct_spec is None   # inválido desliga
    assert hk.set_correct_hotkey("f9") and hk.correct_spec == (frozenset(), 0x78)
    assert not hk.set_correct_hotkey("off") and hk.correct_spec is None
    # probe: ocupa um atalho nosso e confere que o RegisterHotKey o enxerga como ocupado
    import ctypes
    HOLD = "ctrl+shift+alt+f24"
    assert win.probe_hotkey("ctrl+win+f9") == "invalid" and win.probe_hotkey("bogus") == "invalid"
    assert win.probe_hotkey(HOLD) == "free"
    box = {}

    def holder():  # RegisterHotKey vale para a thread que registrou
        win.user32.RegisterHotKey(None, 0x7A22, 0x4000 | 2 | 4 | 1, 0x87)
        box["up"] = True
        box["stop"].wait(5)
        win.user32.UnregisterHotKey(None, 0x7A22)

    box["stop"] = threading.Event()
    th = threading.Thread(target=holder)
    th.start()
    while "up" not in box:
        time.sleep(0.01)
    assert win.probe_hotkey(HOLD) == "busy"
    box["stop"].set()
    th.join()
    assert win.probe_hotkey(HOLD) == "free"                       # registrou e desregistrou na hora
    assert win.probe_hotkey("ctrl+shift+f9") in ("free", "busy")

# ===================================================== dicionário: aprender / desfazer ======================
dp = os.path.join(tmp, "learn.json")
json.dump({"terms": [], "corrections": {"geve": "Jev", "Neo": {"variants": ["New"], "enabled": True}}},
          open(dp, "w", encoding="utf-8"))
d = Dictionary(dp)
tok = d.add_learned("Triste", "Trinity")
assert tok and d.apply("fala com Triste") == "fala com Trinity"
assert d.add_learned("Triste", "Trinity") is None                   # já é variação
tok2 = d.add_learned("geve", "Jeff")                                # tira de Jev; undo devolve
assert tok2 and d.apply("o geve") == "o Jeff"
assert d.undo_learned(tok2) and d.apply("o geve") == "o Jev"
assert not d.undo_learned(tok2)                                     # segunda vez: nada a desfazer
saved = json.load(open(dp, encoding="utf-8"))["corrections"]
assert saved["Trinity"]["variants"] == ["Triste"] and "Jeff" not in saved and saved["geve"] == "Jev"
assert saved["Neo"]["variants"] == ["New"]                          # o resto nunca é tocado
assert d.add_learned("Neo", "Néo") is None                          # mesma palavra (acento)
# acrescenta a entrada existente e o undo remove só a variação
t3 = d.add_learned("Nio", "Neo")
assert t3 and not t3["created_row"] and d.apply("o Nio") == "o Neo"
assert d.undo_learned(t3) and d.apply("o Nio") == "o Nio" and d.apply("o New") == "o Neo"
assert d.undo_learned(tok) and d.apply("fala com Triste") == "fala com Triste"
assert "Trinity" not in json.load(open(dp, encoding="utf-8"))["corrections"]
# entrada desativada: não acrescenta nada sozinho
json.dump({"corrections": {"Zed": {"variants": ["zeta"], "enabled": False}}}, open(dp, "w", encoding="utf-8"))
d = Dictionary(dp)
assert d.add_learned("zedd", "Zed") is None and d.add_learned("zeta", "Zeta") is None
# par silenciado
d.ignore_suggestion("Triste", "Trinity")
assert d.add_learned("Triste", "Trinity") is None


# ===================================================== AutoLearner: máquina de estados ======================
class Clock:
    t = 1000.0

    def __call__(self):
        return self.t


class Rig:
    """Campo falso + relógio falso. type()/enter() simulam o usuário; run(s) avança o tempo de 0.1 em 0.1."""

    def __init__(self, text, app="notepad.exe", exclude=("keepass", "bitwarden", "1password"), pid=42):
        self.clock = Clock()
        self.field = {"text": text, "pw": False, "pid": pid}
        self.fg = 7
        self.last_input = 0.0
        self.reads = 0
        self.script = []             # respostas forçadas (substituem o campo) para o aquecimento
        self.learned, self.confirm = [], []
        self.dict = Dictionary(os.path.join(tmp, "rig-%d.json" % id(self)))
        self.app = app
        self.al = AutoLearner(self, self.dict, lambda: self.last_input, lambda: self.fg, lambda h: pid, exclude,
                              on_learned=lambda w, r, t: self.learned.append((w, r, t)),
                              on_confirm_needed=lambda w, r: self.confirm.append((w, r)), clock=self.clock)

    def read(self):
        self.reads += 1
        if self.script:
            return self.script.pop(0)
        f = self.field
        return {"ok": True, "pw": f["pw"], "pid": f["pid"], "text": f["text"], "how": "text" if f["text"] else None}

    def dictate(self, text):
        self.al.on_dictated(text, self.app, 7)

    def type(self, new_text):
        self.field["text"] = new_text
        self.last_input = self.clock.t

    def run(self, secs):
        for _ in range(int(round(secs * 10))):
            self.clock.t += 0.1
            self.al.step(self.clock.t)


def started(text, dictated, **kw):
    r = Rig(text, **kw)
    r.dictate(dictated)
    r.run(0.8)
    return r


# digitação -> ociosidade -> aprende (com token de desfazer)
r = started("Oi fala com a Geve agora", "fala com a Geve agora")
assert r.reads == 1 and not r.learned
r.type("Oi fala com a Jev agora")
r.run(0.6)                       # rajada: lê a cada ~0.5 s
assert not r.learned
r.run(2.0)                       # 1.5 s ocioso confirma
assert [(w, x) for w, x, _ in r.learned] == [("Geve", "Jev")], r.learned
assert r.dict.apply("fala com Geve") == "fala com Jev"
assert r.dict.undo_learned(r.learned[0][2]) and r.dict.apply("fala com Geve") == "fala com Geve"

# sem digitação do usuário, nenhuma leitura (sem polling constante)
r = started("fala com a Geve", "fala com a Geve")
n = r.reads
r.run(60)
assert r.reads == n and not r.learned

# Enter + campo esvaziado (chat envia e limpa): usa o último retrato bom
r = started("fala com a Geve", "fala com a Geve")
r.type("fala com a Jev")
r.run(0.7)                       # retrato bom com a correção
r.type("")                       # o app enviou e limpou o campo
r.al.on_user_key(0x0D)
r.run(0.3)
assert [(w, x) for w, x, _ in r.learned] == [("Geve", "Jev")], r.learned

# campo esvaziado sem Enter, durante a rajada, também confirma pelo retrato
r = started("fala com a Geve", "fala com a Geve")
r.type("fala com a Jev")
r.run(0.7)
r.type("")
r.run(2.0)
assert [(w, x) for w, x, _ in r.learned] == [("Geve", "Jev")]

# troca de janela: confirma com o último retrato bom
r = started("fala com a Geve", "fala com a Geve")
r.type("fala com a Jev")
r.run(0.7)
r.fg = 99
r.run(0.3)
assert [(w, x) for w, x, _ in r.learned] == [("Geve", "Jev")]

# Esc descarta
r = started("fala com a Geve", "fala com a Geve")
r.type("fala com a Jev")
r.run(0.7)
r.al.on_user_key(0x1B)
r.run(3)
assert not r.learned

# senha: aborta no baseline e no meio da observação
r = Rig("segredo123", app="chrome.exe")
r.field["pw"] = True
r.dictate("segredo123")
r.run(3)
assert not r.learned and r.al._sess is None
r = started("fala com a Geve", "fala com a Geve")
r.field["pw"] = True
r.type("fala com a Jev")
r.run(3)
assert not r.learned and r.al._sess is None

# pid do foco diferente do app do ditado: aborta
r = Rig("fala com a Geve", pid=42)
r.field["pid"] = 4242
r.dictate("fala com a Geve")
r.run(3)
assert not r.learned and r.al._sess is None
r = started("fala com a Geve", "fala com a Geve")
r.field["pid"] = 4242
r.type("fala com a Jev")
r.run(3)
assert not r.learned

# texto ditado ausente do campo: marca o app como não legível e para (1 retry no meio)
r = Rig("campo qualquer sem o ditado")
r.dictate("fala com a Geve")
r.run(3)
assert r.reads == 2 and r.al._sess is None and "notepad.exe" in r.al._unreadable
r.dictate("fala com a Geve")
r.run(3)
assert r.reads == 2                                                 # app marcado: nem tenta ler de novo
# aquecimento: 1ª leitura sem texto (Chrome ligando a acessibilidade), o retry acerta
r = Rig("fala com a Geve", app="chrome.exe")
r.script = [{"ok": True, "pw": False, "pid": 42, "text": None, "how": None}]
r.dictate("fala com a Geve")
r.run(1.5)
assert r.reads == 2 and r.al._sess is not None and r.al._sess.baseline is not None
r.type("fala com a Jev")
r.run(2.5)
assert [(w, x) for w, x, _ in r.learned] == [("Geve", "Jev")]

# app excluído: nem lê
r = Rig("fala com a Geve", app="KeePass.exe")
r.dictate("fala com a Geve")
r.run(3)
assert r.reads == 0 and not r.learned

# palavra comum no ERRADO: não aprende calado, pede confirmação
r = started("esse é o novo plano", "esse é o novo plano")
r.type("esse é o nove plano")
r.run(2.5)
assert not r.learned and r.confirm == [("novo", "nove")] and r.dict.apply("o novo") == "o novo"

# par silenciado não reaparece; reescrita não aprende
r = Rig("fala com a Geve")
r.dict.ignore_suggestion("Geve", "Jev")
r.dictate("fala com a Geve")
r.run(0.8)
r.type("fala com a Jev")
r.run(2.5)
assert not r.learned and not r.confirm
r = started("a b c d e f g h", "a b c d e f g h")
r.type("x y z w v u t s")
r.run(2.5)
assert not r.learned

# duas correções em momentos diferentes na mesma fala; novo ditado finaliza o anterior
r = started("o Dipgram e o Geve chegaram", "o Dipgram e o Geve chegaram")
r.type("o Deepgram e o Geve chegaram")
r.run(2.5)
r.type("o Deepgram e o Jev chegaram")
r.run(2.5)
assert [(w, x) for w, x, _ in r.learned] == [("Dipgram", "Deepgram"), ("Geve", "Jev")], r.learned
r.dictate("outra fala")
r.run(0.2)
assert r.al._sess is None or r.al._sess.baseline is None           # nada do campo anterior sobra
r2 = started("fala com a Geve", "fala com a Geve")
r2.type("fala com a Jev")
r2.run(0.7)
r2.dictate("outra fala")                                            # novo ditado: confirma o anterior
r2.run(0.2)
assert [(w, x) for w, x, _ in r2.learned] == [("Geve", "Jev")]

# "Triste" e "New" são palavras comuns: Triste → Trinity não é aprendido calado, pede confirmação
r = started("fala com a Triste", "fala com a Triste")
r.type("fala com a Trinity")
r.run(2.5)
assert not r.learned and r.confirm == [("Triste", "Trinity")] and r.dict.apply("fala com Triste") == "fala com Triste"

# privacidade: nada do campo vai para o log
import logging
import io
buf = io.StringIO()
h = logging.StreamHandler(buf)
lg = logging.getLogger("DictFlow")
lg.addHandler(h)
lg.setLevel(logging.DEBUG)
r = Rig("conta secreta 99 fala com a Geve", app="chrome.exe")
r.field["text"] = "xyz"
r.dictate("fala com a Geve")
r.run(3)
r = started("senha bancaria fala com a Geve", "fala com a Geve")
r.type("senha bancaria fala com a Jev")
r.run(2.5)
lg.removeHandler(h)
logtxt = buf.getvalue()
assert "aprendido Geve → Jev" in logtxt
assert "senha" not in logtxt and "secreta" not in logtxt and "xyz" not in logtxt and "bancaria" not in logtxt, logtxt

# ===================================================== worker UIA real ======================================
GUI = os.environ.get("DICTFLOW_TEST_GUI") == "1"   # o worker real abre janela Tk: só com isso ligado
if WIN and not GUI:
    print("NÃO TESTADO (sem DICTFLOW_TEST_GUI=1): worker UIA real")
if WIN and GUI:
    import ctypes
    import tkinter as tk
    from ctypes import wintypes
    u, k = ctypes.windll.user32, ctypes.windll.kernel32
    u.GetForegroundWindow.restype = ctypes.c_void_p
    u.CreateWindowExW.restype = ctypes.c_void_p
    u.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_int,
                                  ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p,
                                  ctypes.c_void_p, ctypes.c_void_p]
    u.SetFocus.argtypes = [ctypes.c_void_p]

    def force_fg(hwnd):
        fg = u.GetForegroundWindow()
        t1 = u.GetWindowThreadProcessId(ctypes.c_void_p(fg), None)
        t2 = k.GetCurrentThreadId()
        u.AttachThreadInput(t1, t2, True)
        u.SetForegroundWindow(ctypes.c_void_p(hwnd))
        u.BringWindowToTop(ctypes.c_void_p(hwnd))
        u.AttachThreadInput(t1, t2, False)

    root = tk.Tk()
    root.title("dictflow-test")
    root.geometry("320x150+120+120")
    tk_entry = tk.Entry(root, width=30)
    tk_entry.place(x=10, y=100)
    tk_entry.insert(0, "texto no Tk")
    root.update()
    top = int(u.GetParent(ctypes.c_void_p(root.winfo_id())) or root.winfo_id())
    SAMPLE = "ação, New York, Néo"
    edits = {}
    for name, y, text, style in (("plain", 10, SAMPLE, 0), ("pw", 50, "segredo123", 0x20)):  # 0x20 = ES_PASSWORD
        edits[name] = u.CreateWindowExW(0x200, "EDIT", text, 0x50000000 | 0x80 | style, 10, y, 280, 24,
                                        ctypes.c_void_p(root.winfo_id()), None, None, None)
    root.update()
    force_fg(top)
    for _ in range(20):
        root.update()
        time.sleep(0.03)
    if u.GetForegroundWindow() != top:
        print("SKIP worker UIA real: sem foco de primeiro plano")
        root.destroy()
    else:
        reader = UIAFieldReader()

        def read_while_pumping():
            box = []
            th = threading.Thread(target=lambda: box.append(reader.read()))
            th.start()
            while th.is_alive():
                root.update()    # o UIA conversa com o thread de UI desta janela: precisa processar mensagens
                time.sleep(0.01)
            return box[0]

        def focus(hwnd=None, widget=None):
            if widget is not None:
                widget.focus_force()
            else:
                u.SetFocus(ctypes.c_void_p(hwnd))
            for _ in range(15):
                root.update()
                time.sleep(0.03)

        class FocusStolen(Exception):
            pass

        def read_own(setup):
            """Foca o controle e lê; se outro app (o usuário digitando) roubou o foco, tenta de novo e, por fim, pula."""
            for _ in range(4):
                setup()
                res = read_while_pumping()
                if res and res.get("pid") == os.getpid():
                    return res
            raise FocusStolen()

        try:
            res = read_own(lambda: focus(edits["plain"]))
            assert res["ok"] and res["pw"] is False, res
            assert res["how"] in ("text", "value") and res["text"] == SAMPLE, ascii(res)     # acentos e UTF-16 íntegros
            t0 = time.time()
            res = read_while_pumping()
            assert res["text"] == SAMPLE and time.time() - t0 < 1.0                 # aquecido: rápido

            res = read_own(lambda: focus(edits["pw"]))
            assert res["ok"] and res["pw"] is True and res["text"] is None, res  # senha: texto nem sai do worker

            res = read_own(lambda: focus(widget=tk_entry))
            # Tk desenha o Entry sozinho (classe TkChild): o UIA não expõe texto nem senha. Documentado no README.
            tk_text = res and res.get("text")
            print("Tk Entry via UIA: how=%s text=%s (esperado: sem leitura)" % (res and res.get("how"), "lido" if tk_text else "None"))
            assert not tk_text
            ok_msg = "worker UIA real: ok (EDIT nativo lido, senha pw=True, Tk não legível)"
        except FocusStolen:
            ok_msg = "SKIP worker UIA real: o foco foi para outro app durante o teste"

        reader.close()
        assert reader._proc is None
        root.destroy()
        print(ok_msg)

print("test_autolearn: ok")

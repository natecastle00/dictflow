import codecs
"""Testes do auto spelling: seed, suggest, ignored_suggestions, Tk (smoke), compilação. Sem rede."""
import glob, json, os, py_compile, shutil, sys, tempfile
from dictionary import Dictionary, suggest, is_common
import migrate_seed

HERE = os.path.dirname(os.path.abspath(__file__))
tmp = tempfile.mkdtemp()

# --- exemplo: Neo e Trinity
d = Dictionary(os.path.join(HERE, "dictionary.example.json"))
A = d.apply
assert A("New York") == "New York"
assert A("fui na New Balance") == "fui na New Balance"
assert A("a new feature") == "a new feature"
assert A("vamos falar com o new") == "vamos falar com o Neo"
assert A("fala com o Néo") == "fala com o Neo"
assert A("Geve") == "Jev"                                   # legado + fuzzy continuam
assert A("estou muito triste") == "estou muito triste"
assert A("que triste") == "que triste"
assert A("Triste demais") == "Triste demais"
assert A("triste, né") == "triste, né"
assert A("ele ficou triste") == "ele ficou triste"
assert A("manda pra Triste") == "manda pra Triste"          # dúvida verbo/adjetivo: não troca
assert A("fala com a Triste") == "fala com a Trinity"       # sem exceção vizinha: troca
assert A("Triste mandou o arquivo") == "Trinity mandou o arquivo"
assert A("neon") == "neon"                                  # fuzzy não puxa palavra parecida para Neo

# --- suggest
assert suggest("o new falou", "o Neo falou") == [("new", "Neo")]
assert suggest("o Triste falou", "o Trinity falou") == [("Triste", "Trinity")]
assert suggest("Casa", "casa") == []                        # maiúscula
assert suggest("voce", "você") == []                        # acento
assert suggest("a casa.", "a casa!") == []                  # pontuação
assert suggest("dois carro", "dois carros") == []           # plural simples
assert suggest("dois carros", "dois carro") == []
assert suggest("vai de novo", "vai de nada") == [("novo", "nada")]
assert suggest("eu fui ao mercado", "eu fui ao super mercado novo hoje") == []   # só inserção
assert suggest("um dois", "um dois tres") == []
assert suggest("o dia em que o grande mestre falou", "o dia em que o pequeno sábio falou") == [("grande mestre", "pequeno sábio")]
assert suggest("a b c d e f", "a x y z w f") == []          # mais de 3 palavras
assert suggest("o new e o triste", "o Neo e o Trinity") == [("new", "Neo"), ("triste", "Trinity")]
assert suggest("o new", "o Neo", ignored=[["NEW", "neo"]]) == []
assert is_common("new") and is_common("triste") and not is_common("Jev") and is_common("de novo")

# --- ignored_suggestions persistem
p = os.path.join(tmp, "d.json")
dd = Dictionary(p)
dd.ignore_suggestion("casa", "Caza")
dd.ignore_suggestion("CASA", "caza")
assert json.load(open(p, encoding="utf-8"))["ignored_suggestions"] == [["casa", "Caza"]]
assert suggest("a casa", "a Caza", ignored=Dictionary(p).ignored) == []

# --- Salvar sugestão cria entrada nova / acrescenta variação
dd.add_variant("Trinity", "Trinit")
dd.add_variant("Trinity", "Triste", except_before=["muito"])
r = Dictionary(p).get_rows()
assert [x["variants"] for x in r if x["right"] == "Trinity"] == [["Trinit", "Triste"]]

# --- seed idempotente, backup, só acrescenta
sp = os.path.join(tmp, "seed.json")
json.dump({"terms": ["Jev"], "corrections": {"Geve": "Jev"}, "extra": 1}, open(sp, "w", encoding="utf-8"))
assert migrate_seed.migrate(sp) == ["Neo", "Trinity"]
assert os.path.exists(sp + ".bak") and json.load(open(sp + ".bak", encoding="utf-8"))["corrections"] == {"Geve": "Jev"}
s1 = open(sp, "rb").read()
assert migrate_seed.migrate(sp) == [] and open(sp, "rb").read() == s1
s = json.load(open(sp, encoding="utf-8"))
assert s["corrections"]["Geve"] == "Jev" and s["terms"] == ["Jev"] and s["extra"] == 1
assert Dictionary(sp).apply("New York e o new") == "New York e o Neo"
# não sobrescreve entrada que o Nate já editou
json.dump({"corrections": {"Neo": {"variants": ["Nio"]}}}, open(sp, "w", encoding="utf-8"))
assert migrate_seed.migrate(sp) == ["Trinity"]
assert json.load(open(sp, encoding="utf-8"))["corrections"]["Neo"] == {"variants": ["Nio"]}
# arquivo inexistente: cria
np_ = os.path.join(tmp, "novo.json")
assert migrate_seed.migrate(np_) == ["Neo", "Trinity"] and not os.path.exists(np_ + ".bak")

# --- atalho F9 (Windows): só F1-F24; vazio/off/inválido desliga
if sys.platform == "win32":
    from platform_support import win
    assert win.vk_from_name("f9") == 0x78 and win.vk_from_name("F8") == 0x77 and win.vk_from_name("F24") == 0x87
    assert win.vk_from_name("a") is None and win.vk_from_name("ctrl") is None and win.vk_from_name("f25") is None
    assert win.vk_from_name("") is None and win.vk_from_name("off") is None and win.vk_from_name(None) is None
    h = win.Hotkeys(lambda: 0, lambda: 0, lambda: 0, secondary="f8")                 # assinatura antiga
    assert h.on_correct is None and h.correct_vk == 0x78
    assert win.Hotkeys(lambda: 0, lambda: 0, lambda: 0, on_correct=lambda: 0, correct_hotkey="f10").correct_vk == 0x79
    assert win.Hotkeys(lambda: 0, lambda: 0, lambda: 0, on_correct=lambda: 0, correct_hotkey="x").correct_vk is None
    assert win.Hotkeys(lambda: 0, lambda: 0, lambda: 0, on_correct=lambda: 0, correct_hotkey="off").correct_vk is None

# --- sugestão A: contexto em inglês e verbos em pt
assert A("What's new?") == "What's new?"
assert A("what’s new") == "what’s new"          # apóstrofo curvo
assert A("this is new") == "this is new"
assert A("it's new.") == "it's new."
assert A("achei triste") == "achei triste"
assert A("ele achou triste") == "ele achou triste"

# --- sugestão B: arquivo com BOM
bp = os.path.join(tmp, "bom.json")
open(bp, "wb").write(codecs.BOM_UTF8 + json.dumps({"terms": ["Jev"], "corrections": {"Geve": "Jev"}}).encode("utf-8"))
assert Dictionary(bp).apply("o Geve") == "o Jev"

# --- sugestão C: entrada desativada não ganha variação sozinha
cp = os.path.join(tmp, "dis.json")
json.dump({"corrections": {"Zed": {"variants": ["Zede"], "enabled": False}}}, open(cp, "w", encoding="utf-8"))
dc = Dictionary(cp)
assert dc.add_correction("Zedi", "Zed") is False
assert dc.add_variant("Zed", "Zedu") is None
assert "desativada" in dc.command("aprende Zedi para Zed")
assert [r["variants"] for r in dc.get_rows()] == [["Zede"]] and dc.apply("Zedi") == "Zedi"

# --- origem auto/manual (sem Tk): campo opcional, entradas antigas = manual
from dictionary import row_origin
op = os.path.join(tmp, "origin.json")
old_json = {"terms": ["Jev"], "corrections": {"Geve": "Jev", "Velho": {"variants": ["Belho"], "enabled": True, "x": 1}}}
json.dump(old_json, open(op, "w", encoding="utf-8"))
do = Dictionary(op)
assert [row_origin(r) for r in do.get_rows()] == ["manual", "manual"]        # arquivo antigo: tudo manual
tok = do.add_learned("Dipgram", "Deepgram")
assert tok and [row_origin(r) for r in do.get_rows()] == ["manual", "manual", "auto"]
assert json.load(open(op, encoding="utf-8"))["corrections"]["Deepgram"]["origin"] == "auto"
assert json.load(open(op, encoding="utf-8"))["corrections"]["Geve"] == "Jev"   # o resto não muda de formato
do2 = Dictionary(op)                                                           # sobrevive à releitura
assert [row_origin(r) for r in do2.get_rows()] == ["manual", "manual", "auto"] and do2.apply("o Dipgram") == "o Deepgram"
do2.add_learned("Dipgrama", "Velho")                                           # variação em entrada manual: segue manual
assert row_origin(next(r for r in do2.get_rows() if r["right"] == "Velho")) == "manual"
assert do2.undo_learned(tok) and not any(r["right"] == "Deepgram" for r in do2.get_rows())  # undo ainda remove a linha 'auto'
assert Dictionary(op).get_rows()[1]["extra"] == {"x": 1}

# --- importar (sem Tk)
import spelling_ui
IMPORT_SAMPLE = """# nota
Dipgram, Dipgran -> Deepgram
Geve → Jev

sem seta
triste -> Trinity
 -> vazio
"""
rows, skipped = spelling_ui.parse_import(IMPORT_SAMPLE)
assert [(r["right"], r["variants"]) for r in rows] == [("Deepgram", ["Dipgram", "Dipgran"]), ("Jev", ["Geve"])], rows
assert skipped == 3 and all(row_origin(r) == "manual" and r["enabled"] for r in rows)   # palavra comum e linhas ruins ficam de fora
assert spelling_ui.parse_import("") == ([], 0)
hk = spelling_ui.hotkey_from_event
assert hk("F9", 0x4 | 0x1) == "ctrl+shift+f9" and hk("Control_L", 0x4) is None and hk("space", 0) is None
assert spelling_ui.hotkey_label("ctrl+shift+f9") == "Ctrl+Shift+F9" and spelling_ui.hotkey_label("") == "Desligado"
cfgp0 = os.path.join(tmp, "config0.json")
json.dump({"language": "pt-BR"}, open(cfgp0, "w", encoding="utf-8"))
spelling_ui.write_config_keys(cfgp0, {"auto_learn": False})
assert json.load(open(cfgp0, encoding="utf-8")) == {"language": "pt-BR", "auto_learn": False}

# --- REGRESSÃO 1: tela não apaga o que a voz aprendeu depois do retrato
import tkinter as tk
GUI = os.environ.get("DICTFLOW_TEST_GUI") == "1"   # testes que abrem janela (Tk) só rodam com isso ligado
root = None
if GUI:
    try:
        root = tk.Tk(); root.withdraw()
    except Exception as e:
        print("regressão 1 (Tk) pulada:", e)
else:
    print("NÃO TESTADO (sem DICTFLOW_TEST_GUI=1): regressão 1 com janela")
if root is not None:
    import spelling_ui
    rp = os.path.join(tmp, "reg1.json")
    json.dump({"terms": [], "corrections": {"Geve": "Jev", "Velho": {"variants": ["Belho"]},
                                            "Apagar": {"variants": ["Apaga"]}}}, open(rp, "w", encoding="utf-8"))
    live = Dictionary(rp)
    sw = spelling_ui.SpellingWindow(root, live)
    sw.show(visible=False)                                   # retrato tirado aqui
    assert live.command("aprende Fulano para Beltrano").startswith("Aprendido")   # voz, com a tela aberta
    # usuário edita uma, apaga outra e adiciona uma nova na tela
    ed = next(r for r in sw.rows if r["right"] == "Velho"); ed["variants"] = ["Belho", "Belio"]
    sw.rows = [r for r in sw.rows if r["right"] != "Apagar"]
    sw.rows.append({"right": "Novo", "variants": ["Nuovo"], "except_before": [], "except_after": [],
                    "enabled": True, "legacy": False, "extra": {}})
    sw.save()
    final = Dictionary(rp)
    assert final.apply("Fulano") == "Beltrano", "voz perdida pela tela"          # sobreviveu
    assert final.apply("Belio") == "Velho" and final.apply("Nuovo") == "Novo"    # edição e adição aplicadas
    assert final.apply("Apaga") == "Apaga" and final.apply("Geve") == "Jev"      # remoção aplicada, resto intacto
    assert live.apply("Fulano") == "Beltrano"
    # variação aprendida por voz na MESMA entrada que a tela edita também sobrevive
    sw.window.destroy(); sw.show(visible=False)
    live.add_variant("Velho", "Velo")
    row = next(r for r in sw.rows if r["right"] == "Velho"); row["except_after"] = ["x"]
    sw.save()
    assert Dictionary(rp).apply("Velo") == "Velho"
    sw.window.destroy(); root.destroy()

# --- REGRESSÃO 2: edição externa (migrate_seed com o app aberto) sobrevive ao próximo save
xp = os.path.join(tmp, "reg2.json")
json.dump({"terms": ["Jev"], "corrections": {"Geve": "Jev"}}, open(xp, "w", encoding="utf-8"))
app = Dictionary(xp)                                          # app aberto, dicionário em memória
migrate_seed.migrate(xp)                                      # seed rodado por fora
st = os.stat(xp); os.utime(xp, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000_000))
assert app.apply("o new e New York") == "o Neo e New York"    # app já enxerga o seed sem reiniciar
app.add_correction("Fulano", "Beltrano")                      # próximo save do app
out = json.load(open(xp, encoding="utf-8"))["corrections"]
assert "Neo" in out and "Trinity" in out and out["Fulano"] == "Beltrano" and out["Geve"] == "Jev", out
# save() direto (sem mutação passando por _refresh) também une o que veio de fora
json.dump({"corrections": {"Geve": "Jev", "Externo": "Ext"}}, open(xp, "w", encoding="utf-8"))
st = os.stat(xp); os.utime(xp, ns=(st.st_atime_ns, st.st_mtime_ns + 9_000_000_000))
app.save()
out = json.load(open(xp, encoding="utf-8"))["corrections"]
assert out["Externo"] == "Ext" and out["Fulano"] == "Beltrano", out
# edição externa + add_term / ignore_suggestion
json.dump({"terms": ["Novo"], "corrections": {}}, open(xp, "w", encoding="utf-8"))
st = os.stat(xp); os.utime(xp, ns=(st.st_atime_ns, st.st_mtime_ns + 12_000_000_000))
app.add_term("Outro")
assert json.load(open(xp, encoding="utf-8"))["terms"] == ["Novo", "Outro"]

# --- REGRESSÃO 3: formulário Nova troca/Editar nunca fica oculto segurando o grab (janela do Dicionário "morta")
# Abre janelas de verdade: só roda no desktop oculto (DICTFLOW_TEST_HIDDEN_DESKTOP=1), nunca na tela do usuário.
if GUI and os.environ.get("DICTFLOW_TEST_HIDDEN_DESKTOP") == "1":
    import time
    import spelling_ui
    root = tk.Tk(); root.withdraw()
    r3 = os.path.join(tmp, "reg3.json")
    json.dump({"terms": [], "corrections": {"Geve": "Jev"}}, open(r3, "w", encoding="utf-8"))
    d3 = Dictionary(r3)
    sw = spelling_ui.SpellingWindow(root, d3)
    sw.show()
    root.update()
    assert sw.window.winfo_viewable()

    def pump(secs, until=None):
        t0 = time.time()
        while time.time() - t0 < secs and not (until and until()):
            root.update(); time.sleep(0.01)

    sw.add(); pump(0.3)
    f = sw.form
    assert f.window.winfo_viewable()
    assert f.window.grab_current() == f.window, "formulário visível deve segurar o grab"
    sw.add(); assert sw.form is f                       # segundo Adicionar não empilha outro formulário
    # estado do bug: formulário oculto com o grab na mão -> tem que se recuperar sozinho
    f.window.withdraw(); root.update()
    assert f.window.grab_current() is None, "grab preso a janela oculta (bug do Dicionário morto)"
    pump(2, lambda: f.window.winfo_viewable())
    assert f.window.winfo_viewable(), "formulário oculto não reapareceu"
    assert f.window.grab_current() == f.window
    # adicionar
    f.vars["right"].set("Neo3"); f.vars["variants"].set("Nio, Niu")
    f.ok(); pump(0.2)
    assert not f.window.winfo_exists() and sw.window.grab_current() is None
    assert Dictionary(r3).apply("Nio") == "Neo3" and Dictionary(r3).apply("Niu") == "Neo3"
    # editar
    idx = next(i for i, r in enumerate(sw.rows) if r["right"] == "Neo3")
    sw.sel = idx; sw.edit(); pump(0.3)
    f = sw.form
    assert f.vars["right"].get() == "Neo3" and f.window.winfo_viewable()
    f.vars["variants"].set("Nio, Nuu"); f.ok(); pump(0.2)
    d = Dictionary(r3)
    assert d.apply("Nuu") == "Neo3" and d.apply("Niu") == "Niu" and d.apply("Geve") == "Jev"
    # remover
    sw.sel = next(i for i, r in enumerate(sw.rows) if r["right"] == "Neo3"); sw.delete(); pump(0.2)
    d = Dictionary(r3)
    assert d.apply("Nuu") == "Nuu" and d.apply("Geve") == "Jev"
    # minimizar/restaurar a janela-mãe com o formulário aberto não deixa grab em janela oculta
    sw.add(); pump(0.3); f = sw.form
    sw.window.iconify(); pump(0.4)
    assert f.window.grab_current() in (None, f.window) and not (f.window.grab_current() == f.window and not f.window.winfo_viewable())
    sw.window.deiconify(); pump(1.5, lambda: f.window.winfo_viewable())
    assert f.window.winfo_viewable()
    f.window.destroy(); pump(0.1)
    assert sw.window.grab_current() is None
    sw.window.destroy(); root.destroy()
    print("regressão 3 (formulário do Dicionário) ok")
else:
    print("NÃO TESTADO (precisa de DICTFLOW_TEST_HIDDEN_DESKTOP=1): regressão 3 formulário do Dicionário")

# --- compila todos os .py
for f in glob.glob(os.path.join(HERE, "**", "*.py"), recursive=True) + glob.glob(os.path.join(HERE, "..", "radar", "*.py")):
    py_compile.compile(f, cfile=os.path.join(tmp, "x.pyc"), doraise=True)

# --- smoke Tk real (janela criada e destruída, nunca exibida)
try:
    if not GUI:
        raise RuntimeError("NÃO TESTADO: precisa de DICTFLOW_TEST_GUI=1 (abre janela)")
    import tkinter as tk
    root = tk.Tk()
    root.withdraw()
except Exception as e:
    print("smoke Tk pulado:", e)
else:
    import spelling_ui
    dt = Dictionary(os.path.join(tmp, "ui.json"))
    sw = spelling_ui.SpellingWindow(root, dt)
    sw.show(visible=False)
    sw.rows = [{"right": "Neo", "variants": ["New"], "except_before": ["a"], "except_after": [], "enabled": True, "legacy": False, "extra": {}}]
    sw.refresh()
    sw.test_var.set("o new")
    sw.update_test()
    assert sw.after_var.get().startswith("o Neo") and "1 troca" in sw.after_var.get(), sw.after_var.get()
    sw.save()
    assert Dictionary(os.path.join(tmp, "ui.json")).apply("o new") == "o Neo"
    # busca da tabela: filtra sem mudar os índices das linhas
    sw.rows = [{"right": "Neo", "variants": ["New"], "except_before": ["a"], "except_after": [], "enabled": True, "legacy": False, "extra": {}},
               {"right": "Jev", "variants": ["Geve", "Jeve"], "except_before": [], "except_after": [], "enabled": False, "legacy": False, "extra": {}}]
    sw.refresh()
    assert sw.visible_indices() == [1, 0] and sw.visible_indices("geve") == [1] and sw.visible_indices("ANTES: a") == [0]  # A–Z
    assert sw.visible_indices("zzz") == []
    sw.search_var.set("jeve")
    assert sw.shown == [1] and sw.selected() is None
    sw.select(1)
    assert sw.selected() == 1                               # o índice é o da linha real
    sw.search_var.set("zzz")
    assert sw.shown == [] and "Nada encontrado" in sw.empty.cget("text")
    sw.search_var.set("")
    sw.rows = []
    sw.refresh()
    assert "Nenhuma troca ainda" in sw.empty.cget("text")
    # resultado do teste: Antes/Depois com as palavras trocadas em negrito
    sw.rows = [{"right": "Neo", "variants": ["New"], "except_before": [], "except_after": [], "enabled": True, "legacy": False, "extra": {}}]
    sw.refresh()
    sw.test_var.set("vamos falar com o new")
    shown = sw.result.get("1.0", "end")
    assert "Antes:" in shown and "Depois:" in shown and "Trocou: new → Neo" in shown, shown
    assert sw.result.get(*sw.result.tag_ranges("hit")[:2]) == "new"
    # formulário: aviso de palavra comum aparece e some
    got = []
    ef = spelling_ui.EntryForm(root, {}, got.append, visible=False)
    ef.vars["right"].set("Trinity"); ef.vars["variants"].set("triste")
    assert ef.warn.winfo_manager() == "pack" and "‘triste’ é uma palavra comum" in ef.warn.label.cget("text")
    ef.vars["before"].set("muito")
    assert ef.warn.winfo_manager() == ""
    ef.ok()
    assert got and got[0]["right"] == "Trinity" and got[0]["except_before"] == ["muito"]
    # captura de atalho: parser do Tk + validação
    hk = spelling_ui.hotkey_from_event
    assert hk("F9", 0x4 | 0x1) == "ctrl+shift+f9" and hk("f12", 0) == "f12" and hk("k", 0x4) == "ctrl+k"
    assert hk("k", 0x4 | 0x20000) == "ctrl+alt+k" and hk("Scroll_Lock", 0) == "scrolllock" and hk("Pause", 0x1) == "shift+pause"
    assert hk("Control_L", 0x4) is None and hk("Shift_L", 1) is None and hk("space", 0) is None and hk("F25", 0) is None
    assert spelling_ui.hotkey_label("ctrl+shift+f9") == "Ctrl+Shift+F9" and spelling_ui.hotkey_label("alt+k") == "Alt+K"
    assert spelling_ui.hotkey_label("") == "Desligado"
    if sys.platform == "win32":
        from platform_support import win as _w
        assert _w.parse_hotkey(hk("F9", 0x5)) == (frozenset({"ctrl", "shift"}), 0x78)
        assert _w.parse_hotkey(hk("F8", 0)) is None                      # F8 é da gravação: parser recusa
        assert _w.parse_hotkey(hk("k", 0)) is None                       # letra solta digitaria o texto

    class FakeSettings:
        supports_hotkey = True
        def __init__(self, path):
            self.path, self.auto, self.hot, self.busy, self.log = path, True, "ctrl+shift+f9", {"ctrl+f10"}, []
        def get_auto_learn(self): return self.auto
        def set_auto_learn(self, v):
            spelling_ui.write_config_keys(self.path, {"auto_learn": v}); self.auto = v
        def get_hotkey(self): return self.hot
        def check_hotkey(self, t): return "busy" if t in self.busy else "ok"
        def set_hotkey(self, t):
            spelling_ui.write_config_keys(self.path, {"correct_hotkey": t}); self.hot = t; return True
        def suspend_hotkey(self): self.log.append("off")
        def resume_hotkey(self): self.log.append("on")

    # config.json: grava só a chave pedida e mantém o resto; arquivo ilegível não é sobrescrito
    cfgp = os.path.join(tmp, "config.json")
    json.dump({"language": "pt-BR", "sound_volume": 0.5, "autolearn_exclude_apps": ["x"]}, open(cfgp, "w", encoding="utf-8"))
    spelling_ui.write_config_keys(cfgp, {"auto_learn": False})
    assert json.load(open(cfgp, encoding="utf-8")) == {"language": "pt-BR", "sound_volume": 0.5, "autolearn_exclude_apps": ["x"], "auto_learn": False}
    assert not os.path.exists(cfgp + ".tmp")
    bad = os.path.join(tmp, "bad.json"); open(bad, "w").write("{quebrado")
    try:
        spelling_ui.write_config_keys(bad, {"a": 1}); raise SystemExit("devia recusar")
    except ValueError:
        pass
    assert open(bad).read() == "{quebrado"
    # tela com configurações: interruptor grava auto_learn; atalho ao vivo
    fs = FakeSettings(cfgp)
    sw2 = spelling_ui.SpellingWindow(root, Dictionary(os.path.join(tmp, "ui2.json")), settings=fs)
    sw2.show(visible=False)
    assert sw2.learn_var.get() is True                          # lê o valor das configurações
    sw2.learn_var.set(False); sw2.toggle_learn()
    c = json.load(open(cfgp, encoding="utf-8"))
    assert c["auto_learn"] is False and c["language"] == "pt-BR" and c["sound_volume"] == 0.5
    assert sw2.hotkey_chip.cget("text") == "Ctrl+Shift+F9"
    dlg = spelling_ui.HotkeyDialog(sw2.window, fs, on_done=sw2.refresh_hotkey, visible=False)
    assert fs.log == ["off"]                                      # gancho solto durante a captura
    class Ev:  # evento falso do Tk
        def __init__(self, k, st): self.keysym, self.state = k, st
    dlg.on_key(Ev("Control_L", 4)); assert dlg.candidate is None
    dlg.on_key(Ev("F10", 4))
    assert dlg.candidate is None and "usado por outro programa" in dlg.msg.cget("text")
    dlg.on_key(Ev("F11", 4 | 1)); assert dlg.candidate == "ctrl+shift+f11" and str(dlg.use.cget("state")) == "normal"
    dlg.accept()
    assert fs.hot == "ctrl+shift+f11" and json.load(open(cfgp, encoding="utf-8"))["correct_hotkey"] == "ctrl+shift+f11"
    assert sw2.hotkey_chip.cget("text") == "Ctrl+Shift+F11" and not dlg.window.winfo_exists()
    sw2.reset_hotkey()
    assert fs.hot == "ctrl+shift+f9" and sw2.hotkey_chip.cget("text") == "Ctrl+Shift+F9"
    sw2.window.destroy()
    sw.window.destroy()

    # aviso flutuante: nunca rouba foco
    import toast_ui
    tt = toast_ui.Toast(root)
    clicks = []
    if sys.platform == "win32":
        import ctypes
        assert tt.exstyle & toast_ui.WS_EX_NOACTIVATE and tt.exstyle & toast_ui.WS_EX_TOOLWINDOW, hex(tt.exstyle)
        fg = ctypes.windll.user32.GetForegroundWindow
    tt.show_learned("triste", "Trinity", on_undo=lambda: clicks.append("undo"), on_never=lambda: clicks.append("never"))
    root.update()
    assert tt.visible() and tt.title.cget("text") == "Aprendi: triste → Trinity"
    assert tt.sub.cget("text") == "Vale a partir do próximo ditado."
    assert [b.cget("text") for b in tt.buttons.winfo_children()] == ["Desfazer", "Nunca"]
    assert tt.sub.winfo_reqwidth() + tt.buttons.winfo_reqwidth() <= toast_ui.WIDTH - 28   # cabe nos 340 px
    if sys.platform == "win32":
        assert ctypes.windll.user32.IsWindowVisible(tt._hwnd()) and fg() != tt._hwnd()
    tt.buttons.winfo_children()[0].event_generate("<Button-1>")
    root.update()
    assert clicks == ["undo"] and not tt.visible()
    tt.show_confirm("new", "Neo", on_yes=lambda: clicks.append("yes"), on_no=lambda: clicks.append("no"))
    assert tt.title.cget("text").startswith("Posso aprender?") and [b.cget("text") for b in tt.buttons.winfo_children()] == ["Sim", "Não"]
    assert tt.sub.winfo_reqwidth() + tt.buttons.winfo_reqwidth() <= toast_ui.WIDTH - 28 and tt.title.winfo_reqwidth() <= toast_ui.WIDTH - 28
    assert tt.sub.cget("text") == "Vai valer em qualquer frase."
    tt.show_learned("a", "b")                                     # aviso novo substitui o anterior (sem 'no' de timeout)
    assert tt.title.cget("text") == "Aprendi: a → b" and clicks == ["undo"]
    tt.hide(); assert not tt.visible()
    toast_ui.CONFIRM_MS = 20                                      # sem clique: expira sem chamar 'Não' (nada gravado)
    tt.show_confirm("new", "Neo", on_yes=lambda: clicks.append("yes"), on_no=lambda: clicks.append("no"))
    import time
    t0 = time.time()
    while tt.visible() and time.time() - t0 < 2:
        root.update(); time.sleep(0.01)
    assert not tt.visible() and clicks == ["undo"], clicks
    tt.window.destroy()
    cw = spelling_ui.CorrectionWindow(root, dt, lambda: "o triste falou")
    cw.show(visible=False)
    cw.text.delete("1.0", "end"); cw.text.insert("1.0", "o Trinity falou")
    cw.confirm()
    assert cw.pending == [("triste", "Trinity")], cw.pending
    cw.never()
    assert dt.is_ignored("triste", "Trinity")
    assert not cw.window.winfo_exists()   # sem mais sugestões, fechou sozinha
    root.destroy()
print("ok")

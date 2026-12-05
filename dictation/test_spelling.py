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

# --- atalho F9 (Windows): nome -> tecla virtual, e Hotkeys aceita on_correct sem quebrar a assinatura antiga
if sys.platform == "win32":
    from platform_support import win
    assert win.vk_from_name("f9") == 0x78 and win.vk_from_name("F8") == 0x77 and win.vk_from_name("a") == 0x41
    assert win.vk_from_name("ctrl", 0x78) == 0x78 and win.vk_from_name("") is None
    h = win.Hotkeys(lambda: 0, lambda: 0, lambda: 0, secondary="f8")                 # assinatura antiga
    assert h.on_correct is None and h.correct_vk == 0x78
    h = win.Hotkeys(lambda: 0, lambda: 0, lambda: 0, on_correct=lambda: 0, correct_hotkey="f10")
    assert h.correct_vk == 0x79

# --- compila todos os .py
for f in glob.glob(os.path.join(HERE, "**", "*.py"), recursive=True) + glob.glob(os.path.join(HERE, "..", "radar", "*.py")):
    py_compile.compile(f, cfile=os.path.join(tmp, "x.pyc"), doraise=True)

# --- smoke Tk real (janela criada e destruída, nunca exibida)
try:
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
    sw.window.destroy()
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

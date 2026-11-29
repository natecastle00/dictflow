import os, tempfile
from dictionary import Dictionary
d = Dictionary(os.path.join(tempfile.mkdtemp(), "d.json"))
assert d.command("aprende Gêve para Jev").startswith("Aprendido")
assert d.apply("Usa o geve hoje") == "Usa o Jev hoje"
d.add_term("Deepgram")
assert d.apply("o Dipgram é bom") == "o Deepgram é bom"
assert d.apply("vou comer") == "vou comer"
assert d.command("tudo certo por aqui") is None
print("ok")

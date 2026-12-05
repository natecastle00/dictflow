import json, os, tempfile
from dictionary import Dictionary

tmp = tempfile.mkdtemp()
P = lambda n="d.json": os.path.join(tmp, n)

# --- comportamento original (formato antigo + fuzzy + voz)
d = Dictionary(P())
assert d.command("aprende Gêve para Jev").startswith("Aprendido")
assert d.apply("Usa o geve hoje") == "Usa o Jev hoje"
d.add_term("Deepgram")
assert d.apply("o Dipgram é bom") == "o Deepgram é bom"
assert d.apply("vou comer") == "vou comer"
assert d.command("tudo certo por aqui") is None
# voz mantém o formato antigo no arquivo
assert json.load(open(P(), encoding="utf-8"))["corrections"]["Gêve"] == "Jev"

# --- formato antigo carregado de arquivo, com chave desconhecida preservada
json.dump({"terms": ["Jev"], "corrections": {"Geve": "Jev"}, "meu_campo": {"x": 1}},
          open(P("old.json"), "w", encoding="utf-8"))
d = Dictionary(P("old.json"))
assert d.apply("o Geve") == "o Jev"
d.add_term("Moon")
saved = json.load(open(P("old.json"), encoding="utf-8"))
assert saved["corrections"] == {"Geve": "Jev"}, saved           # não editada: segue no formato antigo
assert saved["meu_campo"] == {"x": 1}                            # chave desconhecida preservada

# --- formato novo: múltiplas variações, exceções antes/depois, desativado
SEED = {"terms": [], "corrections": {
    "Neo": {"variants": ["New", "Néo"], "except_before": ["a", "brand"], "except_after": ["york", "balance"],
            "enabled": True, "nota": "x"},
    "Zed": {"variants": ["Zede"], "enabled": False},
    "Geve": "Jev"}}
json.dump(SEED, open(P("new.json"), "w", encoding="utf-8"))
d = Dictionary(P("new.json"))
assert d.apply("falei com o new ontem") == "falei com o Neo ontem"
assert d.apply("falei com o Néo e o NEO") == "falei com o Neo e o Neo"  # várias variações, sem acento/caixa
assert d.apply("New York") == "New York"
assert d.apply("brand new") == "brand new"                        # except_before
assert d.apply("a new") == "a new"
assert d.apply("New Balance") == "New Balance"                    # except_after
assert d.apply("new-york") == "new-york"
assert d.apply("Olá, New.") == "Olá, Neo."
assert d.apply("brand. New") == "brand. Neo"                      # pontuação quebra o contexto
assert d.apply("Zede chegou") == "Zede chegou"                    # desativado não troca
assert d.apply("o Geve") == "o Jev"                               # formato antigo no mesmo arquivo
# fuzzy não "conserta" exceção nem variação desativada
d2 = Dictionary(P("new.json"))
d2.terms = ["Zede2", "Zede"]
assert d2.apply("Zede e Zed") == "Zede e Zed"
d3 = Dictionary(P("new.json")); d3.terms = ["Nova", "Balanço"]
assert d3.apply("Balance") == "Balance"                           # palavra de exceção protegida do fuzzy

# frase mais longa primeiro
d = Dictionary(P("p.json"))
d.set_rows([{"right": "NY", "variants": ["new york"]},
            {"right": "Neo", "variants": ["new"]}])
assert d.apply("em New York com o new") == "em NY com o Neo"

# --- test(): não grava
d = Dictionary(P("new.json"))
before = open(P("new.json"), "rb").read()
out, ch = d.test("com o New e New York")
assert out == "com o Neo e New York" and ch == [("New", "Neo")], (out, ch)
assert open(P("new.json"), "rb").read() == before

# --- salvar: entrada nova nunca perde chaves desconhecidas nem top-level
d.add_term("Moon")
s = json.load(open(P("new.json"), encoding="utf-8"))
assert s["corrections"]["Neo"]["nota"] == "x" and s["corrections"]["Geve"] == "Jev"
assert s["corrections"]["Neo"]["except_after"] == ["york", "balance"]

# --- add_variant + ignored_suggestions
d.add_variant("Neo", "Nio")
assert d.apply("o Nio") == "o Neo"
d.add_variant("Kanban", "Camban")
assert d.apply("o camban") == "o Kanban"
assert not d.is_ignored("a", "b")
d.ignore_suggestion("casa", "Caza")
assert d.is_ignored("CASA", "caza")
d4 = Dictionary(P("new.json"))
assert d4.is_ignored("casa", "Caza") and d4.apply("o Nio") == "o Neo"

# --- corrompido vira vazio, não derruba, e guarda cópia
open(P("bad.json"), "w").write("{nao é json")
d = Dictionary(P("bad.json"))
assert d.apply("olá") == "olá" and d.terms == [] and d.get_rows() == []
assert os.path.exists(P("bad.json") + ".corrupt.bak")
open(P("bad2.json"), "w").write('["lista"]')
assert Dictionary(P("bad2.json")).apply("x") == "x"

# --- gravação atômica: sem .tmp sobrando
assert not [f for f in os.listdir(tmp) if f.endswith(".tmp")]

# --- keyterms: só destinos ativos
d = Dictionary(P("new.json"))
kt = d.keyterms()
assert "Neo" in kt and "Zed" not in kt
print("ok")

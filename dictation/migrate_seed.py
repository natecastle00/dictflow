"""Acrescenta Neo e Trinity ao dictionary.json (idempotente, só soma, faz backup .bak).

Uso: python migrate_seed.py [caminho/do/dictionary.json]
Prefira rodar com o app fechado; com ele aberto, o dicionário relê o arquivo na próxima fala ou edição.
"""
import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SEED = {
    "Neo": {
        "variants": ["New", "Néo"],
        "except_before": ["a", "brand", "this", "that", "the", "my", "your", "our", "any", "every", "no", "some", "is", "what's", "it's", "that's", "there's"],
        "except_after": ["york", "balance", "era", "year", "deal", "feature", "version", "jersey", "zealand",
                         "line", "post", "page", "tab", "window", "file", "folder", "user", "account", "message"],
        "enabled": True,
    },
    "Trinity": {
        "variants": ["Triste"],
        "except_before": ["estou", "fiquei", "ficou", "muito", "tão", "mais", "ainda", "foi", "era", "é", "ser",
                          "fica", "fico", "está", "sinto", "um", "uma", "meio", "bem", "tá", "pra", "para", "que", "achou", "achei", "acho"],
        "except_after": ["demais", "com", "pelo", "pela", "porque", "que", "e", "mas", "ao", "né", "de", "da",
                         "do", "por"],
        "enabled": True,
    },
}


def migrate(path):
    """Retorna a lista de chaves acrescentadas. Nunca remove nem altera o que já existe."""
    data = {}
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8-sig") as f:
            data = json.load(f)  # JSON inválido: erro, nada é gravado
        if not isinstance(data, dict):
            raise ValueError("dictionary.json não é um objeto JSON")
    corr = data.setdefault("corrections", {})
    added = [k for k in SEED if k not in corr]
    if not added:
        return []
    if os.path.exists(path):
        shutil.copyfile(path, path + ".bak")
    for k in added:
        corr[k] = SEED[k]
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)
    return added


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "dictionary.json")
    done = migrate(target)
    print("Acrescentado: " + ", ".join(done) if done else "Nada a fazer (já migrado).")

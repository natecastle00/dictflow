"""Dicionário pessoal do DictFlow: termos, correções (com exceções) e autoaprendizado.

Formatos aceitos em "corrections" (podem conviver no mesmo arquivo):
  antigo: {"errado": "Certo"}
  novo:   {"Certo": {"variants": ["new", "Néo"], "except_before": ["a"],
                     "except_after": ["york"], "enabled": true}}
"""
import difflib
import json
import os
import re
import shutil
import threading
import unicodedata

_WORD = re.compile(r"[\w'’-]+", re.UNICODE)
_TOKEN = re.compile(r"\w+(?:['’]\w+)*", re.UNICODE)
_LEARN = re.compile(
    r"^\W*(?:aprend[ae]r?|corrij[ao]|corrig[ei]r?|corrige)\s+(.+?)\s+(?:para|como|por)\s+(.+?)\W*$",
    re.IGNORECASE)
_ADD = re.compile(
    r"^\W*(?:adicion[ae]r?|anot[ae]r?)\s+(.+?)\s+(?:ao|no|em|ao meu)\s+dicion[aá]rio\W*$",
    re.IGNORECASE)

# Palavras comuns (pt + en): uma variação assim troca texto normal sem querer.
COMMON_WORDS = frozenset("""
a o as os um uma uns umas e é ou mas que de da do das dos em no na nos nas por para pra com sem se
ao aos à às já só não sim mais menos muito pouco bem mal tão ser foi era são está estou tá eu tu ele
ela nós eles elas me te lhe meu minha seu sua isso isto esse essa este esta aquilo aqui ali lá onde
como quando quem qual então também ainda sempre nunca hoje ontem amanhã agora depois antes
novo nova novos novas triste tristes velho velha bom boa grande pequeno pequena
the an and or but if of in on at to for with from by is are was were be been it this that these those
i you he she we they my your his her our their me him them us not no yes new old good bad big small
more less very much many some any all every one two just also then than so as up out about
""".split())

_PLURAL_SUFFIXES = ("s", "es")
_BREAK_CHARS = set(".!?;:" + chr(0x2026) + chr(10))  # fim de frase: quebra o contexto das exceções


def _fold(s):
    s = unicodedata.normalize("NFD", s.lower().replace("’", "'"))
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


def _phon(s):
    """Chave fonética simples pt-BR: 'geve' e 'jev' ficam parecidos."""
    s = _fold(s)
    s = re.sub(r"g(?=[ei])", "j", s)
    s = re.sub(r"ph", "f", s)
    s = re.sub(r"[ck](?=[aou])|ck", "k", s)
    s = re.sub(r"(.)\1+", r"\1", s)
    return s


def is_common(phrase):
    """True se TODAS as palavras da frase são comuns (pt/en): variação perigosa sem exceções."""
    toks = [_fold(t) for t in _TOKEN.findall(phrase)]
    common = {_fold(w) for w in COMMON_WORDS}
    return bool(toks) and all(t in common for t in toks)


def _clean_list(v):
    if isinstance(v, str):
        v = v.split(",")
    if not isinstance(v, (list, tuple)):
        return []
    out = []
    for x in v:
        x = str(x).strip()
        if x and _fold(x) not in {_fold(o) for o in out}:
            out.append(x[:60])
    return out


def split_csv(text):
    """'a, b ,c' -> ['a','b','c'] (para formulários)."""
    return _clean_list(text)


def _new_row(right, variants, except_before=(), except_after=(), enabled=True, legacy=False, extra=None):
    return {"right": right, "variants": list(variants), "except_before": list(except_before),
            "except_after": list(except_after), "enabled": bool(enabled), "legacy": legacy,
            "extra": dict(extra or {})}


def _same_plural(a, b):
    a, b = _fold(a), _fold(b)
    return any(a + s == b or b + s == a for s in _PLURAL_SUFFIXES)


def suggest(original, edited, ignored=None):
    """Compara o texto ditado com o editado e sugere pares (errado, certo).

    Só troca de até 3 palavras de cada lado. Ignora maiúscula, acento, pontuação e plural simples.
    ignored: pares (errado, certo) a não sugerir de novo.
    """
    a = _TOKEN.findall(original or "")
    b = _TOKEN.findall(edited or "")
    skip = {(_fold(x), _fold(y)) for x, y in (ignored or [])}
    sm = difflib.SequenceMatcher(None, [_fold(t) for t in a], [_fold(t) for t in b], autojunk=False)
    out = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag != "replace" or not (1 <= i2 - i1 <= 3 and 1 <= j2 - j1 <= 3):
            continue
        wrong, right = " ".join(a[i1:i2]), " ".join(b[j1:j2])
        if _fold(wrong) == _fold(right) or _same_plural(wrong, right):
            continue
        if (_fold(wrong), _fold(right)) in skip or (wrong, right) in out:
            continue
        out.append((wrong, right))
    return out


def row_origin(r):
    """'auto' se a troca foi aprendida sozinha; 'manual' para o resto (inclui entradas antigas, sem o campo)."""
    return "auto" if (r.get("extra") or {}).get("origin") == "auto" else "manual"


def _row_key(r):
    """Identidade de uma linha: legada = (certo, variação); nova = certo."""
    if r.get("legacy") and r.get("variants"):
        return ("L", _fold(r["right"]), _fold(r["variants"][0]))
    return ("N", _fold(r["right"]))


class Dictionary:
    def __init__(self, path, fuzzy=True, threshold=0.85):
        self.path = path
        self.fuzzy = fuzzy
        self.threshold = threshold
        self.lock = threading.RLock()
        self.terms = []
        self.rows = []          # linhas de correção (ver _new_row)
        self.ignored = []       # [[errado, certo], ...] sugestões que o usuário silenciou
        self.extra = {}         # chaves desconhecidas do JSON: nunca se perdem
        self._mtime = None      # mtime do arquivo na última leitura/gravação nossa
        self.load()

    # ---- leitura / gravação -------------------------------------------------
    def _stat(self):
        try:
            return os.stat(self.path).st_mtime_ns
        except OSError:
            return None

    def _refresh(self):
        """Mudança externa no arquivo (ex.: migrate_seed.py, edição à mão): relê antes de qualquer mutação."""
        with self.lock:
            if self._stat() != self._mtime:
                self.load()

    def load(self):
        if not os.path.exists(self.path):
            return
        self._mtime = self._stat()
        try:
            with open(self.path, "r", encoding="utf-8-sig") as f:
                d = json.load(f)
            if not isinstance(d, dict):
                raise ValueError("raiz não é objeto")
            terms = [t for t in d.get("terms", []) if isinstance(t, str) and t.strip()]
            rows = []
            for k, v in dict(d.get("corrections", {})).items():
                if isinstance(v, str):
                    rows.append(_new_row(v, [k], legacy=True))
                elif isinstance(v, dict):
                    known = {"variants", "except_before", "except_after", "enabled"}
                    rows.append(_new_row(
                        k, _clean_list(v.get("variants", [])), _clean_list(v.get("except_before", [])),
                        _clean_list(v.get("except_after", [])), v.get("enabled", True) is not False,
                        extra={x: y for x, y in v.items() if x not in known}))
            ignored = [[str(p[0]), str(p[1])] for p in d.get("ignored_suggestions", [])
                       if isinstance(p, (list, tuple)) and len(p) == 2]
            extra = {k: v for k, v in d.items() if k not in ("terms", "corrections", "ignored_suggestions")}
        except Exception:
            # ponytail: arquivo corrompido vira dicionário vazio; não derruba o ditado.
            # Guarda uma cópia para o Nate recuperar à mão antes de qualquer gravação.
            try:
                shutil.copyfile(self.path, self.path + ".corrupt.bak")
            except Exception:
                pass
            return
        with self.lock:
            self.terms, self.rows, self.ignored, self.extra = terms, rows, ignored, extra

    def _to_json(self):
        corr = {}
        for r in self.rows:
            if r["legacy"] and len(r["variants"]) == 1 and not r["extra"] and r["enabled"] \
                    and not r["except_before"] and not r["except_after"]:
                if r["variants"][0] not in corr:
                    corr[r["variants"][0]] = r["right"]
                continue
            entry = corr.get(r["right"])
            if isinstance(entry, dict):  # mesma palavra certa já existe: junta variações
                entry["variants"] = _clean_list(entry["variants"] + r["variants"])
                continue
            e = {"variants": r["variants"]}
            if r["except_before"]:
                e["except_before"] = r["except_before"]
            if r["except_after"]:
                e["except_after"] = r["except_after"]
            e["enabled"] = r["enabled"]
            e.update(r["extra"])
            corr[r["right"]] = e
        data = dict(self.extra)
        data["terms"] = self.terms
        data["corrections"] = corr
        if self.ignored:
            data["ignored_suggestions"] = self.ignored
        return data

    def _merge_disk(self):
        """Une ao estado em memória o que existe só no disco (nunca remove nada do que está em memória)."""
        mine = (self.terms, self.rows, self.ignored, self.extra, self._mtime)
        self.load()
        d_terms, d_rows, d_ign, d_extra = self.terms, self.rows, self.ignored, self.extra
        self.terms, self.rows, self.ignored, self.extra = mine[0], mine[1], mine[2], mine[3]
        have = {_fold(t) for t in self.terms}
        self.terms += [t for t in d_terms if _fold(t) not in have]
        keys = {_row_key(r) for r in self.rows}
        self.rows += [r for r in d_rows if _row_key(r) not in keys]
        self.ignored += [p for p in d_ign if p not in self.ignored]
        for k, v in d_extra.items():
            self.extra.setdefault(k, v)

    def save(self):
        with self.lock:
            if self._stat() != self._mtime:
                self._merge_disk()
            data = self._to_json()
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            os.replace(tmp, self.path)
            self._mtime = self._stat()

    # ---- API para a tela -----------------------------------------------------
    def get_rows(self):
        with self.lock:
            return [{**r, "variants": list(r["variants"]), "except_before": list(r["except_before"]),
                     "except_after": list(r["except_after"]), "extra": dict(r["extra"])}
                    for r in self.rows]

    def set_rows(self, rows):
        """Substitui as correções (a tela devolve tudo) e grava. Linhas legacy não editadas continuam no formato antigo."""
        clean = []
        for r in rows:
            right = str(r.get("right", "")).strip()[:60]
            variants = _clean_list(r.get("variants", []))
            if not right or not variants:
                continue
            clean.append(_new_row(right, variants, _clean_list(r.get("except_before", [])),
                                  _clean_list(r.get("except_after", [])), r.get("enabled", True),
                                  bool(r.get("legacy")), r.get("extra")))
        with self.lock:
            self._refresh()
            self.rows = clean
            self.save()

    def apply_changes(self, added=(), edited=(), removed=()):
        """Aplica só o que o usuário mudou na tela sobre o estado ATUAL (inclui o que a voz aprendeu depois
        de a tela abrir). edited = [(linha_original, linha_nova)]; removed = [linha_original]."""
        def clean(r):
            right = str(r.get("right", "")).strip()[:60]
            variants = _clean_list(r.get("variants", []))
            if not right or not variants:
                return None
            return _new_row(right, variants, _clean_list(r.get("except_before", [])),
                            _clean_list(r.get("except_after", [])), r.get("enabled", True),
                            bool(r.get("legacy")), r.get("extra"))
        with self.lock:
            self._refresh()
            for old in removed:
                k = _row_key(old)
                self.rows = [r for r in self.rows if _row_key(r) != k]
            for old, new in edited:
                new = clean(new)
                k = _row_key(old)
                idx = next((i for i, r in enumerate(self.rows) if _row_key(r) == k), None)
                if new is None:
                    if idx is not None:
                        del self.rows[idx]
                    continue
                if idx is None:
                    self.rows.append(new)
                    continue
                # variações que a voz acrescentou depois do retrato sobrevivem à edição
                seen = {_fold(v) for v in old.get("variants", [])}
                new["variants"] = _clean_list(new["variants"] + [v for v in self.rows[idx]["variants"]
                                                                if _fold(v) not in seen])
                self.rows[idx] = new
            for new in added:
                new = clean(new)
                if new is None:
                    continue
                same = next((r for r in self.rows if not new["legacy"] and not r["legacy"]
                             and _fold(r["right"]) == _fold(new["right"])), None)
                if same is not None:
                    same["variants"] = _clean_list(same["variants"] + new["variants"])
                else:
                    self.rows.append(new)
            self.save()

    def add_variant(self, right, variant, except_before=(), except_after=()):
        """Adiciona 'variant' como variação de 'right' (cria a entrada se preciso). Retorna a linha."""
        right, variant = right.strip()[:60], variant.strip()[:60]
        if not right or not variant or variant == right:
            return None
        with self.lock:
            self._refresh()
            if self.is_disabled(right):
                return None
            fv = _fold(variant)
            for r in self.rows:  # variação não pode ficar duplicada em outra entrada
                if _fold(r["right"]) != _fold(right) and fv in {_fold(v) for v in r["variants"]}:
                    r["variants"] = [v for v in r["variants"] if _fold(v) != fv]
            self.rows = [r for r in self.rows if r["variants"]]
            row = next((r for r in self.rows if not r["legacy"] and _fold(r["right"]) == _fold(right)), None)
            if row is None:
                row = _new_row(right, [], legacy=False)
                self.rows.append(row)
            if fv not in {_fold(v) for v in row["variants"]}:
                row["variants"].append(variant)
            row["except_before"] = _clean_list(row["except_before"] + list(except_before))
            row["except_after"] = _clean_list(row["except_after"] + list(except_after))
            self.save()
            return row

    def add_learned(self, wrong, right):
        """Aprendizado automático: 'wrong' vira variação de 'right' (cria a entrada ou acrescenta à existente).

        Retorna um token (dict) para undo_learned, ou None se nada foi feito: par inválido, entrada de 'right'
        desativada, 'wrong' já é variação dessa palavra, 'wrong' pertence a entrada desativada ou o par foi silenciado.
        """
        wrong, right = wrong.strip()[:60], right.strip()[:60]
        if not wrong or not right or wrong == right or _fold(wrong) == _fold(right):
            return None
        fw = _fold(wrong)
        with self.lock:
            self._refresh()
            if self.is_disabled(right) or self.is_ignored(wrong, right):
                return None
            for r in self.rows:
                has = fw in {_fold(v) for v in r["variants"]}
                if not has:
                    continue
                if _fold(r["right"]) == _fold(right) or not r["enabled"]:
                    return None  # já é variação dela (ou de uma entrada que o Nate desativou)
            displaced = []
            for r in self.rows:  # variação não fica em duas entradas: guarda de onde saiu para o undo
                if fw in {_fold(v) for v in r["variants"]}:
                    displaced.append({"right": r["right"], "legacy": r["legacy"],
                                      "variant": next(v for v in r["variants"] if _fold(v) == fw)})
                    r["variants"] = [v for v in r["variants"] if _fold(v) != fw]
            self.rows = [r for r in self.rows if r["variants"]]
            row = next((r for r in self.rows if not r["legacy"] and _fold(r["right"]) == _fold(right)), None)
            created = row is None
            if created:
                row = _new_row(right, [], legacy=False, extra={"origin": "auto"})
                self.rows.append(row)
            row["variants"].append(wrong)
            self.save()
            return {"wrong": wrong, "right": row["right"], "created_row": created, "displaced": displaced}

    def undo_learned(self, token):
        """Desfaz só o que add_learned fez com esse token (o resto do dicionário fica). False se já estava desfeito."""
        if not isinstance(token, dict) or "wrong" not in token:
            return False
        fw, fr = _fold(token["wrong"]), _fold(token["right"])
        changed = False
        with self.lock:
            self._refresh()
            row = next((r for r in self.rows if not r["legacy"] and _fold(r["right"]) == fr
                        and fw in {_fold(v) for v in r["variants"]}), None)
            if row is not None:
                row["variants"] = [v for v in row["variants"] if _fold(v) != fw]
                changed = True
                extras = [k for k in row["extra"] if k != "origin"]
                if not row["variants"] and token.get("created_row") and not row["except_before"] \
                        and not row["except_after"] and not extras:
                    self.rows.remove(row)
            else:
                return False  # nada para desfazer: não restaura "deslocados" por cima de edição posterior
            for d in token.get("displaced", []):
                fd = _fold(d["right"])
                dest = next((r for r in self.rows if _fold(r["right"]) == fd and r["legacy"] == d["legacy"]
                             and (not d["legacy"] or r["variants"][:1] == [d["variant"]])), None)
                if dest is None:
                    self.rows.append(_new_row(d["right"], [d["variant"]], legacy=d["legacy"]))
                elif _fold(d["variant"]) not in {_fold(v) for v in dest["variants"]}:
                    dest["variants"].append(d["variant"])
            self.rows = [r for r in self.rows if r["variants"]]
            if changed:
                self.save()
        return changed

    def is_disabled(self, right):
        """True se a palavra certa já existe numa entrada DESATIVADA (não acrescentamos nada nela sozinhos)."""
        with self.lock:
            return any(not r["enabled"] and _fold(r["right"]) == _fold(right) for r in self.rows)

    def is_ignored(self, wrong, right):
        with self.lock:
            return any(_fold(a) == _fold(wrong) and _fold(b) == _fold(right) for a, b in self.ignored)

    def ignore_suggestion(self, wrong, right):
        with self.lock:
            self._refresh()
            if not self.is_ignored(wrong, right):
                self.ignored.append([wrong.strip(), right.strip()])
                self.save()

    # ---- termos e comandos ---------------------------------------------------
    def keyterms(self):
        """Termos enviados ao Deepgram (nova-3 keyterm): certos + destinos das correções ativas."""
        with self.lock:
            rights = [r["right"] for r in self.rows if r["enabled"]]
            out = list(dict.fromkeys(self.terms + rights))
        return out[:100]

    def add_term(self, term):
        term = term.strip()[:60]
        with self.lock:
            self._refresh()
            if term and _fold(term) not in {_fold(t) for t in self.terms}:
                self.terms.append(term)
                self.save()

    def add_correction(self, wrong, right):
        """Comando de voz 'aprende X para Y': mantém o formato antigo, ou acrescenta à entrada nova de Y."""
        wrong, right = wrong.strip()[:60], right.strip()[:60]
        if not wrong or not right or _fold(wrong) == _fold(right) and wrong == right:
            return False
        with self.lock:
            self._refresh()
            if self.is_disabled(right):
                return False
            fw = _fold(wrong)
            for r in self.rows:
                r["variants"] = [v for v in r["variants"] if _fold(v) != fw]
            self.rows = [r for r in self.rows if r["variants"]]
            new = next((r for r in self.rows if not r["legacy"] and _fold(r["right"]) == _fold(right)), None)
            if new is not None:
                new["variants"].append(wrong)
            else:
                self.rows.append(_new_row(right, [wrong], legacy=True))
            if _fold(right) not in {_fold(t) for t in self.terms}:
                self.terms.append(right)
            self.save()
        return True

    def command(self, text):
        """Comando de voz. Retorna mensagem (e não digita) ou None se for fala normal."""
        m = _LEARN.match(text)
        if m and len(text) < 120:
            if self.add_correction(m[1], m[2]):
                return f"Aprendido: {m[1]} → {m[2]}"
            if self.is_disabled(m[2]):
                return f"'{m[2].strip()}' está desativada no Auto spelling: reative lá para aprender"
            return None
        m = _ADD.match(text)
        if m and len(text) < 120:
            self.add_term(m[1])
            return f"Adicionado: {m[1]}"
        return None

    # ---- aplicação -----------------------------------------------------------
    def test(self, text):
        """Simula as trocas sem gravar nada. Retorna (texto trocado, [(original, novo), ...])."""
        return self._run(text)

    def apply(self, text):
        return self._run(text)[0]

    def _run(self, text):
        with self.lock:
            self._refresh()
            rows = self.get_rows()
            terms = list(self.terms)
        changes = []
        # palavras que o fuzzy nunca pode mexer: exceções, variações desativadas
        protect = set()
        rules = []  # (tokens dobrados da variação, row)
        for r in rows:
            for w in r["except_before"] + r["except_after"]:
                protect.update(_fold(t) for t in _TOKEN.findall(w))
            for v in r["variants"]:
                toks = [_fold(t) for t in _TOKEN.findall(v)]
                if not toks:
                    continue
                if r["enabled"]:
                    rules.append((toks, r))
                else:
                    protect.update(toks)
                    protect.update(_fold(t) for t in _TOKEN.findall(r["right"]))
        rules.sort(key=lambda x: (len(x[0]), sum(map(len, x[0]))), reverse=True)

        # 1) regras explícitas, frase mais longa primeiro, palavra inteira, sem acento/caixa
        toks = [(m.start(), m.end(), _fold(m.group(0))) for m in _TOKEN.finditer(text)]

        def gap_ok(i, j):  # vizinhas na mesma frase (vírgula não separa; ponto, ?, !, ; e : sim)
            return not (set(text[toks[i][1]:toks[j][0]]) & _BREAK_CHARS)

        out, last, i = [], 0, 0
        while i < len(toks):
            hit = None
            for vt, r in rules:
                n = len(vt)
                if i + n > len(toks) or [t[2] for t in toks[i:i + n]] != vt:
                    continue
                if any(not gap_ok(k, k + 1) for k in range(i, i + n - 1)):
                    continue
                before = _fold_set(r["except_before"]) if i > 0 and gap_ok(i - 1, i) else set()
                after = _fold_set(r["except_after"]) if i + n < len(toks) and gap_ok(i + n - 1, i + n) else set()
                if (i > 0 and toks[i - 1][2] in before) or (i + n < len(toks) and toks[i + n][2] in after):
                    protect.update(vt)  # excepted: nem regra nem fuzzy podem trocar
                    continue
                hit = (n, r)
                break
            if hit is None:
                i += 1
                continue
            n, r = hit
            s, e = toks[i][0], toks[i + n - 1][1]
            if text[s:e] != r["right"]:
                changes.append((text[s:e], r["right"]))
            out.append(text[last:s])
            out.append(r["right"])
            last = e
            i += n
        out.append(text[last:])
        text = "".join(out)

        # 2) fuzzy fonético contra os termos (pega "Geve" → "Jev" sem regra)
        if self.fuzzy:
            # entradas com exceções são ambíguas por natureza: o fuzzy não as usa como alvo
            ambiguous = {_fold(r["right"]) for r in rows if r["except_before"] or r["except_after"]}
            terms_f = [t for t in terms + [r["right"] for r in rows if r["enabled"]]
                       if _fold(t) not in ambiguous]
            keys = {_phon(t): t for t in terms_f if " " not in t.strip() and len(t) >= 3}
            known = {_fold(t) for t in terms_f}
            if keys:
                def fix(m):
                    w = m.group(0)
                    f = _fold(w)
                    if f in known or f in ambiguous or len(w) < 3 or any(t in protect for t in _TOKEN.findall(f)):
                        return w
                    best = difflib.get_close_matches(_phon(w), list(keys), n=1, cutoff=self.threshold)
                    if best:
                        changes.append((w, keys[best[0]]))
                        return keys[best[0]]
                    return w
                text = _WORD.sub(fix, text)
        return text, changes


def _fold_set(words):
    return {_fold(w) for w in words}

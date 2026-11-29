"""Dicionário pessoal do Deepgram Flow: termos, correções e autoaprendizado."""
import difflib
import json
import os
import re
import threading
import unicodedata

_WORD = re.compile(r"[\w'’-]+", re.UNICODE)
_LEARN = re.compile(
    r"^\W*(?:aprend[ae]r?|corrij[ao]|corrig[ei]r?|corrige)\s+(.+?)\s+(?:para|como|por)\s+(.+?)\W*$",
    re.IGNORECASE)
_ADD = re.compile(
    r"^\W*(?:adicion[ae]r?|anot[ae]r?)\s+(.+?)\s+(?:ao|no|em|ao meu)\s+dicion[aá]rio\W*$",
    re.IGNORECASE)


def _fold(s):
    s = unicodedata.normalize("NFD", s.lower())
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


def _phon(s):
    """Chave fonética simples pt-BR: 'geve' e 'jev' ficam parecidos."""
    s = _fold(s)
    s = re.sub(r"g(?=[ei])", "j", s)
    s = re.sub(r"ph", "f", s)
    s = re.sub(r"[ck](?=[aou])|ck", "k", s)
    s = re.sub(r"(.)\1+", r"\1", s)
    return s


class Dictionary:
    def __init__(self, path, fuzzy=True, threshold=0.85):
        self.path = path
        self.fuzzy = fuzzy
        self.threshold = threshold
        self.lock = threading.Lock()
        self.terms = []
        self.corrections = {}  # errado (fold) -> (errado original, certo)
        self.load()

    def load(self):
        if not os.path.exists(self.path):
            return
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                d = json.load(f)
            self.terms = [t for t in d.get("terms", []) if t.strip()]
            self.corrections = {_fold(k): (k, v) for k, v in d.get("corrections", {}).items()}
        except Exception:
            pass  # ponytail: arquivo corrompido vira dicionário vazio; não derruba o ditado

    def save(self):
        data = {"terms": self.terms,
                "corrections": {w: r for w, r in self.corrections.values()}}
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.path)

    def keyterms(self):
        """Termos enviados ao Deepgram (nova-3 keyterm): certos + destinos das correções."""
        out = list(dict.fromkeys(self.terms + [r for _, r in self.corrections.values()]))
        return out[:100]

    def add_term(self, term):
        term = term.strip()[:60]
        with self.lock:
            if term and _fold(term) not in {_fold(t) for t in self.terms}:
                self.terms.append(term)
                self.save()

    def add_correction(self, wrong, right):
        wrong, right = wrong.strip()[:60], right.strip()[:60]
        if not wrong or not right or _fold(wrong) == _fold(right) and wrong == right:
            return False
        with self.lock:
            self.corrections[_fold(wrong)] = (wrong, right)
            if _fold(right) not in {_fold(t) for t in self.terms}:
                self.terms.append(right)
            self.save()
        return True

    def command(self, text):
        """Comando de voz. Retorna mensagem (e não digita) ou None se for fala normal."""
        m = _LEARN.match(text)
        if m and len(text) < 120:
            return (f"Aprendido: {m[1]} → {m[2]}" if self.add_correction(m[1], m[2]) else None)
        m = _ADD.match(text)
        if m and len(text) < 120:
            self.add_term(m[1])
            return f"Adicionado: {m[1]}"
        return None

    def apply(self, text):
        with self.lock:
            corr = dict(self.corrections)
            terms = list(self.terms) + [r for _, r in corr.values()]
        # 1) regras explícitas, frase mais longa primeiro, palavra inteira, sem acento/caixa
        for key in sorted(corr, key=len, reverse=True):
            wrong, right = corr[key]
            pat = r"(?<![\w])" + r"\s+".join(re.escape(w) for w in wrong.split()) + r"(?![\w])"
            text = re.sub(pat, lambda _m, r=right: r, text, flags=re.IGNORECASE)
        # 2) fuzzy fonético contra os termos (pega "Geve" → "Jev" sem regra)
        if self.fuzzy and terms:
            keys = {_phon(t): t for t in terms if " " not in t.strip() and len(t) >= 3}
            def fix(m):
                w = m.group(0)
                if _fold(w) in {_fold(t) for t in terms}:
                    return w
                if len(w) < 3:
                    return w
                best = difflib.get_close_matches(_phon(w), list(keys), n=1, cutoff=self.threshold)
                return keys[best[0]] if best else w
            text = _WORD.sub(fix, text)
        return text

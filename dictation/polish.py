"""Polimento do ditado: pontuação, parágrafos e listas via Gemini. Falhou ou demorou? devolve o texto cru."""
import json
import logging
import os
import re
import urllib.request

logger = logging.getLogger("DeepgramFlow")
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

PROMPT = (
    "Voce formata ditados em portugues do Brasil. Receba a transcricao e devolva o MESMO texto, "
    "apenas com: pontuacao correta (virgula, ponto, interrogacao, exclamacao, reticencias quando a fala "
    "for hesitante), maiusculas, acentos e paragrafos. Quando a pessoa enumerar itens (primeiro, segundo, "
    "'tres coisas', 'a lista e'), formate como lista, um item por linha iniciando com '- ' (ou '1. ' se "
    "ela numerar). Remova apenas vicios de fala (ne, tipo, hum, eh) e gagueiras. NAO invente, NAO resuma, "
    "NAO responda ao conteudo, NAO traduza. Se a fala parecer uma pergunta ou pedido, apenas formate. "
    "Respeite a grafia destes termos: {terms}. Responda SOMENTE com o texto final."
)


def _key(cfg):
    k = os.environ.get("GEMINI_API_KEY")
    if k:
        return k.strip()
    path = cfg.get("env_file_path") or os.path.join(BASE_DIR, ".env")
    try:
        with open(path, encoding="utf-8", errors="ignore") as f:
            for line in f:
                if line.startswith("GEMINI_API_KEY="):
                    return line.split("=", 1)[1].strip().strip('"').strip("'") or None
    except Exception:
        pass
    return None


def enabled(cfg):
    """Só liga se houver GEMINI_API_KEY; sem chave o ditado segue com o texto cru (digitação ao vivo)."""
    return bool(cfg.get("polish", True)) and _key(cfg) is not None


def _words(s):
    return len(re.findall(r"\w+", s))


def polish(text, terms, cfg):
    n = _words(text)
    if n < int(cfg.get("polish_min_words", 8)):
        return text
    key = _key(cfg)
    if not key:
        return text
    model = cfg.get("polish_model", "gemini-flash-lite-latest")
    body = {
        "systemInstruction": {"parts": [{"text": PROMPT.format(terms=", ".join(terms) or "nenhum")}]},
        "contents": [{"parts": [{"text": text}]}],
        "generationConfig": {"temperature": 0.1},
    }
    try:
        req = urllib.request.Request(
            f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
            data=json.dumps(body).encode(),
            headers={"x-goog-api-key": key, "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=float(cfg.get("polish_timeout_sec", 5))) as r:
            out = json.load(r)["candidates"][0]["content"]["parts"][0]["text"].strip()
    except Exception as e:
        logger.warning(f"Polimento falhou, usando texto cru: {e}")
        return text
    m = _words(out)
    # ponytail: trava simples; se o modelo cortou/inventou muito, descarta e usa o texto cru
    if not out or m < n * 0.6 or m > n * 1.3:
        logger.warning(f"Polimento descartado ({n}->{m} palavras).")
        return text
    return out

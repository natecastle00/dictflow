"""Aprendizado automático: percebe quando você corrige à mão uma palavra ditada e aprende o par (errado → certo).

Duas partes, separadas para testar sem Windows:
  - lógica pura: find_corrections(baseline, current, dictated) e AutoLearner (máquina de estados com relógio injetável);
  - I/O: UIAFieldReader, um worker PowerShell persistente que lê o campo em foco via Windows UI Automation.

PRIVACIDADE: o texto do campo vive só em variáveis locais (RAM) durante a observação (até 3 min) e é apagado ao
terminar; nunca é logado, gravado ou enviado. Só o par aprendido vai para o dicionário; o log diz apenas
"aprendido X → Y" (e o nome do app quando ele não é legível), sem contexto.
"""
import difflib
import json
import logging
import os
import queue
import re
import subprocess
import threading
import time

from dictionary import _TOKEN, _fold, _phon, _same_plural, is_common

logger = logging.getLogger("DictFlow")

DEFAULT_EXCLUDE_APPS = ("keepass", "bitwarden", "1password")

_URLISH = re.compile(r"@|://|\bwww\.|\w\.(?:com|net|org|br|io|dev|app)\b", re.IGNORECASE)

MIN_SIMILARITY = 0.6        # parecido o bastante (New→Neo 0.67, Triste→Trinity 0.62, Geve→Jev 0.86; bom→ótimo 0.5 não)
MIN_SIMILARITY_PREFIX = 0.35  # com prefixo comum de >= 2 letras
MAX_REPLACES = 3            # mais trocas que isso é reescrita
MAX_CHANGED_FRACTION = 0.4  # mais que isso do trecho mudou: reescrita (só vale para trechos de >= 5 palavras)
MIN_WORDS_FOR_FRACTION = 5


def _tokens(text):
    return _TOKEN.findall(text or "")


def _bad_tokens(*texts):
    """Palavras que fazem parte de URL/e-mail nos textos: nunca viram aprendizado."""
    bad = set()
    for t in texts:
        for chunk in (t or "").split():
            if _URLISH.search(chunk):
                bad.update(_fold(x) for x in _TOKEN.findall(chunk))
    return bad


def _similar(wrong, right):
    fa, fb = _fold(wrong), _fold(right)
    ratio = max(difflib.SequenceMatcher(None, fa, fb).ratio(),
                difflib.SequenceMatcher(None, _phon(wrong), _phon(right)).ratio())
    if ratio >= MIN_SIMILARITY:
        return True
    prefix = 0
    for x, y in zip(fa, fb):
        if x != y:
            break
        prefix += 1
    return prefix >= 2 and ratio >= MIN_SIMILARITY_PREFIX


def _locate(folded, needle):
    """Índice da última ocorrência da sequência `needle` em `folded` (a fala recém-digitada fica no fim), ou None."""
    n = len(needle)
    if not n:
        return None
    for i in range(len(folded) - n, -1, -1):
        if folded[i:i + n] == needle:
            return i
    return None


def find_corrections(baseline, current, dictated, ignored=None):
    """Pares (errado, certo) que o usuário corrigiu dentro do trecho ditado. Lista vazia se for reescrita ou duvidoso.

    baseline: texto do campo logo depois do ditado; current: texto agora; dictated: o que foi ditado.
    """
    B, C, D = _tokens(baseline), _tokens(current), _tokens(dictated)
    if not D or not B or not C:
        return []
    fB, fC = [_fold(t) for t in B], [_fold(t) for t in C]
    start = _locate(fB, [_fold(t) for t in D])
    if start is None:
        return []  # o ditado não está no campo: não dá para saber o que é correção
    end = start + len(D)
    sm = difflib.SequenceMatcher(None, fB, fC, autojunk=False)
    ops = [o for o in sm.get_opcodes()
           if (o[0] == "insert" and start < o[1] < end)  # texto novo antes/depois do trecho não conta
           or (o[0] in ("replace", "delete") and o[2] > start and o[1] < end)]
    if not ops:
        return []
    changed = 0
    for tag, i1, i2, j1, j2 in ops:
        changed += max(0, min(i2, end) - max(i1, start)) if i2 > i1 else (j2 - j1)
    if len(ops) > MAX_REPLACES or (len(D) >= MIN_WORDS_FOR_FRACTION and changed > MAX_CHANGED_FRACTION * len(D)):
        return []  # reescrita: não aprende nada
    skip = {(_fold(x), _fold(y)) for x, y in (ignored or [])}
    bad = _bad_tokens(baseline, current)
    out = []
    for tag, i1, i2, j1, j2 in ops:
        if tag != "replace" or i1 < start or i2 > end or not 1 <= i2 - i1 <= 3:
            continue
        n = i2 - i1
        if j2 - j1 == n:
            cands = [(j1, j2)]
        elif j2 - j1 > n:
            # corrigiu a palavra e seguiu escrevendo: o texto novo cola na borda do trecho. Prova primeiro a ponta final.
            cands = ([(j1, j1 + n)] if i2 == end else []) + ([(j2 - n, j2)] if i1 == start else [])
        else:
            continue
        wrong = " ".join(B[i1:i2])
        for a, b in cands:
            right = " ".join(C[a:b])
            words = fB[i1:i2] + fC[a:b]
            if any(any(ch.isdigit() for ch in w) or w in bad for w in words):
                continue
            if _fold(wrong) == _fold(right) or _same_plural(wrong, right):
                continue
            if len(_fold(wrong).replace(" ", "")) < 2 or not _similar(wrong, right):
                continue
            if (_fold(wrong), _fold(right)) in skip or (wrong, right) in out:
                continue
            out.append((wrong, right))
            break
    return out


# ---------------------------------------------------------------------------------------------------------------
class _Session:
    __slots__ = ("dictated", "app", "hwnd", "pid", "t0", "next_read", "attempts", "baseline", "snapshot",
                 "last_read", "read_input", "committed_input", "done", "bad_reads", "deadline")

    def __init__(self, dictated, app, hwnd, pid, now):
        self.dictated, self.app, self.hwnd, self.pid, self.t0 = dictated, app, hwnd, pid, now
        self.next_read = now + AutoLearner.BASELINE_DELAY
        self.attempts = 0
        self.baseline = None
        self.snapshot = None
        self.last_read = 0.0
        self.read_input = None
        self.committed_input = None
        self.done = set()
        self.bad_reads = 0
        self.deadline = None

    def wipe(self):
        self.dictated = self.baseline = self.snapshot = None


class AutoLearner:
    """Observa o campo depois de cada ditado e aprende correções feitas à mão.

    Tudo injetável para teste: reader (read() -> dict|None), relógio, última digitação, janela e pid em foco.
    step(now) avança a máquina; start() roda step em uma thread. on_dictated/on_user_key só marcam estado (instantâneos).
    """
    BASELINE_DELAY = 0.6
    RETRY_DELAY = 0.4
    OBSERVE_S = 180.0
    BURST_READ_S = 0.5
    IDLE_CONFIRM_S = 1.5
    UNREADABLE_TTL_S = 1800.0
    MAX_BAD_READS = 4

    def __init__(self, reader, dictionary, get_last_input, get_foreground, get_pid, exclude_apps=DEFAULT_EXCLUDE_APPS,
                 on_learned=None, on_confirm_needed=None, clock=time.monotonic, enabled=True):
        self.reader = reader
        self.dictionary = dictionary
        self.get_last_input = get_last_input
        self.get_foreground = get_foreground
        self.get_pid = get_pid
        self.exclude = tuple(str(x).lower() for x in (exclude_apps or ()) if str(x).strip())
        self.on_learned = on_learned
        self.on_confirm_needed = on_confirm_needed
        self.clock = clock
        self.enabled = enabled
        self._pending = None
        self._enter = False
        self._esc = False
        self._sess = None
        self._unreadable = {}
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread = None
        self._lock = threading.Lock()

    # ---- entradas (rápidas) ---------------------------------------------------------------------------------
    def on_dictated(self, text, app, hwnd):
        if not self.enabled or not text:
            return
        with self._lock:
            self._pending = (text, app or "", hwnd or 0)
        self._wake.set()

    def on_user_key(self, vk):
        """Chamado pelo gancho de teclado: só Enter/Esc importam (0x0D/0x1B); resto é só 'houve digitação'."""
        if vk == 0x0D:
            self._enter = True
        elif vk == 0x1B:
            self._esc = True

    # ---- thread ---------------------------------------------------------------------------------------------
    def start(self):
        if self._thread is None:
            self._thread = threading.Thread(target=self._loop, daemon=True, name="autolearn")
            self._thread.start()

    def stop(self):
        self._stop.set()
        self._wake.set()
        close = getattr(self.reader, "close", None)
        if close:
            close()

    def _loop(self):
        while not self._stop.is_set():
            try:
                self.step()
            except Exception as e:  # nunca derruba o ditado
                logger.warning("autolearn: erro interno (%s)", type(e).__name__)
                self._sess = None
            self._wake.wait(0.2 if self._sess else 5.0)
            self._wake.clear()

    # ---- máquina de estados ---------------------------------------------------------------------------------
    def step(self, now=None):
        now = self.clock() if now is None else now
        with self._lock:
            new, self._pending = self._pending, None
        if not self.enabled:  # desligado na tela: descarta a observação sem aprender nada
            if self._sess is not None:
                self._end(self._sess, commit=False)
            self._enter = self._esc = False
            return
        enter, esc, self._enter, self._esc = self._enter, self._esc, False, False
        sess = self._sess
        if new is not None:
            if sess is not None:
                self._end(sess, commit=True)
            sess = self._sess = self._start(new, now)
        if sess is None:
            return
        if esc:
            return self._end(sess, commit=False)
        fg = self.get_foreground()
        if fg and fg != sess.hwnd:
            return self._end(sess, commit=True)  # foco perdido: confirma com o último retrato bom
        if sess.baseline is None:
            if now >= sess.next_read:
                self._do_baseline(sess, now)
            return
        if now >= sess.deadline:
            return self._end(sess, commit=False)
        last_in = self.get_last_input()
        if enter:
            r = self._read(sess)
            if r is None:
                return
            if r is not False:
                sess.snapshot = r
            return self._end(sess, commit=True)  # Enter: campo (talvez) esvaziado; usa o último retrato bom
        if last_in <= sess.committed_input:
            return  # sem digitação nova: nada de leitura
        idle = now - last_in
        if idle >= self.IDLE_CONFIRM_S:
            r = self._read(sess)
            if r is False:  # campo esvaziado
                return self._end(sess, commit=True)
            if r is None:
                return  # leitura falhou: tenta de novo no próximo passo
            sess.snapshot = r
            self._commit(sess, r)
            sess.committed_input = last_in
            sess.read_input = last_in
            sess.last_read = now
        elif last_in > sess.read_input and now - sess.last_read >= self.BURST_READ_S:
            r = self._read(sess)
            sess.last_read, sess.read_input = now, last_in
            if r is False:
                return self._end(sess, commit=True)
            if r is not None:
                sess.snapshot = r

    def _start(self, new, now):
        text, app, hwnd = new
        low = app.lower()
        if any(x in low for x in self.exclude):
            logger.info("autolearn: app excluído (%s)", app)
            return None
        t = self._unreadable.get(low)
        if t is not None and now - t < self.UNREADABLE_TTL_S:
            return None
        return _Session(text, app, hwnd, self.get_pid(hwnd) if hwnd else 0, now)

    def _read(self, sess):
        """Texto do campo (str), False se esvaziou, None se a leitura falhou/duvidosa. Aborta a sessão em senha/pid."""
        try:
            r = self.reader.read()
        except Exception:
            r = None
        if not r or not r.get("ok"):
            sess.bad_reads += 1
            if sess.bad_reads >= self.MAX_BAD_READS:
                self._sess = None
                sess.wipe()
            return None
        if r.get("pw") or (sess.pid and r.get("pid") and r["pid"] != sess.pid):
            self._sess = None
            sess.wipe()
            return None
        sess.bad_reads = 0
        text = r.get("text")
        if not text or not str(text).strip():
            return False
        return str(text)

    def _do_baseline(self, sess, now):
        r = self._read(sess)
        if self._sess is not sess:
            return  # senha, outro processo ou leituras falhando: abortado
        ok = isinstance(r, str) and _locate([_fold(t) for t in _tokens(r)], [_fold(t) for t in _tokens(sess.dictated)]) is not None
        if not ok:
            if sess.attempts < 1:  # Chrome/Electron: a acessibilidade liga na 1ª consulta; tenta de novo
                sess.attempts += 1
                sess.next_read = now + self.RETRY_DELAY
                return
            self._unreadable[sess.app.lower()] = now
            logger.info("autolearn: app não legível (%s); sem aprendizado nele por um tempo", sess.app)
            self._sess = None
            sess.wipe()
            return
        sess.baseline = sess.snapshot = r
        sess.deadline = now + self.OBSERVE_S
        li = self.get_last_input()
        sess.read_input = sess.committed_input = li
        sess.last_read = now

    def _end(self, sess, commit):
        if commit and sess.baseline is not None and sess.snapshot is not None:
            self._commit(sess, sess.snapshot)
        if self._sess is sess:
            self._sess = None
        sess.wipe()

    def _commit(self, sess, current):
        pairs = find_corrections(sess.baseline, current, sess.dictated, ignored=self.dictionary.ignored)
        for wrong, right in pairs:
            key = (_fold(wrong), _fold(right))
            if key in sess.done:
                continue
            sess.done.add(key)
            if self.dictionary.is_ignored(wrong, right):
                continue
            if is_common(wrong):
                if self.on_confirm_needed:
                    self.on_confirm_needed(wrong, right)
                continue
            token = self.dictionary.add_learned(wrong, right)
            if token is None:
                continue
            logger.info("aprendido %s → %s", wrong, right)
            if self.on_learned:
                self.on_learned(wrong, right, token)


# ---------------------------------------------------------------------------------------------------------------
class UIAFieldReader:
    """Lê o campo em foco com um worker PowerShell persistente (UI Automation). Só Windows.

    Inicia sob demanda (a 1ª leitura leva ~1 s; as seguintes ~15 ms), encerra após 10 min ocioso e com o app.
    read() -> {"ok", "pw", "pid", "text", "how", "cls", "ctl"} ou None.
    """
    IDLE_QUIT_S = 600.0
    START_TIMEOUT_S = 15.0
    READ_TIMEOUT_S = 4.0

    def __init__(self, script=None):
        self.script = script or os.path.join(os.path.dirname(os.path.abspath(__file__)), "platform_support", "uia_worker.ps1")
        self._lock = threading.Lock()
        self._proc = None
        self._q = None
        self._last_used = 0.0
        self._reaper = None

    def _exe(self):
        exe = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
        return exe if os.path.exists(exe) else "powershell.exe"

    def _spawn(self):
        self._proc = subprocess.Popen(
            [self._exe(), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", self.script],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            creationflags=0x08000000)  # CREATE_NO_WINDOW: o app roda com pythonw
        q = self._q = queue.Queue()
        out = self._proc.stdout

        def pump():
            for raw in iter(out.readline, b""):
                q.put(raw)
            q.put(None)

        threading.Thread(target=pump, daemon=True).start()
        first = self._q.get(timeout=self.START_TIMEOUT_S)
        if not first or b"ready" not in first:
            raise RuntimeError("worker UIA não ficou pronto")
        self._ask(self.READ_TIMEOUT_S + 6)  # aquecimento: carrega UIA e liga a acessibilidade dos navegadores
        if self._reaper is None or not self._reaper.is_alive():
            self._reaper = threading.Thread(target=self._reap, daemon=True)
            self._reaper.start()

    def _ask(self, timeout):
        self._proc.stdin.write(b"read\n")
        self._proc.stdin.flush()
        line = self._q.get(timeout=timeout)
        if not line:
            raise RuntimeError("worker UIA encerrou")
        return json.loads(line.decode("ascii", "replace"))

    def read(self):
        with self._lock:
            try:
                if self._proc is None or self._proc.poll() is not None:
                    self._spawn()
                r = self._ask(self.READ_TIMEOUT_S)
                self._last_used = time.monotonic()
                return r
            except Exception as e:
                logger.info("autolearn: leitura do campo falhou (%s)", type(e).__name__)
                self._kill()
                return None

    def _kill(self):
        p, self._proc = self._proc, None
        if p is not None:
            try:
                p.stdin.write(b"quit\n")
                p.stdin.flush()
            except Exception:
                pass
            try:
                p.wait(timeout=1.0)
            except Exception:
                p.kill()

    def _reap(self):
        while True:
            time.sleep(30)
            with self._lock:
                if self._proc is None:
                    return
                if time.monotonic() - self._last_used > self.IDLE_QUIT_S:
                    self._kill()
                    return

    def close(self):
        with self._lock:
            self._kill()

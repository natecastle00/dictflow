"""Telas Tkinter do auto spelling: trocas de palavras, formulário e 'Corrigir última fala'.

Paleta simples: creme, branco e preto. Sempre abertas pelo thread do Tk (root.after), como o HistoryWindow.
"""
import json
import os
import tkinter as tk
import tkinter.font as tkfont
from tkinter import filedialog, messagebox, ttk

from dictionary import is_common, row_origin, split_csv, suggest

CREAM, WHITE, INK, MUTED = "#F5EFE0", "#FFFFFF", "#141414", "#6B6558"
BORDER, ZEBRA, SOFT, INK_HOVER = "#DDD5C2", "#FBF8F0", "#EDE5D0", "#2E2E2E"
FONT = "Segoe UI"
DEFAULT_HOTKEY = "ctrl+shift+f9"


# ---- config.json: grava só as chaves pedidas, mantendo o resto ---------------------------------------------------
def write_config_keys(path, updates):
    """Atualiza chaves do config.json sem perder as outras (escrita atômica). Recusa arquivo ilegível."""
    data = {}
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8-sig") as f:
            data = json.load(f)  # ilegível: levanta erro e NÃO sobrescreve
        if not isinstance(data, dict):
            raise ValueError("config.json não é um objeto")
    data.update(updates)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)


# ---- atalho: captura e texto -------------------------------------------------------------------------------------
_KEYSYMS = {"scroll_lock": "scrolllock", "insert": "insert", "pause": "pause"}
_MODIFIER_KEYSYMS = {"control_l", "control_r", "shift_l", "shift_r", "alt_l", "alt_r", "meta_l", "meta_r",
                     "super_l", "super_r", "caps_lock", "num_lock", "win_l", "win_r"}


def hotkey_from_event(keysym, state):
    """Evento do Tk -> texto do atalho ('ctrl+shift+f9'). None enquanto só há modificadores ou a tecla não é aceita.

    state: máscara do Tk no Windows (Shift 0x1, Control 0x4, Alt 0x20000). A validação final é do parser do win.py.
    """
    k = (keysym or "").lower()
    if not k or k in _MODIFIER_KEYSYMS:
        return None
    if k.startswith("f") and k[1:].isdigit() and 1 <= int(k[1:]) <= 24:
        key = k
    elif k in _KEYSYMS:
        key = _KEYSYMS[k]
    elif len(k) == 1 and "a" <= k <= "z":
        key = k
    else:
        return None
    mods = [n for n, bit in (("ctrl", 0x4), ("shift", 0x1), ("alt", 0x20000)) if state & bit]
    return "+".join(mods + [key])


def hotkey_label(text):
    """'ctrl+shift+f9' -> 'Ctrl+Shift+F9'."""
    names = {"scrolllock": "ScrollLock", "insert": "Insert", "pause": "Pause"}
    out = []
    for p in (text or "").split("+"):
        p = p.strip().lower()
        out.append(names.get(p) or (p.upper() if len(p) <= 3 and p[:1] == "f" or len(p) == 1 else p.capitalize()))
    return "+".join(out) if text else "Desligado"


# ---- peças visuais -----------------------------------------------------------------------------------------------
def _style(win):
    st = ttk.Style(win)
    st.theme_use("clam")
    st.configure("Spell.Treeview", background=WHITE, fieldbackground=WHITE, foreground=INK, rowheight=32,
                 borderwidth=0, relief="flat", font=(FONT, 10))
    st.configure("Spell.Treeview.Heading", background=CREAM, foreground=MUTED, relief="flat", borderwidth=0,
                 font=(FONT, 9, "bold"), padding=(8, 6))
    st.map("Spell.Treeview", background=[("selected", SOFT)], foreground=[("selected", INK)])
    st.map("Spell.Treeview.Heading", background=[("active", CREAM)])
    st.configure("Spell.TCheckbutton", background=WHITE, foreground=INK, font=(FONT, 10), focuscolor=WHITE,
                 indicatorbackground=WHITE, indicatorforeground=INK, bordercolor=INK, lightcolor=WHITE,
                 darkcolor=WHITE, padding=(2, 4))
    st.map("Spell.TCheckbutton", background=[("active", WHITE)], indicatorbackground=[("selected", INK)],
           indicatorforeground=[("selected", CREAM)])
    st.configure("Cream.TCheckbutton", background=CREAM, foreground=INK, font=(FONT, 10), focuscolor=CREAM,
                 indicatorbackground=WHITE, indicatorforeground=INK, bordercolor=INK, lightcolor=CREAM,
                 darkcolor=CREAM, padding=(2, 4))
    st.map("Cream.TCheckbutton", background=[("active", CREAM)], indicatorbackground=[("selected", INK)],
           indicatorforeground=[("selected", CREAM)])
    st.configure("Spell.Vertical.TScrollbar", background=BORDER, troughcolor=WHITE, bordercolor=WHITE,
                 arrowcolor=INK, lightcolor=BORDER, darkcolor=BORDER, relief="flat", arrowsize=12)


def _rounded(cv, x1, y1, x2, y2, r, **kw):
    """Retângulo de cantos arredondados no Canvas (polígono suavizado)."""
    r = max(0, min(r, (x2 - x1) // 2, (y2 - y1) // 2))
    pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2,
           x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
    return cv.create_polygon(pts, smooth=True, **kw)


def _bg_of(widget):
    try:
        return widget.cget("bg")
    except tk.TclError:
        return CREAM


class RoundButton(tk.Canvas):
    """Botão de cantos arredondados. Primário: preto cheio. Secundário: branco com moldura preta fina."""

    def __init__(self, parent, text, command, primary=False, radius=11, padx=18, pady=8, size=10):
        self._font = tkfont.Font(family=FONT, size=size, weight="bold" if primary else "normal")
        self.primary, self.radius, self._text, self._command = primary, radius, text, command
        self._state, self._hover = "normal", False
        w = self._font.measure(text) + 2 * padx
        h = self._font.metrics("linespace") + 2 * pady
        super().__init__(parent, width=w, height=h, bg=_bg_of(parent), highlightthickness=0, bd=0, cursor="hand2")
        self.bind("<Enter>", lambda e: self._set_hover(True))
        self.bind("<Leave>", lambda e: self._set_hover(False))
        self.bind("<ButtonRelease-1>", self._release)
        self._draw()

    def _set_hover(self, v):
        self._hover = v
        self._draw()

    def _draw(self):
        self.delete("all")
        off = self._state != "normal"
        if self.primary:
            fill, fg, line = (MUTED if off else (INK_HOVER if self._hover else INK)), CREAM, ""
        else:
            fill, fg, line = (SOFT if self._hover and not off else WHITE), (MUTED if off else INK), (BORDER if off else INK)
        w, h = int(self.cget("width")), int(self.cget("height"))
        _rounded(self, 1, 1, w - 1, h - 1, self.radius, fill=fill, outline=line, width=1 if line else 0)
        self.create_text(w // 2, h // 2, text=self._text, fill=fg, font=self._font)
        self.config(cursor="arrow" if off else "hand2")

    def _release(self, e):
        if self._state == "normal" and 0 <= e.x <= self.winfo_width() and 0 <= e.y <= self.winfo_height():
            self._command()

    def invoke(self):
        if self._state == "normal":
            self._command()

    def configure(self, cnf=None, **kw):
        if cnf is None and not kw:
            return super().configure()
        kw = {**(cnf or {}), **kw}
        redraw = False
        if "state" in kw:
            self._state, redraw = str(kw.pop("state")), True
        if "text" in kw:
            self._text, redraw = kw.pop("text"), True
        if "command" in kw:
            self._command = kw.pop("command")
        if kw:
            super().configure(**kw)
        if redraw:
            self._draw()

    config = configure

    def cget(self, key):
        if key == "state":
            return self._state
        if key == "text":
            return self._text
        return super().cget(key)


class RoundPanel(tk.Canvas):
    """Painel de cantos arredondados com um quadro (.body) dentro. auto=True: a altura segue o conteúdo."""

    def __init__(self, parent, fill=WHITE, radius=18, pad=8, border=None, auto=False):
        super().__init__(parent, bg=_bg_of(parent), highlightthickness=0, bd=0)
        self.fill, self.radius, self.pad, self.border, self.auto = fill, radius, pad, border, auto
        self.body = tk.Frame(self, bg=fill)
        self._win = self.create_window(pad, pad, anchor="nw", window=self.body)
        self.bind("<Configure>", self._layout)
        if auto:
            self.body.bind("<Configure>", lambda e: self.config(height=e.height + 2 * pad))

    def _layout(self, e):
        w, h = e.width, e.height
        self.delete("shape")
        _rounded(self, 1, 1, w - 1, h - 1, self.radius, fill=self.fill, outline=self.border or self.fill,
                 width=1, tags="shape")
        self.tag_lower("shape")
        if self.auto:  # altura natural do conteúdo (o canvas é que acompanha o quadro)
            self.itemconfigure(self._win, width=max(1, w - 2 * self.pad))
        else:
            self.itemconfigure(self._win, width=max(1, w - 2 * self.pad), height=max(1, h - 2 * self.pad))


def _btn(parent, text, command, primary=False):
    return RoundButton(parent, text, command, primary)


def _card(parent, title=None):
    """Cartão branco com borda fina e cantos arredondados. Retorna o quadro interno (.outer = o cartão)."""
    outer = RoundPanel(parent, fill=WHITE, radius=14, pad=8, border=BORDER, auto=True)
    inner = tk.Frame(outer.body, bg=WHITE)
    inner.pack(fill="both", expand=True, padx=10, pady=6)
    if title:
        tk.Label(inner, text=title, bg=WHITE, fg=INK, font=(FONT, 10, "bold")).pack(anchor="w", pady=(0, 8))
    inner.outer = outer
    return inner


def _notice(parent, text, wrap=440):
    """Aviso: cartão branco, borda preta e '!' (sem cor)."""
    box = tk.Frame(parent, bg=WHITE, highlightbackground=INK, highlightthickness=1)
    tk.Label(box, text="!", bg=INK, fg=CREAM, font=(FONT, 10, "bold"), width=2).pack(side="left", fill="y")
    lbl = tk.Label(box, text=text, bg=WHITE, fg=INK, font=(FONT, 10), wraplength=wrap, justify="left")
    lbl.pack(side="left", padx=10, pady=8)
    box.label = lbl
    return box


def _entry(parent, var, **kw):
    return tk.Entry(parent, textvariable=var, bg=WHITE, fg=INK, insertbackground=INK, relief="flat",
                    font=(FONT, 10), highlightthickness=1, highlightbackground=BORDER, highlightcolor=INK, **kw)


def _placeholder(entry, text):
    """Texto cinza sobre o campo enquanto ele está vazio (sem mexer no valor do campo)."""
    var = entry.cget("textvariable")
    lbl = tk.Label(entry, text=text, bg=WHITE, fg=MUTED, font=(FONT, 10), cursor="xterm")
    lbl.bind("<Button-1>", lambda e: entry.focus_set())

    def sync(*_):
        if entry.get():
            lbl.place_forget()
        else:
            lbl.place(x=8, rely=0.5, anchor="w")
    entry.bind("<KeyRelease>", sync, add="+")
    entry.tk.call("trace", "add", "variable", var, "write", entry.register(lambda *a: sync()))
    sync()
    entry.placeholder = lbl
    return lbl


def _center(win, w, h, minsize=None):
    win.update_idletasks()
    x = max(0, (win.winfo_screenwidth() - w) // 2)
    y = max(0, (win.winfo_screenheight() - h) // 3)
    win.geometry(f"{w}x{h}+{x}+{y}")
    if minsize:
        win.minsize(*minsize)


def _present(win, visible, modal_parent=None):
    if not visible:  # testes: cria a janela real sem mostrar
        win.withdraw()
        return
    if modal_parent is not None:
        win.transient(modal_parent)  # antes de mostrar: dono definido já no mapeamento
    win.deiconify()
    win.update_idletasks()
    win.lift()
    win.attributes("-topmost", True)
    win.after(300, lambda: win.winfo_exists() and win.attributes("-topmost", False))
    win.focus_force()
    if modal_parent is not None:
        _make_modal(win, modal_parent)


def _make_modal(win, parent):
    """Trava a janela-mãe só enquanto o formulário está de fato na tela.

    Bug antigo: o formulário podia ficar oculto (withdrawn) segurando o grab; a janela-mãe parava de
    responder a cliques ('não consegui fazer nada'). Agora: grab só com a janela visível, solta ao
    ocultar, e uma conferência reexibe o formulário se ele sumir sem o usuário ter fechado.
    """
    def grab():
        try:
            if win.winfo_exists() and win.winfo_viewable():
                win.grab_set()
        except tk.TclError:
            pass

    def release():
        try:
            if win.winfo_exists() and win.grab_current() == win:
                win.grab_release()
        except tk.TclError:
            pass

    win.bind("<Map>", lambda e: grab() if e.widget is win else None, add="+")
    win.bind("<Unmap>", lambda e: release() if e.widget is win else None, add="+")

    def recheck(left):
        try:
            if not win.winfo_exists():
                return
            if not win.winfo_viewable() and parent.winfo_exists() and parent.winfo_viewable():
                win.deiconify()
                win.lift()
                win.focus_force()
            grab()
        except tk.TclError:
            return
        if left:
            win.after(250, lambda: recheck(left - 1))
    grab()
    win.after(150, lambda: recheck(3))


# ---- formulário --------------------------------------------------------------------------------------------------
class EntryForm:
    """Nova troca / Editar: campos separados por vírgula."""

    def __init__(self, root, row, on_ok, title="Nova troca", visible=True):
        self.on_ok = on_ok
        self.window = w = tk.Toplevel(root)
        w.title(title + " - DictFlow")
        w.configure(bg=CREAM)
        _style(w)
        _center(w, 520, 470, (520, 470))
        self.vars = {k: tk.StringVar(value=v) for k, v in {
            "right": row.get("right", ""),
            "variants": ", ".join(row.get("variants", [])),
            "before": ", ".join(row.get("except_before", [])),
            "after": ", ".join(row.get("except_after", []))}.items()}
        self.enabled = tk.BooleanVar(value=row.get("enabled", True))
        self.row = row
        tk.Label(w, text=title, bg=CREAM, fg=INK, font=(FONT, 17, "bold")).pack(anchor="w", padx=24, pady=(20, 8))
        bar = tk.Frame(w, bg=CREAM)
        bar.pack(side="bottom", fill="x", padx=24, pady=(8, 20))
        _btn(bar, "Salvar", self.ok, True).pack(side="right")
        _btn(bar, "Cancelar", w.destroy).pack(side="right", padx=8)
        for label, key in (("Palavra certa", "right"),
                           ("Quando o ditado escrever (separe por vírgula)", "variants"),
                           ("Não trocar se a palavra de ANTES for", "before"),
                           ("Não trocar se a palavra de DEPOIS for", "after")):
            tk.Label(w, text=label, bg=CREAM, fg=INK, font=(FONT, 10, "bold")).pack(anchor="w", padx=24, pady=(8, 2))
            _entry(w, self.vars[key]).pack(fill="x", padx=24, ipady=5)
            self.vars[key].trace_add("write", lambda *_: self.check())
        ttk.Checkbutton(w, text="Ativa", variable=self.enabled, style="Cream.TCheckbutton").pack(
            anchor="w", padx=24, pady=(10, 0))
        self.warn = _notice(w, "", wrap=420)
        w.bind("<Escape>", lambda e: w.destroy())
        self.check()
        _present(w, visible, root)

    def values(self):
        return {**self.row, "right": self.vars["right"].get().strip(), "variants": split_csv(self.vars["variants"].get()),
                "except_before": split_csv(self.vars["before"].get()),
                "except_after": split_csv(self.vars["after"].get()), "enabled": self.enabled.get(),
                "legacy": False}

    def common_without_exceptions(self):
        v = self.values()
        common = [x for x in v["variants"] if is_common(x)]
        return common if common and not (v["except_before"] or v["except_after"]) else []

    def check(self):
        c = self.common_without_exceptions()
        if c:
            self.warn.label.config(text=f"‘{', '.join(c)}’ é uma palavra comum. Preencha ‘Não trocar quando…’ "
                                        "para não trocar sem querer.")
            self.warn.pack(fill="x", padx=24, pady=(12, 0))
        else:
            self.warn.pack_forget()

    def ok(self):
        v = self.values()
        if not v["right"] or not v["variants"]:
            messagebox.showwarning("Auto spelling", "Preencha a palavra certa e ao menos uma palavra para trocar.",
                                   parent=self.window)
            return
        if self.common_without_exceptions() and not messagebox.askyesno(
                "Auto spelling", "É uma palavra comum e não há exceções. Salvar mesmo assim?", parent=self.window):
            return
        self.window.destroy()
        self.on_ok(v)


# ---- captura do atalho -------------------------------------------------------------------------------------------
class HotkeyDialog:
    """'Aperte a nova combinação': captura, valida (parser), checa se outro programa usa e grava."""

    def __init__(self, root, settings, on_done=None, visible=True):
        self.settings, self.on_done = settings, on_done
        self.candidate = None
        self.window = w = tk.Toplevel(root)
        w.title("Mudar atalho - DictFlow")
        w.configure(bg=CREAM)
        _center(w, 440, 280, (440, 280))
        tk.Label(w, text="Aperte a nova combinação", bg=CREAM, fg=INK, font=(FONT, 14, "bold")).pack(
            anchor="w", padx=24, pady=(20, 4))
        tk.Label(w, text="Use Ctrl, Shift ou Alt com uma tecla F1–F24, letra, ScrollLock, Insert ou Pause.",
                 bg=CREAM, fg=MUTED, font=(FONT, 9), wraplength=390, justify="left").pack(anchor="w", padx=24)
        self.shown = tk.Label(w, text="…", bg=WHITE, fg=INK, font=(FONT, 16, "bold"), highlightthickness=1,
                              highlightbackground=INK, pady=14)
        self.shown.pack(fill="x", padx=24, pady=14)
        self.msg = tk.Label(w, text="", bg=CREAM, fg=INK, font=(FONT, 10), wraplength=390, justify="left")
        self.msg.pack(anchor="w", padx=24)
        bar = tk.Frame(w, bg=CREAM)
        bar.pack(side="bottom", fill="x", padx=24, pady=(8, 18))
        self.use = _btn(bar, "Usar", self.accept, True)
        self.use.pack(side="right")
        self.use.config(state="disabled")
        _btn(bar, "Cancelar", self.close).pack(side="right", padx=8)
        w.bind("<Key>", self.on_key)
        w.bind("<Escape>", lambda e: self.close())
        w.protocol("WM_DELETE_WINDOW", self.close)
        self.settings.suspend_hotkey()  # senão o gancho engole a combinação (e abre a correção) antes do Tk ver
        _present(w, visible, root)
        w.focus_set()

    def on_key(self, e):
        text = hotkey_from_event(e.keysym, e.state)
        if e.keysym.lower() == "escape":
            return
        if text is None:
            if e.keysym.lower() not in _MODIFIER_KEYSYMS:
                self.set_candidate(None, "Essa tecla não serve. Tente F1–F24, uma letra com Ctrl, ScrollLock, Insert ou Pause.")
            return "break"
        self.set_candidate(text)
        return "break"

    def set_candidate(self, text, msg=""):
        self.candidate = None
        if text:
            self.shown.config(text=hotkey_label(text))
            status = self.settings.check_hotkey(text)
            if status == "invalid":
                msg = "Essa combinação não é aceita (Win, F8 e Alt+letra ficam de fora)."
            elif status == "busy":
                msg = "Esse atalho já é usado por outro programa. Escolha outro."
            else:
                self.candidate, msg = text, "Livre. Clique em Usar."
        self.msg.config(text=msg)
        self.use.config(state="normal" if self.candidate else "disabled")

    def accept(self):
        if self.candidate and self.settings.set_hotkey(self.candidate):
            done = self.on_done
            self.close(restore=False)
            if done:
                done()

    def close(self, restore=True):
        if restore:
            self.settings.resume_hotkey()
        if self.window.winfo_exists():
            self.window.destroy()


# ---- importar -----------------------------------------------------------------------------------------------------
_ARROWS = ("->", "→", "=>", ";", "\t")


def parse_import(text):
    """Texto -> (linhas novas, ignoradas). Cada linha: 'errado -> certo' (errado pode ter várias, separadas por vírgula).

    Linhas vazias ou com # são puladas. Troca cuja palavra errada é comum fica de fora (trocaria sem querer).
    """
    rows, skipped = [], 0
    for line in (text or "").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        for a in _ARROWS:
            if a in line:
                left, right = line.split(a, 1)
                break
        else:
            skipped += 1
            continue
        variants, right = split_csv(left), right.strip()[:60]
        if not variants or not right or any(is_common(v) for v in variants):
            skipped += 1
            continue
        rows.append({"right": right, "variants": variants, "except_before": [], "except_after": [],
                     "enabled": True, "legacy": False, "extra": {}})
    return rows, skipped


# ---- tela principal ----------------------------------------------------------------------------------------------
class SpellingWindow:
    TABS = (("all", "Todas"), ("auto", "Aprendidas"), ("manual", "Manuais"))
    SORTS = (("az", "A–Z"), ("recent", "Recentes"))
    AUTO_MARK = "✦"

    def __init__(self, root, dictionary, on_saved=None, settings=None):
        self.root, self.dictionary, self.on_saved, self.settings = root, dictionary, on_saved, settings
        self.window = None
        self.rows = []
        self.tab, self.sort = "all", "az"
        self.sel = None
        self.shown = []
        self.row_ui = {}

    def show(self, visible=True):
        if self.window is not None and self.window.winfo_exists():
            self.window.deiconify()  # minimizada/oculta: volta para a tela
            self.window.lift()
            self.window.focus_force()
            return
        self.dictionary.load()  # pega edições feitas à mão no arquivo
        self._load_rows()
        self.tab, self.sel = "all", None
        self.window = w = tk.Toplevel(self.root)
        w.title("Dicionário - DictFlow")
        w.configure(bg=CREAM)
        _style(w)
        _center(w, 940, 720, (760, 560))
        panel = RoundPanel(w, fill=WHITE, radius=22, pad=10)
        panel.pack(fill="both", expand=True, padx=18, pady=18)
        body = tk.Frame(panel.body, bg=WHITE)
        body.pack(fill="both", expand=True, padx=34, pady=(24, 14))

        head = tk.Frame(body, bg=WHITE)
        head.pack(fill="x")
        tk.Label(head, text="Dicionário", bg=WHITE, fg=INK, font=(FONT, 24, "bold")).pack(side="left")
        _btn(head, "Adicionar", self.add, True).pack(side="right")
        _btn(head, "Importar", self.import_file, True).pack(side="right", padx=(0, 10))

        self._tabs_row(body)
        self.intro_box = self._intro(body)
        if self.settings is not None:
            self._settings_row(body)

        bottom = tk.Frame(body, bg=WHITE)  # antes da lista: não some quando a janela fica baixa
        bottom.pack(side="bottom", fill="x")
        self._test_strip(bottom)
        self.default_status = "Salvo sozinho. Já vale no próximo ditado."
        self.status = tk.Label(bottom, text=self.default_status, bg=WHITE, fg=MUTED, font=(FONT, 9))
        self.status.pack(anchor="w", pady=(6, 0))

        self._list(body)
        w.bind("<Escape>", lambda e: w.destroy())
        w.bind("<Delete>", lambda e: self.delete() if not isinstance(w.focus_get(), (tk.Entry, tk.Text)) else None)
        w.bind("<MouseWheel>", self._wheel, add="+")
        self.refresh()
        _present(w, visible)

    # -- cabeçalho: abas, busca, ordem
    def _tabs_row(self, body):
        row = tk.Frame(body, bg=WHITE)
        row.pack(fill="x", pady=(22, 0))
        self.tab_ui = {}
        for key, text in self.TABS:
            cell = tk.Frame(row, bg=WHITE, cursor="hand2")
            cell.pack(side="left", padx=(0, 26))
            lbl = tk.Label(cell, text=text, bg=WHITE, fg=INK, font=(FONT, 11), cursor="hand2")
            lbl.pack(pady=(0, 6))
            bar = tk.Frame(cell, bg=WHITE, height=2)
            bar.pack(fill="x")
            for wdg in (cell, lbl, bar):
                wdg.bind("<Button-1>", lambda e, k=key: self.set_tab(k))
            self.tab_ui[key] = (lbl, bar)
        right = tk.Frame(row, bg=WHITE)
        right.pack(side="right", pady=(0, 6))
        self.sort_btn = tk.Label(right, text="", bg=WHITE, fg=INK, font=(FONT, 10), cursor="hand2")
        self.sort_btn.pack(side="right", padx=(12, 0))
        self.sort_btn.bind("<Button-1>", lambda e: self.cycle_sort())
        self.search_var = tk.StringVar()
        search = _entry(right, self.search_var, width=22)
        search.pack(side="right", ipady=4)
        _placeholder(search, "Buscar")
        self.search_var.trace_add("write", lambda *_: self.refresh())
        tk.Frame(body, bg=BORDER, height=1).pack(fill="x")

    def set_tab(self, key):
        self.tab = key
        self.refresh()

    def cycle_sort(self):
        keys = [k for k, _ in self.SORTS]
        self.sort = keys[(keys.index(self.sort) + 1) % len(keys)]
        self.refresh()

    # -- cartão de explicação (com X)
    def _intro(self, body):
        card = RoundPanel(body, fill=CREAM, radius=16, pad=6, auto=True)
        card.pack(fill="x", pady=(16, 0))
        inner = tk.Frame(card.body, bg=CREAM)
        inner.pack(fill="x", padx=16, pady=10)
        tk.Label(inner, text="Corrija uma vez e o DictFlow aprende.", bg=CREAM, fg=INK,
                 font=(FONT, 14, "bold")).pack(anchor="w")
        tk.Label(inner, text="Corrija uma palavra digitando, ou adicione aqui, e nomes e termos que o ditado "
                             f"erra passam a sair certos. As aprendidas sozinhas ficam marcadas com {self.AUTO_MARK}.",
                 bg=CREAM, fg=MUTED, font=(FONT, 10), wraplength=700, justify="left").pack(anchor="w", pady=(4, 0))
        close = tk.Label(card.body, text="✕", bg=CREAM, fg=INK, font=(FONT, 11), cursor="hand2")
        close.place(relx=1.0, x=-14, y=8, anchor="ne")
        close.bind("<Button-1>", lambda e: self.close_intro())
        return card

    def close_intro(self):
        self.intro_box.pack_forget()

    # -- aprendizado automático e atalho
    def _settings_row(self, body):
        row = tk.Frame(body, bg=WHITE)
        row.pack(fill="x", pady=(12, 0))
        self.learn_var = tk.BooleanVar(value=bool(self.settings.get_auto_learn()))
        self.learn_check = ttk.Checkbutton(row, text="Aprender sozinho quando eu corrigir digitando",
                                           variable=self.learn_var, style="Spell.TCheckbutton",
                                           command=self.toggle_learn)
        self.learn_check.pack(side="left")
        self.learn_note = tk.Label(row, text="", bg=WHITE, fg=MUTED, font=(FONT, 9))
        self.learn_note.pack(side="left", padx=8)
        self.hotkey_note = tk.Label(body, text="", bg=WHITE, fg=INK, font=(FONT, 9))
        if getattr(self.settings, "supports_hotkey", False):
            _btn(row, "Padrão", self.reset_hotkey).pack(side="right")
            _btn(row, "Mudar", self.change_hotkey).pack(side="right", padx=8)
            self.hotkey_chip = tk.Label(row, text="", bg=WHITE, fg=INK, font=(FONT, 10, "bold"), padx=10, pady=3,
                                        highlightthickness=1, highlightbackground=INK)
            self.hotkey_chip.pack(side="right")
            tk.Label(row, text="Atalho para corrigir a última fala:", bg=WHITE, fg=INK, font=(FONT, 10)).pack(
                side="right", padx=(0, 8))
            self.hotkey_note.pack(anchor="w")
            self.refresh_hotkey()

    def toggle_learn(self):
        try:
            self.settings.set_auto_learn(self.learn_var.get())
            self.learn_note.config(text="Ligado." if self.learn_var.get() else "Desligado.")
        except Exception:
            self.learn_var.set(not self.learn_var.get())
            self.learn_note.config(text="Não consegui salvar a configuração.")

    def refresh_hotkey(self):
        self.hotkey_chip.config(text=hotkey_label(self.settings.get_hotkey()))

    def change_hotkey(self):
        HotkeyDialog(self.window, self.settings, on_done=self.refresh_hotkey)

    def reset_hotkey(self):
        status = self.settings.check_hotkey(DEFAULT_HOTKEY)
        if self.settings.set_hotkey(DEFAULT_HOTKEY):
            self.hotkey_note.config(text="Esse atalho já é usado por outro programa. Escolha outro com ‘Mudar’."
                                    if status == "busy" else "")
        self.refresh_hotkey()

    # -- lista: uma linha por palavra, separadores finos
    def _list(self, body):
        self.list_panel = RoundPanel(body, fill=WHITE, radius=14, pad=6, border=BORDER)
        self.list_panel.pack(fill="both", expand=True, pady=(14, 0))
        pb = self.list_panel.body
        self.sb = ttk.Scrollbar(pb, orient="vertical", style="Spell.Vertical.TScrollbar")
        self.cv = tk.Canvas(pb, bg=WHITE, highlightthickness=0, bd=0)
        self.cv.configure(yscrollcommand=self._on_scroll)
        self.sb.configure(command=self.cv.yview)
        self.cv.pack(side="left", fill="both", expand=True)
        self.inner = tk.Frame(self.cv, bg=WHITE)
        self.cv.create_window((0, 0), window=self.inner, anchor="nw", tags="inner")
        self.cv.bind("<Configure>", lambda e: self.cv.itemconfigure("inner", width=e.width))
        self.inner.bind("<Configure>", lambda e: self.cv.configure(scrollregion=self.cv.bbox("all")))
        self.empty = tk.Label(pb, text="", bg=WHITE, fg=MUTED, font=(FONT, 10), justify="center", wraplength=460)

    def _on_scroll(self, a, b):
        self.sb.set(a, b)
        if float(a) <= 0 and float(b) >= 1:
            self.sb.pack_forget()
        elif not self.sb.winfo_ismapped():
            self.sb.pack(side="right", fill="y", before=self.cv)

    def _wheel(self, e):
        if str(e.widget).startswith(str(self.list_panel)) and self.sb.winfo_ismapped():
            self.cv.yview_scroll(-1 if e.delta > 0 else 1, "units")

    def _build_row(self, i, r, last):
        row = tk.Frame(self.inner, bg=WHITE, cursor="hand2")
        line = tk.Frame(row, bg=WHITE)
        line.pack(fill="x", padx=22, pady=12)
        name = tk.Label(line, text=r["right"], bg=WHITE, fg=INK if r["enabled"] else MUTED, font=(FONT, 11))
        name.pack(side="left")
        parts = [name]
        if row_origin(r) == "auto":
            mark = tk.Label(line, text=self.AUTO_MARK, bg=WHITE, fg=INK, font=(FONT, 10))
            mark.pack(side="left", padx=(8, 0))
            parts.append(mark)
        actions = tk.Frame(line, bg=WHITE)
        for text, cmd in (("Excluir", self.delete), ("Editar", self.edit)):
            link = tk.Label(actions, text=text, bg=WHITE, fg=INK, font=(FONT, 10, "underline"), cursor="hand2")
            link.pack(side="right", padx=(14, 0))
            link.bind("<Button-1>", lambda e, c=cmd: c())
        detail = ", ".join(r["variants"])
        detail = ("" if not detail else ("← " + (detail if len(detail) <= 56 else detail[:55] + "…")))
        if not r["enabled"]:
            detail = ("desativada  " + detail).strip()
        dl = tk.Label(line, text=detail, bg=WHITE, fg=MUTED, font=(FONT, 9))
        dl.pack(side="right")
        parts.append(dl)
        sep = tk.Frame(self.inner, bg=BORDER if not last else WHITE, height=1)
        row.pack(fill="x")
        sep.pack(fill="x")
        for wdg in (row, line, *parts):
            wdg.bind("<Button-1>", lambda e, k=i: self.select(k))
            wdg.bind("<Double-1>", lambda e, k=i: (self.select(k), self.edit()))
        self.row_ui[i] = {"row": row, "line": line, "parts": parts + [actions], "actions": actions, "detail": dl, "sep": sep}

    def select(self, i):
        self.sel = i if i in self.row_ui else None
        for k, ui in self.row_ui.items():
            on = k == self.sel
            bg = SOFT if on else WHITE
            for wdg in (ui["row"], ui["line"], *ui["parts"]):
                wdg.config(bg=bg)
            for child in ui["actions"].winfo_children():
                child.config(bg=bg)
            if on:
                ui["actions"].pack(side="right", padx=(0, 14), before=ui["detail"])
            else:
                ui["actions"].pack_forget()

    # tabela ---------------------------------------------------------------
    def _load_rows(self):
        """Retrato do dicionário vivo. Cada linha ganha um _uid para a tela saber o que o usuário mudou."""
        self.rows = self.dictionary.get_rows()
        self.snapshot = {}
        for i, r in enumerate(self.rows):
            r["_uid"] = i
            self.snapshot[i] = {k: (list(v) if isinstance(v, list) else v) for k, v in r.items()}

    def diff(self):
        """(adicionadas, editadas, removidas) em relação ao retrato: só isso é aplicado ao salvar."""
        fields = ("right", "variants", "except_before", "except_after", "enabled")
        added = [r for r in self.rows if "_uid" not in r]
        kept = {r["_uid"]: r for r in self.rows if "_uid" in r}
        edited = [(self.snapshot[u], r) for u, r in kept.items()
                  if any(r.get(f) != self.snapshot[u].get(f) for f in fields)]
        removed = [o for u, o in self.snapshot.items() if u not in kept]
        return added, edited, removed

    @staticmethod
    def _exc_text(r):
        exc = []
        if r["except_before"]:
            exc.append("antes: " + ", ".join(r["except_before"]))
        if r["except_after"]:
            exc.append("depois: " + ", ".join(r["except_after"]))
        return " | ".join(exc)

    def visible_indices(self, query=None, tab=None, sort=None):
        """Índices (em self.rows) mostrados: filtra pela aba e pela busca, na ordem escolhida."""
        q = (self.search_var.get() if query is None else query).strip().lower()
        tab, sort = tab or self.tab, sort or self.sort
        out = []
        for i, r in enumerate(self.rows):
            if tab != "all" and row_origin(r) != tab:
                continue
            if q and q not in " ".join([r["right"], *r["variants"], self._exc_text(r)]).lower():
                continue
            out.append(i)
        if sort == "az":
            out.sort(key=lambda i: (self.rows[i]["right"].casefold(), i))
        else:
            out.reverse()  # mais recentes primeiro (novas entradas ficam no fim do arquivo)
        return out

    def refresh(self):
        keep = self.sel
        for ui in self.row_ui.values():
            ui["row"].destroy()
            ui["sep"].destroy()
        self.row_ui = {}
        self.shown = self.visible_indices()
        for n, i in enumerate(self.shown):
            self._build_row(i, self.rows[i], n == len(self.shown) - 1)
        for key, (lbl, bar) in self.tab_ui.items():
            lbl.config(font=(FONT, 11, "bold") if key == self.tab else (FONT, 11), fg=INK if key == self.tab else MUTED)
            bar.config(bg=INK if key == self.tab else WHITE)
        self.sort_btn.config(text=f"{dict(self.SORTS)[self.sort]} ⇅")
        self.select(keep if keep in self.shown else None)
        if self.shown:
            self.empty.place_forget()
        else:
            q = self.search_var.get().strip()
            if q and self.rows:
                msg = f"Nada encontrado para ‘{q}’."
            elif self.tab == "auto":
                msg = "Nada aprendido sozinho ainda. Corrija uma palavra digitando e ela aparece aqui."
            elif self.tab == "manual" and self.rows:
                msg = "Nenhuma troca manual."
            else:
                msg = "Nenhuma troca ainda. Clique em ‘Adicionar’ ou corrija uma palavra digitando."
            self.empty.config(text=msg)
            self.empty.place(relx=0.5, rely=0.5, anchor="center")
        self.update_test()

    def selected(self):
        return self.sel

    # ações (todas gravam na hora) ----------------------------------------------
    def _open_form(self, row, on_ok, title):
        """Um formulário por vez: se já há um aberto, traz ele para frente em vez de empilhar outro."""
        f = getattr(self, "form", None)
        if f is not None and f.window.winfo_exists():
            f.window.deiconify()
            f.window.lift()
            f.window.focus_force()
            return f
        self.form = EntryForm(self.window, row, on_ok, title)
        return self.form

    def add(self):
        self._open_form({}, lambda v: (self.rows.append(v), self.save()), "Nova troca")

    def edit(self):
        i = self.selected()
        if i is None:
            return
        row = self.rows[i]
        uid = row.get("_uid")

        def done(v):
            # linha achada pelo _uid, não pela posição: a lista pode ter sido recarregada com o formulário aberto
            k = next((n for n, r in enumerate(self.rows) if uid is not None and r.get("_uid") == uid), None)
            if k is None:
                self.rows.append(v)
            else:
                self.rows[k] = v
            self.save()
        self._open_form(row, done, "Editar troca")

    def delete(self):
        i = self.selected()
        if i is not None:
            del self.rows[i]
            self.sel = None
            self.save()

    def import_file(self, path=None):
        path = path or filedialog.askopenfilename(
            parent=self.window, title="Importar trocas", filetypes=[("Texto", "*.txt *.csv"), ("Todos", "*.*")])
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8-sig") as f:
                rows, skipped = parse_import(f.read())
        except (OSError, UnicodeDecodeError):
            self._say("Não consegui ler esse arquivo.")
            return
        self.rows.extend(rows)
        self.save(f"Importadas {len(rows)} trocas" + (f" ({skipped} linhas ignoradas)." if skipped else "."))

    def _say(self, text):
        self.status.config(text=text, fg=INK)
        self.status.after(5000, lambda: self.status.winfo_exists() and self.status.config(
            text=self.default_status, fg=MUTED))

    def save(self, message="Salvo. Já vale no próximo ditado."):
        """Grava no arquivo e deixa o dicionário vivo do app já com as trocas."""
        added, edited, removed = self.diff()
        self.dictionary.apply_changes(added, edited, removed)  # sobre o estado atual: não apaga o que a voz aprendeu
        self.sel = None
        self._load_rows()
        self.refresh()
        self._say(message)
        if self.on_saved:
            self.on_saved()

    # testar uma frase --------------------------------------------------------------
    def _test_strip(self, parent):
        self.test_var, self.after_var = tk.StringVar(), tk.StringVar()
        e = _entry(parent, self.test_var)
        e.pack(fill="x", ipady=6, pady=(12, 0))
        _placeholder(e, "Testar uma frase…")
        self.result = tk.Text(parent, height=3, bg=WHITE, fg=INK, relief="flat", font=(FONT, 10), wrap="word",
                              highlightthickness=0, padx=0, pady=0, cursor="arrow", takefocus=0)
        self.result.pack(fill="x", pady=(8, 0))
        self.result.tag_configure("muted", foreground=MUTED)
        self.result.tag_configure("hit", font=(FONT, 10, "bold"), background=SOFT)
        self.test_var.trace_add("write", lambda *_: self.update_test())

    def update_test(self):
        # simula com as linhas da tela (mesmo as ainda não salvas), sem gravar nada
        from dictionary import Dictionary
        sim = Dictionary.__new__(Dictionary)
        sim.fuzzy, sim.threshold = self.dictionary.fuzzy, self.dictionary.threshold
        sim.lock, sim.terms, sim.rows = self.dictionary.lock, list(self.dictionary.terms), self._sim_rows()
        sim._refresh = lambda: None  # simulação não lê nem grava arquivo
        text = self.test_var.get()
        out, changes = sim.test(text)
        self.after_var.set(out + (f"   ({len(changes)} troca{'s' if len(changes) != 1 else ''})" if changes else ""))
        self._show_result(text, out, changes)

    def _show_result(self, text, out, changes):
        t = self.result
        t.config(state="normal")
        t.delete("1.0", "end")
        if text.strip():
            t.insert("end", "Antes:   ", "muted")
            self._insert_marked(t, text, [a for a, _ in changes])
            t.insert("end", "\nDepois:  ", "muted")
            self._insert_marked(t, out, [b for _, b in changes])
            t.insert("end", "\n" + ("Trocou: " + ", ".join(f"{a} → {b}" for a, b in changes) if changes
                                    else "Nenhuma troca nesta frase."), "muted")
        t.config(state="disabled")

    @staticmethod
    def _insert_marked(t, text, words):
        """Insere o texto deixando as palavras trocadas em negrito (na ordem em que aparecem)."""
        pos, low = 0, text.lower()
        for w in words:
            i = low.find(str(w).lower(), pos)
            if i < 0 or not w:
                continue
            t.insert("end", text[pos:i])
            t.insert("end", text[i:i + len(w)], "hit")
            pos = i + len(w)
        t.insert("end", text[pos:])

    def _sim_rows(self):
        return [{**r, "variants": list(r["variants"])} for r in self.rows]


# ---- corrigir última fala ----------------------------------------------------------------------------------------
class CorrectionWindow:
    """'Corrigir última fala': edita o texto e propõe aprender as trocas."""

    def __init__(self, root, dictionary, get_text, on_saved=None):
        self.root, self.dictionary, self.get_text, self.on_saved = root, dictionary, get_text, on_saved
        self.window = None
        self.original = ""
        self.pending = []
        self.total = 0

    def show(self, visible=True):
        if self.window is not None and self.window.winfo_exists():
            self.window.destroy()
        self.original = (self.get_text() or "").strip()
        self.pending = []
        self.window = w = tk.Toplevel(self.root)
        w.title("Corrigir última fala - DictFlow")
        w.configure(bg=CREAM)
        _style(w)
        _center(w, 620, 420, (520, 380))
        w.bind("<Escape>", lambda e: w.destroy())
        tk.Label(w, text="Corrigir a última fala", bg=CREAM, fg=INK, font=(FONT, 17, "bold")).pack(
            anchor="w", padx=24, pady=(20, 0))
        tk.Label(w, text="Edite o texto como saiu; o DictFlow aprende a diferença.", bg=CREAM, fg=MUTED,
                 font=(FONT, 10)).pack(anchor="w", padx=24, pady=(2, 10))
        self.lower = tk.Frame(w, bg=CREAM)
        self.lower.pack(side="bottom", fill="x", padx=24, pady=(10, 20))
        if not self.original:
            tk.Label(w, text="Ainda não há fala para corrigir.", bg=CREAM, fg=INK, font=(FONT, 11)).pack(
                padx=24, pady=20, anchor="w")
            _btn(self.lower, "Fechar", w.destroy).pack(side="right")
        else:
            self._editor()
        _present(w, visible)

    def _clear(self):
        for c in self.lower.winfo_children():
            c.destroy()

    def _editor(self):
        self._clear()
        box = tk.Frame(self.window, bg=WHITE, highlightbackground=BORDER, highlightthickness=1)
        box.pack(fill="both", expand=True, padx=24)
        self.text = tk.Text(box, bg=WHITE, fg=INK, insertbackground=INK, wrap="word", height=6,
                            font=(FONT, 11), padx=12, pady=10, relief="flat", highlightthickness=0,
                            selectbackground=SOFT, selectforeground=INK)
        self.text.pack(fill="both", expand=True)
        self.text.insert("1.0", self.original)
        self.text.bind("<Return>", lambda e: (self.confirm(), "break")[1])
        self.text.bind("<Shift-Return>", lambda e: (self.text.insert("insert", "\n"), "break")[1])
        tk.Label(self.lower, text="Enter confirma · Shift+Enter quebra linha · Esc cancela", bg=CREAM, fg=MUTED,
                 font=(FONT, 9)).pack(side="left")
        _btn(self.lower, "Confirmar", self.confirm, True).pack(side="right")
        _btn(self.lower, "Cancelar", self.window.destroy).pack(side="right", padx=8)
        self.text.focus_set()

    def confirm(self):
        edited = self.text.get("1.0", "end").strip()
        self.pending = suggest(self.original, edited, self.dictionary.ignored)
        self.total = len(self.pending)
        self.text.config(state="disabled")
        self._next()

    def _next(self):
        if not self.pending:
            if self.window.winfo_exists():
                self.window.destroy()
            return
        wrong, right = self.pending[0]
        self._clear()
        done = self.total - len(self.pending) + 1
        card = _card(self.lower, "Sugestões" + (f"  ({done} de {self.total})" if self.total > 1 else ""))
        card.outer.pack(fill="x")
        tk.Label(card, text=f"‘{wrong}’  →  ‘{right}’", bg=WHITE, fg=INK, font=(FONT, 13, "bold"),
                 wraplength=520, justify="left").pack(anchor="w")
        if is_common(wrong):
            _notice(card, f"‘{wrong}’ é uma palavra comum. Ao salvar, você define quando não trocar.",
                    wrap=480).pack(fill="x", pady=(8, 0))
        bar = tk.Frame(card, bg=WHITE)
        bar.pack(fill="x", pady=(12, 0))
        self.save_btn = _btn(bar, "Salvar", self.save, True)
        self.save_btn.pack(side="left")
        _btn(bar, "Não", self.skip).pack(side="left", padx=8)
        _btn(bar, "Nunca sugerir", self.never).pack(side="left")

    def _pop(self):
        self.pending.pop(0)
        self._next()

    def skip(self):
        self._pop()

    def never(self):
        wrong, right = self.pending[0]
        self.dictionary.ignore_suggestion(wrong, right)
        self._pop()

    def save(self):
        wrong, right = self.pending[0]
        if is_common(wrong):
            def done(v):
                for var in v["variants"]:
                    self.dictionary.add_variant(v["right"], var, v["except_before"], v["except_after"])
                if self.dictionary.is_disabled(v["right"]):
                    messagebox.showwarning("Auto spelling", f"A troca de ‘{v['right']}’ está desativada. "
                                           "Reative-a na tela Auto spelling.", parent=self.window)
                else:
                    self._saved()
                self._pop()
            EntryForm(self.window, {"right": right, "variants": [wrong]}, done, "Quando não trocar")
            return
        if self.dictionary.add_variant(right, wrong) is None and self.dictionary.is_disabled(right):
            messagebox.showwarning("Auto spelling", f"A troca de ‘{right}’ está desativada. Reative-a na tela "
                                   "Auto spelling para acrescentar palavras.", parent=self.window)
        else:
            self._saved()
        self._pop()

    def _saved(self):
        if self.on_saved:
            self.on_saved()

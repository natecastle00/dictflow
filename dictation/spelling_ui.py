"""Telas Tkinter do auto spelling: trocas de palavras, formulário e 'Corrigir última fala'.

Paleta simples: creme, branco e preto. Sempre abertas pelo thread do Tk (root.after), como o HistoryWindow.
"""
import json
import os
import tkinter as tk
from tkinter import messagebox, ttk

from dictionary import is_common, split_csv, suggest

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
    st.configure("Spell.Vertical.TScrollbar", background=BORDER, troughcolor=WHITE, bordercolor=WHITE,
                 arrowcolor=INK, lightcolor=BORDER, darkcolor=BORDER, relief="flat", arrowsize=12)


def _btn(parent, text, command, primary=False):
    """Botão plano. O secundário ganha moldura preta de 1 px (quadro externo); o primário é preto cheio."""
    base, hover = (INK, INK_HOVER) if primary else (WHITE, SOFT)
    holder = parent if primary else tk.Frame(parent, bg=INK, padx=1, pady=1)
    b = tk.Button(holder, text=text, command=command, font=(FONT, 10, "bold" if primary else "normal"),
                  bg=base, fg=CREAM if primary else INK, relief="flat", bd=0, padx=16, pady=8, cursor="hand2",
                  activebackground=hover, activeforeground=CREAM if primary else INK, highlightthickness=0)
    b.bind("<Enter>", lambda e: b.config(bg=hover))
    b.bind("<Leave>", lambda e: b.config(bg=base))
    if primary:
        return b
    b.pack()
    return holder


def _card(parent, title=None):
    """Cartão branco com borda fina. Retorna o quadro interno."""
    outer = tk.Frame(parent, bg=WHITE, highlightbackground=BORDER, highlightthickness=1)
    inner = tk.Frame(outer, bg=WHITE)
    inner.pack(fill="both", expand=True, padx=16, pady=12)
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
    win.lift()
    win.attributes("-topmost", True)
    win.after(300, lambda: win.attributes("-topmost", False))
    win.focus_force()
    if modal_parent is not None:
        win.transient(modal_parent)
        try:
            win.grab_set()
        except tk.TclError:
            pass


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
        ttk.Checkbutton(w, text="Ativa", variable=self.enabled, style="Spell.TCheckbutton").pack(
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


# ---- tela principal ----------------------------------------------------------------------------------------------
class SpellingWindow:
    def __init__(self, root, dictionary, on_saved=None, settings=None):
        self.root, self.dictionary, self.on_saved, self.settings = root, dictionary, on_saved, settings
        self.window = None
        self.rows = []

    def show(self, visible=True):
        if self.window is not None and self.window.winfo_exists():
            self.window.lift()
            self.window.focus_force()
            return
        self.dictionary.load()  # pega edições feitas à mão no arquivo
        self._load_rows()
        self.window = w = tk.Toplevel(self.root)
        w.title("Auto spelling - DictFlow")
        w.configure(bg=CREAM)
        _style(w)
        _center(w, 860, 640, (720, 520))
        pad = {"padx": 24}

        tk.Label(w, text="Trocas automáticas de palavras", font=(FONT, 17, "bold"), bg=CREAM, fg=INK).pack(
            anchor="w", pady=(20, 0), **pad)
        tk.Label(w, text="Quando o ditado escrever uma palavra errada, o DictFlow troca pela certa.", bg=CREAM,
                 fg=MUTED, font=(FONT, 10)).pack(anchor="w", pady=(2, 12), **pad)

        # rodapé primeiro: não some quando a janela fica baixa
        foot = tk.Frame(w, bg=CREAM)
        foot.pack(side="bottom", fill="x", pady=(8, 20), **pad)
        self.default_status = "As mudanças são salvas e já valem no próximo ditado."
        self.status = tk.Label(foot, text=self.default_status, bg=CREAM, fg=MUTED, font=(FONT, 9))
        self.status.pack(side="left")
        _btn(foot, "Salvar", self.save, True).pack(side="right")

        if self.settings is not None:
            self._learn_card(w, pad)
        self._table_card(w, pad)
        self._test_card(w, pad)
        w.bind("<Escape>", lambda e: w.destroy())
        self.refresh()
        _present(w, visible)

    # cartão "Como o DictFlow aprende"
    def _learn_card(self, w, pad):
        c = _card(w, "Como o DictFlow aprende")
        c.outer.pack(fill="x", pady=(0, 12), **pad)
        self.learn_var = tk.BooleanVar(value=bool(self.settings.get_auto_learn()))
        self.learn_check = ttk.Checkbutton(c, text="Aprender sozinho quando eu corrigir digitando",
                                           variable=self.learn_var, style="Spell.TCheckbutton",
                                           command=self.toggle_learn)
        self.learn_check.pack(anchor="w")
        self.learn_note = tk.Label(c, text="", bg=WHITE, fg=MUTED, font=(FONT, 9))
        self.learn_note.pack(anchor="w")
        if getattr(self.settings, "supports_hotkey", False):
            row = tk.Frame(c, bg=WHITE)
            row.pack(fill="x", pady=(8, 0))
            tk.Label(row, text="Atalho para corrigir a última fala:", bg=WHITE, fg=INK, font=(FONT, 10)).pack(side="left")
            self.hotkey_chip = tk.Label(row, text="", bg=WHITE, fg=INK, font=(FONT, 10, "bold"), padx=10, pady=3,
                                        highlightthickness=1, highlightbackground=INK)
            self.hotkey_chip.pack(side="left", padx=10)
            _btn(row, "Mudar", self.change_hotkey).pack(side="left")
            _btn(row, "Padrão", self.reset_hotkey).pack(side="left", padx=8)
            self.hotkey_note = tk.Label(c, text="", bg=WHITE, fg=INK, font=(FONT, 9))
            self.hotkey_note.pack(anchor="w", pady=(4, 0))
            self.refresh_hotkey()

    def toggle_learn(self):
        try:
            self.settings.set_auto_learn(self.learn_var.get())
            self.learn_note.config(text="Ligado." if self.learn_var.get() else "Desligado. Você ainda pode usar o atalho de correção.")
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

    # cartão "Suas trocas"
    def _table_card(self, w, pad):
        c = _card(w, "Suas trocas")
        c.outer.pack(fill="both", expand=True, pady=(0, 12), **pad)
        bar = tk.Frame(c, bg=WHITE)
        bar.pack(fill="x", pady=(0, 8))
        self.search_var = tk.StringVar()
        search = _entry(bar, self.search_var)
        search.pack(side="left", fill="x", expand=True, ipady=6, padx=(0, 12))
        _placeholder(search, "Buscar…")
        self.search_var.trace_add("write", lambda *_: self.refresh())
        _btn(bar, "Excluir", self.delete).pack(side="right")
        _btn(bar, "Editar", self.edit).pack(side="right", padx=8)
        _btn(bar, "Nova troca", self.add, True).pack(side="right")

        frame = tk.Frame(c, bg=WHITE, highlightbackground=BORDER, highlightthickness=1)
        frame.pack(fill="both", expand=True)
        cols = ("right", "variants", "except", "enabled")
        self.tree = ttk.Treeview(frame, columns=cols, show="headings", style="Spell.Treeview", selectmode="browse")
        for col, t, wd, st in (("right", "Palavra certa", 150, False), ("variants", "Quando escrever…", 230, True),
                               ("except", "Não trocar quando", 270, True), ("enabled", "Ativa", 60, False)):
            self.tree.heading(col, text=t, anchor="center" if col == "enabled" else "w")
            self.tree.column(col, width=wd, minwidth=50, stretch=st, anchor="center" if col == "enabled" else "w")
        self.tree.tag_configure("odd", background=ZEBRA)
        sb = ttk.Scrollbar(frame, orient="vertical", command=self.tree.yview, style="Spell.Vertical.TScrollbar")
        self.tree.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.tree.pack(side="left", fill="both", expand=True)
        self.tree.bind("<Double-1>", lambda e: self.edit())
        self.empty = tk.Label(frame, text="", bg=WHITE, fg=MUTED, font=(FONT, 10), justify="center", wraplength=420)

    # cartão "Testar"
    def _test_card(self, w, pad):
        c = _card(w, "Testar")
        c.outer.pack(fill="x", **pad)
        self.test_var, self.after_var = tk.StringVar(), tk.StringVar()
        e = _entry(c, self.test_var)
        e.pack(fill="x", ipady=6)
        _placeholder(e, "Digite uma frase…")
        self.result = tk.Text(c, height=3, bg=WHITE, fg=INK, relief="flat", font=(FONT, 10), wrap="word",
                              highlightthickness=0, padx=0, pady=0, cursor="arrow", takefocus=0)
        self.result.pack(fill="x", pady=(8, 0))
        self.result.tag_configure("muted", foreground=MUTED)
        self.result.tag_configure("hit", font=(FONT, 10, "bold"), background=SOFT)
        self.test_var.trace_add("write", lambda *_: self.update_test())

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

    def visible_indices(self, query=None):
        """Índices (em self.rows) das trocas que contêm o texto buscado; busca vazia mostra todas."""
        q = (self.search_var.get() if query is None else query).strip().lower()
        if not q:
            return list(range(len(self.rows)))
        out = []
        for i, r in enumerate(self.rows):
            hay = " ".join([r["right"], *r["variants"], self._exc_text(r)]).lower()
            if q in hay:
                out.append(i)
        return out

    def refresh(self):
        keep = self.selected()
        self.tree.delete(*self.tree.get_children())
        shown = self.visible_indices()
        for n, i in enumerate(shown):
            r = self.rows[i]
            self.tree.insert("", "end", iid=str(i), tags=("odd",) if n % 2 else (),
                             values=(r["right"], ", ".join(r["variants"]), self._exc_text(r),
                                     "✓" if r["enabled"] else "—"))
        if keep is not None and keep in shown:
            self.tree.selection_set(str(keep))
        if shown:
            self.empty.place_forget()
        else:
            q = self.search_var.get().strip()
            self.empty.config(text=(f"Nada encontrado para ‘{q}’." if q and self.rows else
                                    "Nenhuma troca ainda. Clique em ‘Nova troca’ ou corrija uma palavra digitando."))
            self.empty.place(relx=0.5, rely=0.5, anchor="center")
        self.update_test()

    def selected(self):
        sel = self.tree.selection()
        return int(sel[0]) if sel else None

    def add(self):
        EntryForm(self.window, {}, lambda v: (self.rows.append(v), self.refresh()), "Nova troca")

    def edit(self):
        i = self.selected()
        if i is None:
            return

        def done(v):
            self.rows[i] = v
            self.refresh()
        EntryForm(self.window, self.rows[i], done, "Editar troca")

    def delete(self):
        i = self.selected()
        if i is not None:
            del self.rows[i]
            self.refresh()

    def save(self):
        """Grava no arquivo e deixa o dicionário vivo do app já com as trocas."""
        added, edited, removed = self.diff()
        self.dictionary.apply_changes(added, edited, removed)  # sobre o estado atual: não apaga o que a voz aprendeu
        self._load_rows()
        self.refresh()
        self.status.config(text="Salvo. Já vale no próximo ditado.", fg=INK)
        self.status.after(4000, lambda: self.status.winfo_exists() and self.status.config(
            text=self.default_status, fg=MUTED))
        if self.on_saved:
            self.on_saved()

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

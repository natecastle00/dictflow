"""Telas Tkinter do auto spelling: tabela de trocas e 'Corrigir última fala'.

Sempre abertas pelo thread do Tk (root.after), como o HistoryWindow.
"""
import tkinter as tk
from tkinter import messagebox, ttk

from dictionary import is_common, split_csv, suggest

BG, PANEL, FG, MUTED = "#18181b", "#27272a", "#f4f4f5", "#a1a1aa"
BLUE, GRAY, AMBER = "#3b82f6", "#3f3f46", "#fbbf24"


def _btn(parent, text, command, primary=False):
    return tk.Button(parent, text=text, command=command, font=("Segoe UI", 9, "bold" if primary else "normal"),
                     bg=BLUE if primary else GRAY, fg="#ffffff", relief="flat", padx=12, pady=6,
                     activebackground="#2563eb" if primary else "#52525b", activeforeground="#ffffff")


def _center(win, w, h):
    win.update_idletasks()
    x = max(0, (win.winfo_screenwidth() - w) // 2)
    y = max(0, (win.winfo_screenheight() - h) // 3)
    win.geometry(f"{w}x{h}+{x}+{y}")


def _present(win, visible):
    if not visible:  # testes: cria a janela real sem mostrar
        win.withdraw()
        return
    win.lift()
    win.attributes("-topmost", True)
    win.after(300, lambda: win.attributes("-topmost", False))
    win.focus_force()


class EntryForm:
    """Formulário simples: campos separados por vírgula."""

    def __init__(self, root, row, on_ok, title="Auto spelling"):
        self.on_ok = on_ok
        self.window = w = tk.Toplevel(root)
        w.title(title)
        w.configure(bg=BG)
        _center(w, 480, 400)
        self.vars = {k: tk.StringVar(value=v) for k, v in {
            "right": row.get("right", ""),
            "variants": ", ".join(row.get("variants", [])),
            "before": ", ".join(row.get("except_before", [])),
            "after": ", ".join(row.get("except_after", []))}.items()}
        self.enabled = tk.BooleanVar(value=row.get("enabled", True))
        self.row = row
        for label, key in (("Palavra correta", "right"), ("Variações (separadas por vírgula)", "variants"),
                           ("Não trocar se vier ANTES (vírgula)", "before"),
                           ("Não trocar se vier DEPOIS (vírgula)", "after")):
            tk.Label(w, text=label, bg=BG, fg=MUTED, font=("Segoe UI", 9)).pack(anchor="w", padx=16, pady=(10, 0))
            e = tk.Entry(w, textvariable=self.vars[key], bg=PANEL, fg=FG, insertbackground="#ffffff",
                         relief="flat", font=("Segoe UI", 10))
            e.pack(fill="x", padx=16, ipady=4)
            self.vars[key].trace_add("write", lambda *_: self.check())
        tk.Checkbutton(w, text="Ativo", variable=self.enabled, bg=BG, fg=FG, selectcolor=PANEL,
                       activebackground=BG, activeforeground=FG).pack(anchor="w", padx=16, pady=8)
        self.warn = tk.Label(w, text="", bg=BG, fg=AMBER, wraplength=440, justify="left", font=("Segoe UI", 9))
        self.warn.pack(anchor="w", padx=16)
        bar = tk.Frame(w, bg=BG)
        bar.pack(fill="x", padx=16, pady=12)
        _btn(bar, "OK", self.ok, True).pack(side="left")
        _btn(bar, "Cancelar", w.destroy).pack(side="left", padx=8)
        w.bind("<Escape>", lambda e: w.destroy())
        self.check()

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
        self.warn.config(text=(f"⚠ \"{', '.join(c)}\" é palavra comum: vai trocar em frases normais. "
                               "Preencha as exceções (palavras antes/depois que impedem a troca).") if c else "")

    def ok(self):
        v = self.values()
        if not v["right"] or not v["variants"]:
            messagebox.showwarning("Auto spelling", "Preencha a palavra correta e ao menos uma variação.", parent=self.window)
            return
        if self.common_without_exceptions() and not messagebox.askyesno(
                "Auto spelling", "Variação é palavra comum e não há exceções. Salvar mesmo assim?", parent=self.window):
            return
        self.window.destroy()
        self.on_ok(v)


class SpellingWindow:
    def __init__(self, root, dictionary, on_saved=None):
        self.root, self.dictionary, self.on_saved = root, dictionary, on_saved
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
        w.configure(bg=BG)
        _center(w, 780, 540)
        tk.Label(w, text="🔤 Auto spelling (trocas de palavras)", font=("Segoe UI", 12, "bold"), bg=BG,
                 fg=FG).pack(anchor="w", padx=16, pady=(12, 4))
        tk.Label(w, text="Variações são trocadas pela palavra correta, exceto quando a palavra vizinha está nas exceções.",
                 bg=BG, fg=MUTED, font=("Segoe UI", 9)).pack(anchor="w", padx=16)

        style = ttk.Style(w)
        style.theme_use("clam")
        style.configure("Spell.Treeview", background=PANEL, fieldbackground=PANEL, foreground=FG, rowheight=26,
                        borderwidth=0, font=("Segoe UI", 10))
        style.configure("Spell.Treeview.Heading", background=GRAY, foreground=FG, relief="flat",
                        font=("Segoe UI", 9, "bold"))
        style.map("Spell.Treeview", background=[("selected", BLUE)])
        frame = tk.Frame(w, bg=BG)
        frame.pack(fill="both", expand=True, padx=16, pady=8)
        cols = ("right", "variants", "except", "enabled")
        self.tree = ttk.Treeview(frame, columns=cols, show="headings", style="Spell.Treeview", selectmode="browse")
        for c, t, wd in (("right", "Palavra correta", 140), ("variants", "Variações", 200),
                         ("except", "Não trocar quando", 300), ("enabled", "Ativo", 60)):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=wd, anchor="center" if c == "enabled" else "w")
        sb = tk.Scrollbar(frame, command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.tree.pack(side="left", fill="both", expand=True)
        self.tree.bind("<Double-1>", lambda e: self.edit())

        bar = tk.Frame(w, bg=BG)
        bar.pack(fill="x", padx=16, pady=4)
        _btn(bar, "Adicionar", self.add).pack(side="left")
        _btn(bar, "Editar", self.edit).pack(side="left", padx=6)
        _btn(bar, "Excluir", self.delete).pack(side="left")
        _btn(bar, "Salvar", self.save, True).pack(side="right")
        self.status = tk.Label(bar, text="", bg=BG, fg=MUTED, font=("Segoe UI", 9))
        self.status.pack(side="right", padx=10)

        box = tk.LabelFrame(w, text=" Testar ", bg=BG, fg=MUTED, font=("Segoe UI", 9), bd=1)
        box.pack(fill="x", padx=16, pady=(6, 14))
        self.test_var, self.after_var = tk.StringVar(), tk.StringVar()
        tk.Label(box, text="Antes:", bg=BG, fg=MUTED, width=7, anchor="e").grid(row=0, column=0, pady=3)
        tk.Entry(box, textvariable=self.test_var, bg=PANEL, fg=FG, insertbackground="#ffffff", relief="flat",
                 font=("Segoe UI", 10)).grid(row=0, column=1, sticky="ew", padx=6, ipady=3)
        tk.Label(box, text="Depois:", bg=BG, fg=MUTED, width=7, anchor="e").grid(row=1, column=0, pady=3)
        tk.Label(box, textvariable=self.after_var, bg=BG, fg="#4ade80", anchor="w", justify="left",
                 font=("Segoe UI", 10, "bold"), wraplength=640).grid(row=1, column=1, sticky="ew", padx=6)
        box.columnconfigure(1, weight=1)
        self.test_var.trace_add("write", lambda *_: self.update_test())
        w.bind("<Escape>", lambda e: w.destroy())
        self.refresh()
        _present(w, visible)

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

    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        for i, r in enumerate(self.rows):
            exc = []
            if r["except_before"]:
                exc.append("antes: " + ", ".join(r["except_before"]))
            if r["except_after"]:
                exc.append("depois: " + ", ".join(r["except_after"]))
            self.tree.insert("", "end", iid=str(i), values=(r["right"], ", ".join(r["variants"]),
                                                            " | ".join(exc), "✔" if r["enabled"] else "—"))
        self.update_test()

    def selected(self):
        sel = self.tree.selection()
        return int(sel[0]) if sel else None

    def add(self):
        EntryForm(self.window, {}, lambda v: (self.rows.append(v), self.refresh()))

    def edit(self):
        i = self.selected()
        if i is None:
            return

        def done(v):
            self.rows[i] = v
            self.refresh()
        EntryForm(self.window, self.rows[i], done)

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
        self.status.config(text="Salvo ✔")
        if self.on_saved:
            self.on_saved()

    def update_test(self):
        # simula com as linhas da tela (mesmo as ainda não salvas), sem gravar nada
        from dictionary import Dictionary
        sim = Dictionary.__new__(Dictionary)
        sim.fuzzy, sim.threshold = self.dictionary.fuzzy, self.dictionary.threshold
        sim.lock, sim.terms, sim.rows = self.dictionary.lock, list(self.dictionary.terms), self._sim_rows()
        sim._refresh = lambda: None  # simulação não lê nem grava arquivo
        out, changes = sim.test(self.test_var.get())
        self.after_var.set(out + (f"   ({len(changes)} troca{'s' if len(changes) != 1 else ''})" if changes else ""))

    def _sim_rows(self):
        return [{**r, "variants": list(r["variants"])} for r in self.rows]


class CorrectionWindow:
    """'Corrigir última fala': edita o texto e propõe aprender as trocas."""

    def __init__(self, root, dictionary, get_text, on_saved=None):
        self.root, self.dictionary, self.get_text, self.on_saved = root, dictionary, get_text, on_saved
        self.window = None
        self.original = ""
        self.pending = []

    def show(self, visible=True):
        if self.window is not None and self.window.winfo_exists():
            self.window.destroy()
        self.original = (self.get_text() or "").strip()
        self.pending = []
        self.window = w = tk.Toplevel(self.root)
        w.title("Corrigir última fala - DictFlow")
        w.configure(bg=BG)
        _center(w, 620, 300)
        self.body = tk.Frame(w, bg=BG)
        self.body.pack(fill="both", expand=True)
        w.bind("<Escape>", lambda e: w.destroy())
        if not self.original:
            tk.Label(self.body, text="Ainda não há fala para corrigir.", bg=BG, fg=FG,
                     font=("Segoe UI", 11)).pack(padx=16, pady=30)
            _btn(self.body, "Fechar", w.destroy).pack()
        else:
            self._editor()
        _present(w, visible)

    def _clear(self):
        for c in self.body.winfo_children():
            c.destroy()

    def _editor(self):
        self._clear()
        tk.Label(self.body, text="✏️ Corrija o texto e aperte Enter (Esc cancela, Shift+Enter quebra linha)",
                 bg=BG, fg=FG, font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=16, pady=(12, 6))
        self.text = tk.Text(self.body, bg=PANEL, fg=FG, insertbackground="#ffffff", wrap="word", height=8,
                            font=("Segoe UI", 11), padx=10, pady=8, relief="flat")
        self.text.pack(fill="both", expand=True, padx=16)
        self.text.insert("1.0", self.original)
        self.text.bind("<Return>", lambda e: (self.confirm(), "break")[1])
        self.text.bind("<Shift-Return>", lambda e: (self.text.insert("insert", "\n"), "break")[1])
        bar = tk.Frame(self.body, bg=BG)
        bar.pack(fill="x", padx=16, pady=10)
        _btn(bar, "Confirmar (Enter)", self.confirm, True).pack(side="left")
        _btn(bar, "Cancelar (Esc)", self.window.destroy).pack(side="left", padx=8)
        self.text.focus_set()

    def confirm(self):
        edited = self.text.get("1.0", "end").strip()
        self.pending = suggest(self.original, edited, self.dictionary.ignored)
        self._next()

    def _next(self):
        if not self.pending:
            if self.window.winfo_exists():
                self.window.destroy()
            return
        wrong, right = self.pending[0]
        self._clear()
        self.window.unbind("<Return>")
        tk.Label(self.body, text=f"Aprender esta troca? ({len(self.pending)} restante"
                                 f"{'s' if len(self.pending) != 1 else ''})", bg=BG, fg=MUTED,
                 font=("Segoe UI", 9)).pack(anchor="w", padx=16, pady=(14, 4))
        tk.Label(self.body, text=f"{wrong}  →  {right}", bg=BG, fg=FG, font=("Segoe UI", 16, "bold"),
                 wraplength=580, justify="left").pack(anchor="w", padx=16, pady=8)
        if is_common(wrong):
            tk.Label(self.body, text=f"⚠ \"{wrong}\" é palavra comum: ao salvar você poderá definir exceções.",
                     bg=BG, fg=AMBER, font=("Segoe UI", 9), wraplength=580, justify="left").pack(anchor="w", padx=16)
        bar = tk.Frame(self.body, bg=BG)
        bar.pack(fill="x", padx=16, pady=16)
        _btn(bar, "Salvar", self.save, True).pack(side="left")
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
            messagebox.showinfo("Auto spelling", f"\"{wrong}\" é uma palavra comum. Defina as exceções "
                                "(palavras antes/depois que impedem a troca) para não trocar em frases normais.",
                                parent=self.window)

            def done(v):
                for var in v["variants"]:
                    self.dictionary.add_variant(v["right"], var, v["except_before"], v["except_after"])
                if self.dictionary.is_disabled(v["right"]):
                    messagebox.showwarning("Auto spelling", f"A entrada \"{v['right']}\" está desativada. "
                                           "Reative-a na tela Auto spelling.", parent=self.window)
                else:
                    self._saved()
                self._pop()
            EntryForm(self.window, {"right": right, "variants": [wrong]}, done, "Exceções da nova troca")
            return
        if self.dictionary.add_variant(right, wrong) is None and self.dictionary.is_disabled(right):
            messagebox.showwarning("Auto spelling", f"A entrada \"{right}\" está desativada. Reative-a na tela "
                                   "Auto spelling para acrescentar variações.", parent=self.window)
        else:
            self._saved()
        self._pop()

    def _saved(self):
        if self.on_saved:
            self.on_saved()

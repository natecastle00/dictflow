"""Aviso flutuante do aprendizado automático: canto inferior direito, sem roubar o foco do que Nate está digitando.

Sempre usado pelo thread do Tk (root.after). No Windows a janela ganha WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW
(0x08000080) e é mostrada com SW_SHOWNOACTIVATE; nunca chama focus_force nem grab.
"""
import sys
import tkinter as tk

CREAM, INK, MUTED, SOFT = "#F5EFE0", "#141414", "#6B6558", "#EDE5D0"
FONT = "Segoe UI"
WIDTH, HEIGHT, MARGIN = 340, 84, 24
LEARNED_MS, CONFIRM_MS = 8000, 12000
WS_EX_NOACTIVATE, WS_EX_TOOLWINDOW, WS_EX_TOPMOST = 0x08000000, 0x00000080, 0x00000008
GWL_EXSTYLE, SW_SHOWNOACTIVATE, GA_ROOT = -20, 4, 2


def _short(word, n=22):
    word = str(word)
    return word if len(word) <= n else word[:n - 1] + "…"


class Toast:
    def __init__(self, root):
        self.root = root
        self.window = w = tk.Toplevel(root)
        w.withdraw()
        w.overrideredirect(True)
        w.attributes("-topmost", True)
        w.configure(bg=INK)
        self.timer = None
        self._shown = False
        self.exstyle = 0  # estilo estendido aplicado (só Windows); os testes conferem
        self.card = tk.Frame(w, bg=CREAM, highlightthickness=0)
        self.card.pack(fill="both", expand=True, padx=1, pady=1)  # moldura preta de 1 px
        self.card.pack_propagate(False)
        self.title = tk.Label(self.card, text="", bg=CREAM, fg=INK, font=(FONT, 10, "bold"), anchor="w")
        self.title.pack(fill="x", padx=14, pady=(10, 0))
        row = tk.Frame(self.card, bg=CREAM)
        row.pack(fill="x", padx=14, pady=(2, 0))
        self.sub = tk.Label(row, text="", bg=CREAM, fg=MUTED, font=(FONT, 8), anchor="w")
        self.sub.pack(side="left")
        self.buttons = tk.Frame(row, bg=CREAM)
        self.buttons.pack(side="right")
        self._apply_noactivate()

    # ---- Windows: não ativar -------------------------------------------------------------------------------
    def _hwnd(self):
        import ctypes
        user32 = ctypes.windll.user32
        user32.GetAncestor.restype = ctypes.c_void_p
        user32.GetAncestor.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        return user32.GetAncestor(self.window.winfo_id(), GA_ROOT) or self.window.winfo_id()

    def _apply_noactivate(self):
        if sys.platform != "win32":
            return
        try:
            import ctypes
            self.window.update_idletasks()
            user32 = ctypes.windll.user32
            hwnd = self._hwnd()
            user32.GetWindowLongW.argtypes = [ctypes.c_void_p, ctypes.c_int]
            user32.SetWindowLongW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_long]
            cur = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
            user32.SetWindowLongW(hwnd, GWL_EXSTYLE, cur | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW)
            self.exstyle = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        except Exception:
            self.exstyle = 0

    def _work_area(self):
        """(esquerda, topo, direita, base) da área útil (sem a barra de tarefas)."""
        if sys.platform == "win32":
            try:
                import ctypes
                from ctypes import wintypes
                r = wintypes.RECT()
                if ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(r), 0):
                    return r.left, r.top, r.right, r.bottom
            except Exception:
                pass
        return 0, 0, self.root.winfo_screenwidth(), self.root.winfo_screenheight()

    def _place(self):
        _, _, right, bottom = self._work_area()
        self.window.geometry(f"{WIDTH}x{HEIGHT}+{right - WIDTH - MARGIN}+{bottom - HEIGHT - MARGIN}")

    def _show(self):
        self._place()
        self.window.update_idletasks()
        if sys.platform == "win32" and self.exstyle:
            import ctypes
            ctypes.windll.user32.ShowWindow(ctypes.c_void_p(self._hwnd()), SW_SHOWNOACTIVATE)
            self.window.attributes("-topmost", True)
        else:
            self.window.deiconify()
        self._shown = True

    # ---- conteúdo --------------------------------------------------------------------------------------------
    def _btn(self, text, command):
        b = tk.Label(self.buttons, text=text, bg=CREAM, fg=INK, font=(FONT, 9, "bold"), padx=8, pady=2,
                     cursor="hand2", highlightthickness=1, highlightbackground=INK)
        b.pack(side="left", padx=(6, 0))
        b.bind("<Enter>", lambda e: b.config(bg=SOFT))
        b.bind("<Leave>", lambda e: b.config(bg=CREAM))
        b.bind("<Button-1>", lambda e: self._click(command))
        return b

    def _click(self, command):
        self.hide()
        if command:
            command()

    def _present(self, title, sub, buttons, ms, on_timeout=None):
        self.hide()  # aviso novo substitui o anterior
        self.title.config(text=title)
        self.sub.config(text=sub)
        for c in self.buttons.winfo_children():
            c.destroy()
        for text, cmd in buttons:
            self._btn(text, cmd)
        self._show()
        self.timer = self.root.after(ms, lambda: self._expire(on_timeout))

    def _expire(self, on_timeout):
        self.timer = None
        self.hide()
        if on_timeout:
            on_timeout()

    def show_learned(self, wrong, right, on_undo=None, on_never=None):
        self._present(f"Aprendi: {_short(wrong)} → {_short(right)}", "Vale a partir do próximo ditado.",
                      [("Desfazer", on_undo), ("Nunca", on_never)], LEARNED_MS)

    def show_confirm(self, wrong, right, on_yes=None, on_no=None, on_timeout=None):
        """Palavra comum: sem clique em 12 s = 'ignorar agora' (on_timeout, sem gravar exceção); só o 'Não' silencia."""
        self._present(f"Posso aprender? {_short(wrong, 12)} → {_short(right, 12)}",
                      "Vai valer em qualquer frase.",
                      [("Sim", on_yes), ("Não", on_no)], CONFIRM_MS, on_timeout=on_timeout)

    def hide(self):
        if self.timer is not None:
            try:
                self.root.after_cancel(self.timer)
            except Exception:
                pass
            self.timer = None
        if self._shown and sys.platform == "win32" and self.exstyle:
            import ctypes  # o Tk não sabe que mostramos por fora: esconde pelo Windows também
            ctypes.windll.user32.ShowWindow(ctypes.c_void_p(self._hwnd()), 0)
        self._shown = False
        self.window.withdraw()

    def visible(self):
        return self._shown

"""The Phase 4 dialog: a small always-on-top window on the right edge of the screen.

Threading, in one sentence: Qt widgets may only be touched from Qt's main thread, so the
session runs in a worker thread and every update it wants to show crosses over as a Qt
signal. The two blocking questions (a request, a yes/no answer) are answered by the main
thread through a `threading.Event`.

Always-on-top is approach 1 of AGENTS.md section 7: a frameless window with the
`WindowStaysOnTopHint` flag. On Wayland this hint may be ignored; if it is, the next step
is a KWin window rule (approach 2).
"""

import sys
import threading
from html import escape

from PySide6.QtCore import Qt, QObject, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QApplication, QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea,
    QVBoxLayout, QWidget,
)

from .session import GREETING, Session


class JarvisWindow(QWidget):
    """The visual dialog. Pure view: it shows text and reports key/button events."""

    entered = Signal()          # Enter pressed in the window: start listening
    answered = Signal(str)      # Yes/No clicked: "yes" or "no"
    typed = Signal(str)         # a request typed into the fallback text field
    closed = Signal()           # Escape pressed: close the session cleanly

    def __init__(self, cfg):
        super().__init__()
        self.cfg = cfg
        self._lines = []
        self.setWindowTitle("Jarvis")
        # Frameless + always-on-top: approach 1 from AGENTS.md section 7.
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_StyledBackground, True)   # so the stylesheet paints it
        self.setObjectName("root")
        self.setFocusPolicy(Qt.StrongFocus)
        self.setFixedWidth(cfg.ui_width)
        self.setFixedHeight(cfg.ui_height)

        panel = QVBoxLayout(self)
        panel.setContentsMargins(14, 12, 14, 12)
        panel.setSpacing(8)

        title = QLabel("Jarvis")
        title.setObjectName("title")
        self.status = QLabel("starting")
        self.status.setObjectName("status")
        panel.addWidget(title)
        panel.addWidget(self.status)

        # The transcript: what you said and what Jarvis replied.
        self.log = QLabel("")
        self.log.setObjectName("log")
        self.log.setWordWrap(True)
        self.log.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.scroll = QScrollArea()
        self.scroll.setObjectName("scroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setWidget(self.log)
        panel.addWidget(self.scroll, 1)

        # The pending command, shown only when one is waiting.
        self.command = QLabel("")
        self.command.setObjectName("command")
        self.command.setWordWrap(True)
        self.command.hide()
        panel.addWidget(self.command)

        # Yes / No, shown only while a command needs permission.
        self.yes = QPushButton("Yes")
        self.no = QPushButton("No")
        self.yes.clicked.connect(lambda: self.answered.emit("yes"))
        self.no.clicked.connect(lambda: self.answered.emit("no"))
        row = QHBoxLayout()
        row.addWidget(self.yes)
        row.addWidget(self.no)
        self.buttons = QWidget()
        self.buttons.setLayout(row)
        self.buttons.hide()
        panel.addWidget(self.buttons)

        # Talk button: a click-to-talk fallback in case Wayland will not give us the
        # keyboard, so the window is never a dead end.
        self.talk = QPushButton("Talk (or press Enter)")
        self.talk.clicked.connect(self.entered)
        self.talk.hide()
        panel.addWidget(self.talk)

        # Typed fallback, shown only when there is no microphone.
        self.entry = QLineEdit()
        self.entry.setPlaceholderText("Type a request, then press Enter")
        self.entry.returnPressed.connect(self._submit_typed)
        self.entry.hide()
        panel.addWidget(self.entry)

        self.setStyleSheet(_STYLE)

    # --- things the session (via DialogUI) tells the window to show ---

    def set_status(self, text):
        self.status.setText(text)

    def add_line(self, kind, text):
        """Append one line to the transcript. kind: "you", "jarvis" or "notice"."""
        who, color = {
            "you": ("You:", "#9aa0a6"),
            "jarvis": ("Jarvis:", "#e8e8e8"),
            "notice": ("", "#7a7f87"),
        }[kind]
        prefix = f"<b>{who}</b> " if who else ""
        self._lines.append(
            f'<div style="color:{color}; margin-bottom:6px;">{prefix}{escape(text)}</div>'
        )
        self.log.setText("".join(self._lines))
        bar = self.scroll.verticalScrollBar()
        bar.setValue(bar.maximum())

    def show_command(self, command, auto):
        tag = "  (read-only)" if auto else ""
        self.command.setText(f"{command}{tag}")
        self.command.show()

    def show_buttons(self, on):
        self.buttons.setVisible(on)
        if not on:
            self.command.hide()

    def show_enter(self, on):
        self.talk.setVisible(on)
        if on:                       # a new request starts: clear the old command
            self.command.hide()
            self.buttons.hide()

    def show_entry(self, on):
        self.entry.setVisible(on)
        if on:
            self.entry.setFocus()

    # --- placement and keyboard ---

    def _submit_typed(self):
        text = self.entry.text()
        self.entry.clear()
        self.typed.emit(text)

    def place(self):
        """Put the window on the right edge, vertically centred (config: [ui])."""
        screen = QGuiApplication.primaryScreen().availableGeometry()
        x = screen.right() - self.width() - self.cfg.ui_margin
        if self.cfg.ui_vertical == "top":
            y = screen.top() + self.cfg.ui_margin
        else:
            y = screen.top() + (screen.height() - self.height()) // 2
        self.move(x, y)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.entered.emit()
            return
        if event.key() == Qt.Key_Escape:
            self.closed.emit()
            return
        super().keyPressEvent(event)


class DialogUI(QObject):
    """The session's `ui` for the dialog: turns each call into a Qt signal.

    Created on the main thread; the session (worker thread) calls its methods. Updates
    are queued to the main thread; answers are handed back through threading.Event.
    """

    _status = Signal(str)
    _notice = Signal(str)
    _say = Signal(str)
    _heard = Signal(str)
    _command = Signal(str, bool)
    _ask_buttons = Signal(bool)
    _ask_enter = Signal(bool)
    _ask_entry = Signal(bool)
    _close = Signal()

    def __init__(self, cfg, window, on_stop=None):
        super().__init__()
        self.cfg = cfg
        self.window = window
        self.on_stop = on_stop or (lambda: None)   # set by run_gui to Session.stop
        self.answer_timeout = cfg.stt_listen_timeout   # no answer in time = deny
        self._set_answer = None                        # set while a yes/no is pending
        self._stopping = threading.Event()
        self._enter_ready = threading.Event()
        self._text_ready = threading.Event()
        self._typed = None

        # worker -> widgets (queued to the main thread)
        self._status.connect(window.set_status)
        self._notice.connect(lambda t: window.add_line("notice", t))
        self._say.connect(lambda t: window.add_line("jarvis", t))
        self._heard.connect(lambda t: window.add_line("you", t))
        self._command.connect(window.show_command)
        self._ask_buttons.connect(window.show_buttons)
        self._ask_enter.connect(window.show_enter)
        self._ask_entry.connect(window.show_entry)
        self._close.connect(window.close)
        self._close.connect(QApplication.quit)

        # widgets -> worker (unblock the waiting session)
        window.answered.connect(self._on_answer)
        window.entered.connect(self._enter_ready.set)
        window.typed.connect(self._on_typed)
        window.closed.connect(self.stop)

    # --- the session's ui interface (called from the worker thread) ---

    def notice(self, text):
        self._notice.emit(text)

    def status(self, text):
        self._status.emit(text)

    def say(self, text):
        self._say.emit(text)

    def command(self, command, auto):
        self._command.emit(command, auto)

    def finished(self):
        self._close.emit()

    def stop(self):
        """Close the dialog cleanly: wake any pending question and release the mic."""
        if self._stopping.is_set():
            return
        self._stopping.set()
        if self._set_answer is not None:
            self._set_answer("no")           # treat an unanswered prompt as denied
        self._enter_ready.set()
        self._text_ready.set()
        self.on_stop()                       # let the session give the mic volume back
        self._close.emit()

    def ask_request(self, listen):
        """Wait for Enter (or the Talk button), then record one utterance."""
        if self._stopping.is_set():
            return None
        if listen is None:                       # no microphone: read a typed request
            return self._read_typed()
        self._enter_ready.clear()
        if self._stopping.is_set():
            return None
        self._ask_enter.emit(True)
        self._enter_ready.wait()
        self._ask_enter.emit(False)
        if self._stopping.is_set():
            return None
        text = listen()
        self._heard.emit(text or "[did not catch that]")
        return text

    def ask_answer(self, prompt, listen):
        """Wait for a yes/no answer by voice or button. None means denied by timeout."""
        if self._stopping.is_set():
            return None
        answer = []
        ready = threading.Event()

        def set_answer(value):
            if not ready.is_set():               # first answer wins
                answer.append(value)
                ready.set()

        self._set_answer = set_answer
        self._ask_buttons.emit(True)
        if listen is not None:
            threading.Thread(
                target=lambda: self._voice_answer(listen, set_answer), daemon=True
            ).start()
        ready.wait(timeout=self.answer_timeout)
        self._set_answer = None
        self._ask_buttons.emit(False)
        return answer[0] if answer else None

    # --- main-thread callbacks ---

    def _voice_answer(self, listen, set_answer):
        text = listen()
        if text:
            set_answer(text)

    def _on_answer(self, text):
        if self._set_answer is not None:
            self._set_answer(text)

    def _on_typed(self, text):
        self._typed = text
        self._text_ready.set()

    def _read_typed(self):
        self._typed = None
        self._text_ready.clear()
        if self._stopping.is_set():
            return None
        self._ask_entry.emit(True)
        self._text_ready.wait()
        self._ask_entry.emit(False)
        self._heard.emit(self._typed or "")
        return self._typed


def run_gui(cfg):
    """Show the dialog and run one session inside it."""
    app = QApplication(sys.argv)
    window = JarvisWindow(cfg)
    ui = DialogUI(cfg, window)
    session_box = {}                             # the session, once the worker makes it

    def cleanup():
        session = session_box.get("session")
        if session is not None:
            session.stop()                       # give the microphone volume back

    ui.on_stop = cleanup
    app.aboutToQuit.connect(cleanup)             # covers any exit path

    window.show()
    window.place()
    window.raise_()
    window.activateWindow()

    def work():
        try:
            session = Session(cfg, ui, greet=GREETING)
            session_box["session"] = session
            session.run()
        except Exception as exc:                 # never leave the window hanging
            ui.notice(f"[jarvis] Session failed: {type(exc).__name__}: {exc}")
            ui.finished()

    threading.Thread(target=work, daemon=True).start()
    app.exec()


_STYLE = """
#root { background: #1e1f22; border: 1px solid #3a3d42; }
#title { color: #e8e8e8; font-size: 14pt; font-weight: bold; }
#status { color: #8ab4f8; font-size: 9pt; }
#log { color: #d0d0d0; font-size: 10pt; }
#command { color: #ffcc66; font-family: monospace; font-size: 9pt;
           background: #2a2b2e; padding: 6px; }
QScrollArea#scroll { border: none; background: transparent; }
QPushButton { background: #3a3d42; color: #e8e8e8; border: none;
              padding: 6px 10px; }
QPushButton:hover { background: #4a4e55; }
QLineEdit { background: #2a2b2e; color: #e8e8e8; border: 1px solid #3a3d42; padding: 5px; }
"""

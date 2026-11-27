"""Foreground application, keyboard navigation, and lifecycle ownership."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import os
from pathlib import Path
import signal
import sys
import time

from .core import FocusTimer, Repository


class ByteApp:
    MENU = ("Focus session", "History & XP", "Settings", "Talk to Byte", "Return to launcher")

    def __init__(self, repository: Repository, recover: bool = True):
        self.repo = repository
        recovered = self.repo.recover_interrupted() if recover else None
        self.timer = FocusTimer()
        self.screen = "home"
        self.selection = 0
        self.history_offset = 0
        self.kind = "focus"
        self.duration = self.settings["focus_minutes"]
        self.running = True
        self.last_checkpoint = 0.0
        self.last_award = 0
        self.notice = getattr(repository, "recovery_message", "") or ("Recovered unfinished focus." if recovered else "")
        self.exit_after_stop = False
        self.chat = None
        self.chat_compose = True
        self.chat_draft = ""
        self.chat_cursor = 0
        self.chat_scroll = 0
        self.chat_clear_confirm = False

    def open_chat(self):
        if self.chat is None:
            from .chat import ChatSession
            self.chat = ChatSession(self.repo.path.parent / "chat.json")
        self.screen = "chat"

    def handle_chat(self, action):
        chat = self.chat
        if self.chat_clear_confirm:
            if action == "enter":
                chat.clear()
                self.chat_scroll = 0
            self.chat_clear_confirm = False
        elif action == "back":
            if self.chat_compose:
                self.chat_compose = False
            else:
                self.screen = "home"
        elif action == "tab":
            self.chat_compose = not self.chat_compose
        elif self.chat_compose:
            cursor = self.chat_cursor
            if action.startswith("text:"):
                text = "".join(c for c in action[5:] if c.isprintable())[:1000-len(self.chat_draft)]
                self.chat_draft = self.chat_draft[:cursor] + text + self.chat_draft[cursor:]
                self.chat_cursor += len(text)
            elif action == "backspace" and cursor:
                self.chat_draft = self.chat_draft[:cursor-1] + self.chat_draft[cursor:]
                self.chat_cursor -= 1
            elif action == "delete":
                self.chat_draft = self.chat_draft[:cursor] + self.chat_draft[cursor+1:]
            elif action in ("edit_left", "edit_right"):
                self.chat_cursor = max(0, min(len(self.chat_draft), cursor + (1 if action == "edit_right" else -1)))
            elif action in ("edit_home", "edit_end"):
                self.chat_cursor = 0 if action == "edit_home" else len(self.chat_draft)
            elif action == "enter" and chat.send(self.chat_draft):
                self.chat_draft, self.chat_cursor, self.chat_scroll = "", 0, 0
            elif action in ("up", "down"):
                self.chat_scroll = max(0, self.chat_scroll + (1 if action == "up" else -1))
        else:
            if action in ("focus", "up", "down"):
                self.chat_scroll = max(0, self.chat_scroll + (1 if action in ("focus", "up") else -1))
            elif action == "enter":
                self.chat_compose = True
            elif action == "settings":
                chat.toggle_history()
            elif action == "new_chat" and not chat.busy:
                self.chat_clear_confirm = True

    @property
    def settings(self):
        return self.repo.state["settings"]

    @property
    def active(self):
        return self.timer.phase in ("running", "paused")

    def start(self, now: float, kind: str = "focus"):
        self.exit_after_stop = False
        self.kind = kind
        seconds = (self.duration if kind == "focus" else self.settings["break_minutes"]) * 60
        self.timer.start(seconds, now)
        self.screen = "focus"
        self.checkpoint(now)

    def checkpoint(self, now: float):
        if self.active:
            self.repo.checkpoint({
                "session_id": self.timer.session_id,
                "started_at": self.timer.started_at,
                "planned_seconds": self.timer.planned_seconds,
                "elapsed_seconds": self.timer.elapsed(now),
                "paused": self.timer.phase == "paused", "kind": self.kind,
            })
        else:
            self.repo.checkpoint(None)
        self.last_checkpoint = now

    def finish(self, now: float):
        result = self.timer.stop(now)
        self.last_award = 0
        if self.kind == "focus":
            record = self.repo.record_session(**result)
            self.last_award = record["xp"]
        self.repo.checkpoint(None)

    def tick(self, now: float):
        if self.chat and self.chat.poll():
            self.chat_scroll = 0
        if self.timer.tick(now):
            self.exit_after_stop = False
            self.finish(now)
            self.screen = "complete"
        elif self.active and now - self.last_checkpoint >= 30:
            self.checkpoint(now)

    def shutdown(self, now: float):
        if self.chat:
            self.chat.close()
        if self.active:
            self.finish(now)
        self.running = False

    def handle(self, action: str, now: float):
        if self.screen == "chat":
            if action == "quit":
                self.screen = "home"
                self.handle("quit", now)
            else:
                self.handle_chat(action)
            return
        if action == "chat" and self.screen != "confirm_stop":
            self.open_chat()
            return
        # F is the factory up key in lists; retain the home focus shortcut.
        if action == "focus" and self.screen in ("menu", "settings", "history", "focus_setup"):
            action = "up"
        if action == "quit":
            if self.active:
                self.exit_after_stop = True
                self.screen = "confirm_stop"
            else:
                self.running = False
            return
        if self.screen == "confirm_stop":
            if action == "enter":
                self.finish(now)
                self.screen = "home"
                if self.exit_after_stop:
                    self.running = False
            elif action in ("back", "pause"):
                self.screen = "focus"
            if action in ("enter", "back", "pause"):
                self.exit_after_stop = False
            return
        if self.screen == "focus":
            if action in ("pause", "enter"):
                if self.timer.phase == "running":
                    self.timer.pause(now)
                else:
                    self.timer.resume(now)
                if self.timer.phase == "complete":
                    self.finish(now)
                    self.screen = "complete"
                else:
                    self.checkpoint(now)
            elif action == "back":
                self.screen = "confirm_stop"
            elif action == "menu":
                self.screen, self.selection = "menu", 0
            return
        if action == "focus":
            self.screen = "focus" if self.active else "focus_setup"
            self.duration = self.settings["focus_minutes"]
            return
        if action == "menu":
            self.screen, self.selection = "menu", 0
            return
        if action == "history":
            self.screen, self.history_offset = "history", 0
            return
        if action == "settings":
            self.screen, self.selection = "settings", 0
            return
        if self.screen == "home":
            if action in ("enter", "right", "up", "down"):
                self.screen, self.selection = "menu", 0
            elif action == "back":
                if self.active:
                    self.screen = "focus"
                else:
                    self.running = False
        elif self.screen == "menu":
            if action in ("up", "down"):
                self.selection = (self.selection + (1 if action == "down" else -1)) % len(self.MENU)
            elif action in ("enter", "right"):
                screen = ("focus" if self.active else "focus_setup", "history", "settings", "chat", "exit")[self.selection]
                if screen == "chat":
                    self.open_chat()
                elif screen == "exit":
                    self.handle("quit", now)
                else:
                    self.screen, self.selection = screen, 0
                    self.duration = self.settings["focus_minutes"]
            elif action == "back":
                self.screen = "home"
        elif self.screen == "focus_setup":
            if action in ("up", "right", "down", "left"):
                self.duration = max(1, min(180, self.duration + (1 if action in ("up", "right") else -1)))
            elif action in ("enter", "pause"):
                self.start(now)
            elif action == "back":
                self.screen = "home"
        elif self.screen == "complete":
            if action == "enter" and self.kind == "focus" and self.last_award:
                self.start(now, "break")
            elif action in ("enter", "back", "pause"):
                self.screen = "home"
        elif self.screen == "history":
            if action in ("up", "down"):
                limit = max(0, len(self.repo.state["history"]) - 3)
                self.history_offset = max(0, min(limit, self.history_offset + (1 if action == "down" else -1)))
            elif action == "back":
                self.screen = "home"
        elif self.screen == "settings":
            if action in ("up", "down"):
                self.selection = (self.selection + (1 if action == "down" else -1)) % 4
            elif action in ("enter", "right", "left"):
                delta = -1 if action == "left" else 1
                keys = ("focus_minutes", "break_minutes", "theme", "fps")
                key = keys[self.selection]
                value = self.settings[key]
                if key == "theme":
                    choices = ("mint", "ocean", "amber")
                    value = choices[(choices.index(value) + delta) % len(choices)]
                elif action == "enter":
                    choices = {"focus_minutes": (1, 5, 10, 15, 25, 30, 45, 60, 90, 120, 180),
                               "break_minutes": (1, 3, 5, 10, 15, 20, 30, 60),
                               "fps": (5, 10, 15, 20)}[key]
                    value = next((choice for choice in choices if choice > value), choices[0])
                else:
                    value = max(5 if key == "fps" else 1, min(20 if key == "fps" else 60 if key == "break_minutes" else 180, value + delta))
                self.repo.update_settings(**{key: value})
            elif action == "back":
                self.screen = "home"
        elif self.screen == "about" and action in ("back", "enter"):
            self.screen = "home"


def state_path() -> Path:
    root = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state")
    return root / "byte-cardputerzero" / "state.json"


@contextmanager
def single_instance(path: Path):
    """One foreground owner for a state file, including during startup recovery."""
    import fcntl
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with path.with_suffix(path.suffix + ".lock").open("a+b") as lock:
        try:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError("Byte is already using this save file") from exc
        try:
            yield
        finally:
            fcntl.flock(lock.fileno(), fcntl.LOCK_UN)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Byte companion and focus timer")
    parser.add_argument("--backend", choices=("desktop", "framebuffer"), default="desktop")
    parser.add_argument("--scale", type=int, default=3, choices=range(1, 7))
    parser.add_argument("--framebuffer", default="/dev/fb0")
    parser.add_argument("--input-device", help="Override factory keyboard event device")
    parser.add_argument("--state-file", type=Path, default=None)
    parser.add_argument("--ai-provider", choices=("omniroute", "openai"), default="omniroute")
    parser.add_argument("--configure-ai", action="store_true", help="Configure an OmniRoute gateway privately in this terminal")
    parser.add_argument("--check", action="store_true", help="Validate imports and storage without accessing display/input")
    args = parser.parse_args(argv)
    try:
        if args.configure_ai:
            from .chat import configure
            configure(args.ai_provider)
            return 0
        from .render import Renderer
        renderer = Renderer()
        with single_instance(args.state_file or state_path()):
            app = ByteApp(Repository(args.state_file or state_path()), recover=not args.check)
            if args.check:
                renderer.draw(app, time.monotonic())
                print("Byte ready: rendering and storage available; hardware not opened.")
                return 0
            from .platform import DesktopDisplay, EvdevKeyboard, FramebufferDisplay
            previous = {}
            def stop(signum, frame):
                # The event loop owns persistence and cleanup, including SIGTERM.
                app.running = False
            try:
                for name in (signal.SIGINT, signal.SIGTERM):
                    previous[name] = signal.signal(name, stop)
                if args.backend == "desktop":
                    with DesktopDisplay(scale=args.scale) as display:
                        run_loop(app, renderer, display, display)
                else:
                    with FramebufferDisplay(device=args.framebuffer) as display:
                        with EvdevKeyboard(device=args.input_device) as keyboard:
                            run_loop(app, renderer, display, keyboard)
            finally:
                try:
                    app.shutdown(time.monotonic())
                finally:
                    for name, handler in previous.items():
                        signal.signal(name, handler)
        return 0
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"Byte could not start or save: {exc}", file=sys.stderr)
        return 1


def run_loop(app, renderer, display, keyboard):
    while app.running:
        start = time.monotonic()
        app.tick(start)
        keyboard.set_text_mode(app.screen == "chat" and app.chat_compose)
        for action in keyboard.poll():
            app.handle(action, start)
            if not app.running:
                break
        if app.running:
            display.present(renderer.draw(app, start))
        delay = 1.0 / app.settings["fps"] - (time.monotonic() - start)
        if delay > 0:
            time.sleep(delay)

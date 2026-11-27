"""Small Pillow UI shared by the framebuffer and desktop window."""
from __future__ import annotations

from datetime import datetime
import math
from PIL import Image, ImageDraw, ImageFont

WIDTH, HEIGHT = 320, 170
PALETTES = {
    "mint": ("#091713", "#88efb1", "#18342a", "#9db9ac"),
    "ocean": ("#0b1725", "#94d8ff", "#20384d", "#9db1c4"),
    "amber": ("#21190d", "#f5ca86", "#42331e", "#c3b399"),
}


def font(size):
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        try:
            return ImageFont.truetype("DejaVuSans.ttf", size)
        except OSError:
            return ImageFont.load_default()


def clock(seconds):
    seconds = max(0, math.ceil(seconds))
    return f"{seconds // 60:02}:{seconds % 60:02}"


class Renderer:
    def __init__(self):
        self.fonts = {size: font(size) for size in (10, 11, 12, 13, 15, 20, 32, 40)}

    def text(self, pos, value, size=12, color=None, anchor=None, width=None):
        value = str(value)
        selected = self.fonts[size]
        if width:
            while value and self.draw_context.textlength(value, font=selected) > width:
                value = value[:-4] + "..." if not value.endswith("...") else value[:-4] + "..."
                if value == "...":
                    break
        self.draw_context.text(pos, value, fill=color or self.fg, font=selected, anchor=anchor)

    def footer(self, value):
        self.draw_context.line((10, 147, 310, 147), fill=self.panel)
        self.text((160, 158), value, 10, self.muted, "mm", width=300)

    def face(self, now, center=(160, 76), scale=1.0, focused=False, happy=False):
        d = self.draw_context
        x, y = center
        if getattr(self, "level", 1) >= 3:
            stem = int(y-19*scale)
            d.line((x, stem, x, int(y-34*scale)), fill=self.fg, width=max(1, int(2*scale)))
            d.ellipse((x-int(10*scale),int(y-36*scale),x,int(y-29*scale)),fill=self.fg)
            d.ellipse((x,int(y-40*scale),x+int(10*scale),int(y-33*scale)),fill=self.fg)
            if self.level >= 6:
                d.ellipse((x-int(4*scale),int(y-41*scale),x+int(4*scale),int(y-33*scale)),fill=self.muted)
        sway = 0 if focused else math.sin(now * .9) * 3
        blink = (now % 4.7) > 4.5
        mood = int(now // 12) % 3
        eye_h = 3 if blink else 16 if focused else 22 if mood == 1 else 34
        for offset in (-46, 46):
            left = int(x + (offset - 17 + sway) * scale)
            top = int(y - eye_h * scale / 2)
            d.rounded_rectangle((left, top, left + int(34 * scale), top + max(2, int(eye_h * scale))),
                                radius=max(1, int(min(7, eye_h / 2) * scale)), fill=self.fg)
            if not blink and not focused:
                d.rectangle((left + int(6*scale), top+int(5*scale), left+int(10*scale), top+int(9*scale)), fill=self.bg)
        mouth_y = int(y + 26 * scale)
        if focused:
            d.line((int(x-10*scale), mouth_y, int(x+10*scale), mouth_y), fill=self.fg, width=max(1, int(3*scale)))
        elif mood == 2 and not happy:
            d.ellipse((int(x-5*scale), mouth_y, int(x+5*scale), mouth_y+int(10*scale)), outline=self.fg, width=max(1,int(2*scale)))
        else:
            d.arc((int(x-18*scale), mouth_y-int(12*scale), int(x+18*scale), mouth_y+int(12*scale)), 0, 180, fill=self.fg, width=max(1, int(3*scale)))

    def draw(self, app, now):
        self.bg, self.fg, self.panel, self.muted = PALETTES[app.settings["theme"]]
        image = Image.new("RGB", (WIDTH, HEIGHT), self.bg)
        d = self.draw_context = ImageDraw.Draw(image)
        screen = app.screen
        title = {"home":"BYTE", "menu":"YOUR SPACE", "focus_setup":"MAKE A LITTLE SPACE",
                 "focus":"TAKE A BREATHER" if app.kind == "break" else "FOCUS SESSION",
                 "complete":"NICELY DONE", "history":"HISTORY & XP", "settings":"SETTINGS",
                 "chat":"TALK TO BYTE", "about":"MEET BYTE", "confirm_stop":"FINISH EARLY?"}.get(screen, "BYTE")
        self.text((12, 9), title, 11)
        self.text((308, 9), datetime.now().strftime("%H:%M"), 11, self.muted, "ra")
        d.line((10, 26, 310, 26), fill=self.panel)
        xp = app.repo.state["xp"]
        level = 1 + xp // 500
        self.level = level
        if screen == "home":
            self.text((12, 33), f"LV {level}  {self.stage(level)}", 10, self.muted)
            self.text((308, 33), f"{xp} XP", 10, self.muted, "ra")
            self.face(now, (160, 76))
            hour = datetime.now().hour
            greeting = "Good morning, human." if hour < 12 else "Good afternoon, human." if hour < 18 else "Good evening, human."
            message = "Your focus timer is still running." if app.active else greeting
            self.text((160, 124), message, 13, anchor="mm", width=300)
            if app.notice:
                self.text((160, 138), "Recovered saved progress. H: history", 10, self.muted, "mm")
            self.footer("6 Menu    F Focus    T Chat    4 Exit")
        elif screen == "chat":
            from .chat_view import render_chat
            render_chat(self, app, now)
        elif screen == "menu":
            for i, label in enumerate(app.MENU):
                y = 34 + i*21
                if i == app.selection:
                    d.rounded_rectangle((10, y-2, 310, y+17), 4, fill=self.fg)
                self.text((20, y), label, 12, self.bg if i == app.selection else self.fg)
            self.footer("F/X Move    6 Select    4 Back")
        elif screen == "focus_setup":
            self.text((160, 48), "One thing at a time.", 13, self.muted, "mm")
            self.text((160, 87), f"{app.duration} min", 40, anchor="mm")
            self.text((160, 126), "Enter to begin. Byte is here with you.", 12, self.muted, "mm")
            self.footer("F/X Duration    6 Start    4 Back")
        elif screen == "focus":
            paused = app.timer.phase == "paused"
            self.text((14, 36), "PAUSED" if paused else "BREAK" if app.kind == "break" else "IN THE ZONE", 10, self.muted)
            self.text((90, 80), clock(app.timer.remaining(now)), 40, anchor="mm")
            self.face(now, (246, 73), .58, focused=not paused)
            d.rounded_rectangle((14, 111, 306, 116), 2, fill=self.panel)
            progress = min(1, app.timer.elapsed(now) / max(1, app.timer.planned_seconds))
            if progress > 0:
                d.rounded_rectangle((14, 111, 14+int(292*progress), 116), 2, fill=self.fg)
            self.text((160, 134), "Ready when you are." if paused else "Breathe. Just this next small step.", 12, self.muted, "mm")
            self.footer("Space/6 Resume    4 Stop" if paused else "Space/6 Pause    4 Stop    M Menu")
        elif screen == "confirm_stop":
            self.text((160, 58), "Save this as an unfinished session?", 15, anchor="mm", width=300)
            self.text((160, 83), "Your completed minutes stay in history.", 12, self.muted, "mm", width=300)
            self.text((160, 108), "XP is earned by finishing a focus timer.", 11, self.muted, "mm", width=300)
            self.footer("6 Save & exit    4 Keep going" if app.exit_after_stop else "6 Save & stop    4 Keep going")
        elif screen == "complete":
            self.face(now, (76, 71), .65, happy=True)
            self.text((219, 62), f"+{app.last_award} XP" if app.last_award else "Break complete", 20, anchor="mm")
            self.text((219, 86), f"Level {level} - {self.stage(level)}", 12, self.muted, "mm")
            self.text((160, 127), "A little progress adds up.", 13, anchor="mm")
            self.footer(f"6 {app.settings['break_minutes']} min break    4 Home" if app.kind == "focus" and app.last_award else "6/4 Return home")
        elif screen == "history":
            history = app.repo.state["history"]
            completed = sum(1 for row in history if row["completed"])
            minutes = int(sum(row["elapsed_seconds"] for row in history)//60)
            self.text((12, 35), f"{completed} finished   {minutes} min saved", 12)
            self.text((12, 53), f"Level {level} {self.stage(level)}   |   {xp} lifetime XP", 11, self.muted)
            rows = list(reversed(history))[app.history_offset:app.history_offset+3]
            if not rows:
                self.text((160, 104), "Your first small win starts here.", 13, self.muted, "mm")
            for i, row in enumerate(rows):
                y = 77 + i*22
                when = datetime.fromtimestamp(row["started_at"]).strftime("%d %b %H:%M")
                status = "DONE" if row["completed"] else "SAVED"
                self.text((12, y), when, 11, self.muted)
                self.text((308, y), f"{int(row['elapsed_seconds']//60)}m  {status}  +{row['xp']}", 11, anchor="ra")
            self.footer("F Newer    X Older    4 Home")
        elif screen == "settings":
            labels = (("Focus length",f"{app.settings['focus_minutes']} min"),
                      ("Break length",f"{app.settings['break_minutes']} min"),
                      ("Colour",app.settings['theme'].title()), ("Animation",f"{app.settings['fps']} fps"))
            for i, (label, value) in enumerate(labels):
                y = 37+i*25
                selected = i == app.selection
                if selected:
                    d.rounded_rectangle((10,y-3,310,y+18),4,fill=self.panel)
                self.text((20,y), label, 13)
                self.text((300,y), value, 13, anchor="ra")
            self.footer("F/X Move   6 Cycle   +/- Fine   4 Home")
        elif screen == "about":
            self.text((160, 48), "A small friend for your small wins.", 15, anchor="mm", width=300)
            self.text((160, 74), "Finish focus minutes. Earn 10 XP each.", 12, self.muted, "mm", width=300)
            self.text((160, 94), "Every 500 XP, Byte grows a little.", 12, self.muted, "mm")
            self.text((160, 119), "Offline. Private. Here when you need me.", 12, anchor="mm", width=300)
            self.footer("6/4 Home    Q Return to launcher")
        return image

    @staticmethod
    def stage(level):
        return "Seed" if level < 3 else "Sprout" if level < 6 else "Bloom"

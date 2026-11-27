"""US-layout text commands, kept in memory only while the compose box is active."""

LETTERS = dict(zip((16,17,18,19,20,21,22,23,24,25,30,31,32,33,34,35,36,37,38,44,45,46,47,48,49,50),
                   "qwertyuiopasdfghjklzxcvbnm"))
NORMAL = dict(zip(range(2,14), "1234567890-=")) | {15:"\t",26:"[",27:"]",39:";",40:"'",41:"`",43:"\\",51:",",52:".",53:"/",57:" "}
SHIFTED = dict(zip("1234567890-=[];'`\\,./", "!@#$%^&*()_+{}:\"~|<>?"))


class TextInput:
    def __init__(self):
        self.shift = set()
        self.caps = False

    def feed(self, code, value):
        if code in (42,54):
            if value:
                self.shift.add(code)
            else:
                self.shift.discard(code)
            return None
        if code == 58 and value == 1:
            self.caps = not self.caps
            return None
        if value not in (1,2):
            return None
        controls = {1:"back",14:"backspace",15:"tab",28:"enter",96:"enter",
                    103:"up",108:"down",105:"edit_left",106:"edit_right",102:"edit_home",107:"edit_end",111:"delete"}
        if code in controls:
            if value == 2 and code in (1,15,28,96):
                return None
            return controls[code]
        if code in LETTERS:
            text = LETTERS[code]
            return "text:" + (text.upper() if bool(self.shift) != self.caps else text)
        if code in NORMAL:
            text = NORMAL[code]
            return "text:" + (SHIFTED.get(text,text) if self.shift else text)
        return None

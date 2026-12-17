import unicodedata


# The MkII has one physical LCD but stores a left and a right pair of lines.
LCD_ROWS = {"left": (1, 3), "right": (2, 4)}
LCD_PREFIX = (0xF0, 0x00, 0x20, 0x29, 0x03, 0x03, 0x12, 0x00, 0x04, 0x00, 0x02)
LINE_WIDTH = 72
CELL_WIDTH = 9


def ascii_text(value):
    text = str(value).replace("−", "-").replace("∞", "inf").replace("…", "...")
    text = unicodedata.normalize("NFKD", text)
    return "".join(char for char in text if " " <= char <= "~")


def cells(values):
    return "".join(
        ascii_text(value)[: CELL_WIDTH - 1].center(CELL_WIDTH - 1) + " "
        for value in values
    )


class LCD:
    def __init__(self, send_midi):
        self._send_midi = send_midi
        self._lines = {}

    def reset(self):
        self._lines.clear()

    def render(self, side, top, bottom):
        for row, text in zip(LCD_ROWS[side], (top, bottom)):
            text_bytes = ascii_text(text)[:LINE_WIDTH].ljust(LINE_WIDTH).encode("ascii")
            if text_bytes != self._lines.get(row):
                message = LCD_PREFIX + (0x01, 0, row, 0x04) + tuple(text_bytes) + (0, 0xF7)
                self._send_midi(message)
                self._lines[row] = text_bytes

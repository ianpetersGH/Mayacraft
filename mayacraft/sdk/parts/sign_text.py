"""Sign text part: south-facing lettering in a compact 3-by-5 pixel font.

Accepts nonempty text containing uppercase A-Z, 0-9, spaces and .!?-:+.
Read from south (+z), left to right along +x. Each glyph is 3 by 5,
with one untouched column between glyphs. The layout minimum is (0,0,0),
with its bottom at y=0; drawn bounds may be inset by blank pixels.
Spaces retain full width, including leading/trailing spaces; all-space
text returns an empty canvas. Blank pixels remain untouched when stamped.
The material must be a self-supporting, non-fluid palette block.
"""

from mayacraft.sdk.canvas import Canvas

# Each digit is a 3-bit row mask, top to bottom; bit 2 is the leftmost pixel.
_FONT = dict(
    zip(
        "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 .!?-:+",
        (
            "25755 65656 34443 65556 74747 74744 34553 55755 72227 "
            "11152 55655 44447 57755 57775 25552 65644 25573 65655 "
            "34216 72222 55557 55552 55575 55255 55222 71247 "
            "75557 26227 71247 71217 55711 74617 34652 71122 25252 25316 "
            "00000 00002 22202 71202 00700 02020 02720"
        ).split(),
        strict=True,
    )
)


def sign_text(text: str, block: str) -> Canvas:
    """Draw 3-by-5 text facing south.

    Footprint:
        (4*len(text)-1) by 1, height 5; origin (0,0,0).

    Example:
        parts.sign_text("HI!", "red_wool")
    """
    if not isinstance(text, str) or not text:
        raise ValueError("sign_text requires nonempty text")
    unsupported = sorted(set(text) - _FONT.keys())
    if unsupported:
        raise ValueError(f"unsupported sign_text characters: {unsupported!r}")
    canvas = Canvas(4 * len(text) - 1, 1, 5)
    rows = [
        ".".join(f"{int(_FONT[char][row]):03b}" for char in text).replace("0", ".")
        for row in range(5)
    ]
    canvas.pixels(rows, 0, 0, 0, "xy", {"1": block})
    return canvas

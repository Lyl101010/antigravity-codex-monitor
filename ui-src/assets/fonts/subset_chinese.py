"""Refresh the offline panel labels from the Google Fonts Noto Sans SC variable TTF.

Run with fonttools[woff] and the upstream TTF path as the only argument.
Source: google/fonts at a85815a42757630ce188fdad368c2dfc444d4773, ofl/notosanssc.
"""
from pathlib import Path
import sys

from fontTools import subset
from fontTools.ttLib import TTFont


def main(source):
    destination = Path(__file__).resolve().parent
    ui = destination.parents[1]
    files = [ui / "build.mjs", *ui.glob("*.ts"), *ui.glob("*.css"),
             *(ui.parent / "plugin").rglob("*.py")]
    text = "".join(file.read_text(encoding="utf-8") for file in files)
    with TTFont(source, recalcTimestamp=False) as font:
        options = subset.Options()
        options.name_IDs += [0, 7, 8, 9, 13, 14]
        options.layout_features = ["*"]
        glyphs = subset.Subsetter(options=options)
        glyphs.populate(unicodes={ord(char) for char in text if ord(char) >= 0x3000})
        glyphs.subset(font)
        font.flavor = "woff2"
        font.save(destination / "noto-sans-sc-ui.woff2")


if __name__ == "__main__":
    main(sys.argv[1])

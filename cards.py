"""Share images for the Naismith Shield site (needs Pillow; update.py skips this if Pillow is missing).

make_main(path, holder_name, colour, lines)       the site's link preview, showing the current holder
make_team(path, team_name, colour, alt, headline, stats)   one preview per franchise, for its share page

Fonts and the crest live in cardkit/ (Big Shoulders and Public Sans, SIL Open Font License).
"""
import os
from PIL import Image, ImageDraw, ImageFont

KIT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'cardkit')
W, H = 1200, 630
NAVY, NAVY2, GOLD, WHITE, MUTED = (15, 30, 58), (26, 46, 85), (224, 176, 74), (243, 245, 249), (169, 182, 204)


def font(name, size):
    return ImageFont.truetype(os.path.join(KIT, name), size)


def rgb(hex_colour, default=(107, 118, 137)):
    try:
        h = hex_colour.strip().lstrip('#')
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    except (AttributeError, ValueError):
        return default


def fit(draw, text, name, start, max_w, min_size=60):
    size = start
    while size > min_size and draw.textlength(text, font=font(name, size)) > max_w:
        size -= 4
    return font(name, size)


def base(colour):
    im = Image.new('RGB', (W, H), NAVY)
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, 28, H], fill=colour)
    crest = Image.open(os.path.join(KIT, 'crest.png')).convert('RGBA').resize((52, 58), Image.LANCZOS)
    im.paste(crest, (84, 56), crest)
    d.text((152, 64), 'NAISMITH SHIELD', font=font('BigShoulders-ExtraBold.ttf', 40), fill=WHITE)
    d.text((W - 84, 74), "The NBA's lineal title", font=font('PublicSans-Regular.ttf', 24), fill=MUTED, anchor='ra')
    return im, d


def strip(d, colour):
    d.rectangle([84, H - 70, W - 84, H - 62], fill=colour)


def make_main(path, holder_name, colour, lines):
    c = rgb(colour)
    im, d = base(c)
    d.text((84, 170), 'Held right now by', font=font('PublicSans-SemiBold.ttf', 30), fill=GOLD)
    f = fit(d, holder_name.upper(), 'BigShoulders-ExtraBold.ttf', 168, W - 170)
    d.text((80, 210), holder_name.upper(), font=f, fill=WHITE)
    y = 210 + f.size + 26
    for ln in lines:
        d.text((84, y), ln, font=font('PublicSans-Regular.ttf', 32), fill=WHITE if ln is lines[0] else MUTED)
        y += 46
    strip(d, c)
    im.save(path, 'PNG')


def make_team(path, team_name, colour, alt, headline, stats):
    c = rgb(colour)
    im, d = base(c)
    f = fit(d, team_name.upper(), 'BigShoulders-ExtraBold.ttf', 150, W - 170)
    d.text((80, 160), team_name.upper(), font=f, fill=WHITE)
    y = 160 + f.size + 18
    d.text((84, y), headline, font=font('PublicSans-SemiBold.ttf', 32), fill=GOLD)
    x, y = 84, H - 230
    big, small = font('BigShoulders-ExtraBold.ttf', 84), font('PublicSans-Regular.ttf', 24)
    for value, label in stats:
        d.text((x, y), value, font=big, fill=WHITE)
        d.text((x, y + 96), label, font=small, fill=MUTED)
        x += max(d.textlength(value, font=big), d.textlength(label, font=small)) + 70
    strip(d, rgb(alt, c) if alt else c)
    im.save(path, 'PNG')

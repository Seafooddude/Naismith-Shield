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


def make_alert(path, holder_name, colour, old_colour, line2, line3, label='The shield has changed hands'):
    """1200x675 image for a Bluesky or X post: a change of holder, or the daily update (old_colour=None)."""
    w, h = 1200, 675
    c = rgb(colour)
    im = Image.new('RGB', (w, h), NAVY)
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, 28, h], fill=c)
    crest = Image.open(os.path.join(KIT, 'crest.png')).convert('RGBA').resize((52, 58), Image.LANCZOS)
    im.paste(crest, (84, 52), crest)
    d.text((152, 60), 'NAISMITH SHIELD', font=font('BigShoulders-ExtraBold.ttf', 40), fill=WHITE)
    d.text((84, 168), label, font=font('PublicSans-SemiBold.ttf', 34), fill=GOLD)
    f = fit(d, holder_name.upper(), 'BigShoulders-ExtraBold.ttf', 176, w - 170)
    d.text((80, 214), holder_name.upper(), font=f, fill=WHITE)
    y = 214 + f.size + 28
    d.text((84, y), line2, font=font('PublicSans-Regular.ttf', 34), fill=WHITE)
    d.text((84, y + 50), line3, font=font('PublicSans-Regular.ttf', 30), fill=MUTED)
    # hand-over strip: old holder's colour into the new holder's
    if old_colour:
        oc = rgb(old_colour, (107, 118, 137))
        d.rectangle([84, h - 72, 404, h - 62], fill=oc)
        d.polygon([(416, h - 77), (440, h - 67), (416, h - 57)], fill=GOLD)
        d.rectangle([452, h - 72, w - 84, h - 62], fill=c)
    else:
        d.rectangle([84, h - 72, w - 84, h - 62], fill=c)
    im.save(path, 'PNG')


# ---------------------------------------------------------------- Bluesky / X post images (2000x1125)
PW, PH = 2000, 1125


def _ink(c):
    """Readable text colour on a team colour."""
    lum = lambda v: (v / 255) / 12.92 if v / 255 <= 0.03928 else ((v / 255 + 0.055) / 1.055) ** 2.4
    L = 0.2126 * lum(c[0]) + 0.7152 * lum(c[1]) + 0.0722 * lum(c[2])
    return (20, 28, 43) if (L + 0.05) / 0.05 > 1.05 / (L + 0.05) else (255, 255, 255)


def _panel(colour, alt=None):
    """A team colour that stands out from the navy background: the alternate colour, or a lighter shade, if not."""
    far = lambda c: sum((a - b) ** 2 for a, b in zip(c, NAVY)) ** .5 >= 90
    c = rgb(colour)
    if far(c):
        return c
    if alt and far(rgb(alt)):
        return rgb(alt)
    return tuple(round(v + (255 - v) * .28) for v in c)


def _brand(im, d, x, y, size=64):
    crest = Image.open(os.path.join(KIT, 'crest.png')).convert('RGBA')
    ch = int(size * 1.35)
    crest = crest.resize((int(crest.width * ch / crest.height), ch), Image.LANCZOS)
    im.paste(crest, (x, y), crest)
    d.text((x + crest.width + 22, y + (ch - size) // 2 - 4), 'NAISMITH SHIELD', font=font('BigShoulders-ExtraBold.ttf', size), fill=WHITE)


def _fit_lines(d, text, name, start, max_w, min_size):
    size = start
    while size > min_size and d.textlength(text, font=font(name, size)) > max_w:
        size -= 4
    return font(name, size)


def make_change(path, new_name, new_short, new_colour, old_name, old_short, old_colour, score, when, ended, site='',
                new_alt=None, old_alt=None):
    """The shield changed hands: who took it, from whom, the score. Team colours carry the story on the right."""
    nc, oc = _panel(new_colour, new_alt), _panel(old_colour, old_alt)
    dist = lambda x, y: sum((p - q) ** 2 for p, q in zip(x, y)) ** .5
    if dist(oc, nc) < 80:                       # two similar colours (Rockets and Bulls): tell them apart
        for cand in (old_alt, new_alt):
            if cand and dist(_panel(cand), nc if cand == old_alt else oc) >= 80:
                if cand == old_alt:
                    oc = _panel(cand)
                else:
                    nc = _panel(cand)
                break
        else:
            oc = tuple(round(v * .55) for v in oc)
    im = Image.new('RGB', (PW, PH), NAVY)
    d = ImageDraw.Draw(im)
    left_w = 1240
    # right: the old holder's colour hands over to the new holder's
    d.rectangle([left_w, 0, PW, 300], fill=oc)
    d.rectangle([left_w, 300, PW, PH], fill=nc)
    pad = 70
    oi, ni = _ink(oc), _ink(nc)
    d.text((left_w + pad, 64), 'FROM', font=font('PublicSans-SemiBold.ttf', 38), fill=oi)
    f = _fit_lines(d, old_short.upper(), 'BigShoulders-ExtraBold.ttf', 150, PW - left_w - 2 * pad, 70)
    d.text((left_w + pad, 112), old_short.upper(), font=f, fill=oi)
    # arrow across the seam
    ax = left_w + pad
    d.polygon([(ax, 270), (ax + 60, 270), (ax + 30, 330)], fill=GOLD)
    d.text((left_w + pad, 380), 'TO', font=font('PublicSans-SemiBold.ttf', 38), fill=ni)
    f = _fit_lines(d, new_short.upper(), 'BigShoulders-ExtraBold.ttf', 230, PW - left_w - 2 * pad, 90)
    d.text((left_w + pad, 428), new_short.upper(), font=f, fill=ni)
    # left: the story
    _brand(im, d, 110, 90)
    d.text((110, 270), 'The shield has changed hands', font=font('PublicSans-SemiBold.ttf', 52), fill=GOLD)
    f = _fit_lines(d, new_name.upper(), 'BigShoulders-ExtraBold.ttf', 190, left_w - 200, 100)
    d.text((104, 340), new_name.upper(), font=f, fill=WHITE)
    y = 340 + f.size + 20
    d.text((110, y), f"beat the {old_name}", font=font('PublicSans-Regular.ttf', 54), fill=WHITE)
    d.text((104, y + 80), score, font=font('BigShoulders-ExtraBold.ttf', 250), fill=WHITE)
    d.text((110, PH - 200), when, font=font('PublicSans-Regular.ttf', 44), fill=MUTED)
    d.text((110, PH - 140), ended, font=font('PublicSans-Regular.ttf', 44), fill=MUTED)
    if site:
        d.text((PW - pad, PH - 70), site, font=font('PublicSans-SemiBold.ttf', 40), fill=ni, anchor='rs')
    im.save(path, 'PNG')


def make_morning(path, name, short, colour, day, defences, next_label, next_teams, next_when, how='', site='', alt=None):
    """Today's holder: the day of the reign big in the team's colour, the next defence underneath."""
    c = _panel(colour, alt)
    im = Image.new('RGB', (PW, PH), NAVY)
    d = ImageDraw.Draw(im)
    right_x = 1400
    d.rectangle([right_x, 0, PW, PH], fill=c)
    ci = _ink(c)
    d.text(((right_x + PW) // 2, 250), 'DAY', font=font('BigShoulders-ExtraBold.ttf', 120), fill=ci, anchor='ms')
    big = _fit_lines(d, str(day), 'BigShoulders-ExtraBold.ttf', 520, PW - right_x - 120, 200)
    d.text(((right_x + PW) // 2, 760), str(day), font=big, fill=ci, anchor='ms')
    d.text(((right_x + PW) // 2, 850), 'with the shield', font=font('PublicSans-SemiBold.ttf', 44), fill=ci, anchor='ms')
    _brand(im, d, 110, 90)
    d.text((110, 270), 'Holds the shield today', font=font('PublicSans-SemiBold.ttf', 52), fill=GOLD)
    f = _fit_lines(d, name.upper(), 'BigShoulders-ExtraBold.ttf', 200, right_x - 220, 100)
    d.text((104, 340), name.upper(), font=f, fill=WHITE)
    y = 340 + f.size + 30
    d.text((110, y), defences, font=font('PublicSans-SemiBold.ttf', 54), fill=WHITE)
    y += 80
    if how:
        d.text((110, y), how, font=font('PublicSans-Regular.ttf', 44), fill=MUTED)
        y += 66
    y = max(y + 30, 760)
    if next_label:
        d.text((110, y), next_label, font=font('PublicSans-SemiBold.ttf', 40), fill=GOLD)
        nf = _fit_lines(d, next_teams, 'PublicSans-SemiBold.ttf', 54, right_x - 220, 34)
        d.text((110, y + 56), next_teams, font=nf, fill=WHITE)
        if next_when:
            d.text((110, y + 56 + nf.size + 16), next_when, font=font('PublicSans-Regular.ttf', 44), fill=MUTED)
    if site:
        d.text((right_x - 70, PH - 70), site, font=font('PublicSans-SemiBold.ttf', 36), fill=MUTED, anchor='rs')
    im.save(path, 'PNG')

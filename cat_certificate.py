"""Print a single cat's adoption card. The caller owns all file and metadata I/O."""

from functools import lru_cache
from itertools import groupby
import math
import os
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from shift_preview import portrait


# All design coordinates below are in final pixels. Supersample curves and lettering.
_S = 2
_INK = '#593629'
_RUST = '#bd5031'
_PAPER = '#fff9eb'
_ORANGE = '#e47445'
_FONTS = Path(os.environ.get('WINDIR', 'C:/Windows')) / 'Fonts'
_ZH = ('msyhbd.ttc', 'simhei.ttf', 'msyh.ttc', 'Dengb.ttf', 'NotoSansSC-VF.ttf',
       'simsun.ttc', 'msjhbd.ttc', 'ARIALUNI.TTF')


def _box(*numbers):
    return tuple(round(v*_S) for v in numbers)


def _circle(x, y, r):
    return _box(x-r, y-r, x+r, y+r)


def _center(dest, layer, x, y, angle=0):
    if angle:
        layer = layer.rotate(angle, Image.Resampling.BICUBIC, expand=True)
    dest.paste(layer, (round(x*_S-layer.width/2), round(y*_S-layer.height/2)), layer)


@lru_cache(maxsize=16)
def _font(size, style):
    faces = {'title': ('simyou.ttf',) + _ZH, 'bold': _ZH,
             'latin': ('segoeuib.ttf', 'arialbd.ttf'),
             'emoji': ('seguiemj.ttf', 'seguisym.ttf') + _ZH}
    for face in faces[style]:
        path = _FONTS / face
        if path.is_file():
            try:
                return ImageFont.truetype(str(path), size*_S)
            except OSError:
                continue
    if style in ('title', 'bold'):
        return None
    return ImageFont.load_default(size=size*_S)


def _text(label, size, color, style='bold', stroke=0, max_width=None):
    """Size the actual ink, including mixed CJK, Latin and emoji in a pet name."""
    mask = Image.new('L', ((len(label)+2)*size*_S*2, 3*size*_S))
    draw = ImageDraw.Draw(mask)
    x = size*_S
    for emoji, letters in groupby(label, lambda c: ord(c) >= 0x1f000 or 0x2600 <= ord(c) <= 0x27bf):
        font = _font(size, 'emoji' if emoji else style) or _font(size, 'latin')
        run = ''.join(letters)
        draw.text((x, 2*size*_S), run, font=font, fill=255, stroke_width=round(stroke*_S),
                  anchor='ls')
        x += font.getlength(run)
    mask = mask.crop(mask.getbbox() or (0, 0, 1, 1))
    if max_width and mask.width > max_width*_S:
        mask = mask.resize((max_width*_S, max(1, round(mask.height*max_width*_S/mask.width))),
                           Image.Resampling.LANCZOS)
    label = Image.new('RGBA', mask.size, color)
    label.putalpha(mask)
    return label


def _paw(color):
    mark = Image.new('RGBA', _box(100, 100))
    draw = ImageDraw.Draw(mark)
    for x, y, rx, ry in [(16, 41, 10, 14), (37, 23, 11, 16), (64, 23, 11, 16),
                         (85, 41, 10, 14), (50, 64, 22, 21), (35, 75, 17, 16),
                         (65, 75, 17, 16)]:
        draw.ellipse(_box(x-rx, y-ry, x+rx, y+ry), color)
    return mark


def _spark(draw, x, y, r, color):
    points = []
    for i in range(41):
        a = math.tau*i/40
        points.append(_box(x+.78*r*math.cos(a)**3, y+r*math.sin(a)**3))
    draw.polygon(points, color)


def _heart(draw, x, y, r, color):
    points = []
    for i in range(41):
        a = math.tau*i/40
        dy = 13*math.cos(a)-5*math.cos(2*a)-2*math.cos(3*a)-math.cos(4*a)
        points.append(_box(x+r*math.sin(a)**3, y-r*dy/16))
    draw.polygon(points, color)


def _keycap(esc):
    """A pair of raised pastel keys, like the little keyboard under the cat's paws."""
    tile = Image.new('RGBA', _box(136, 115))
    draw = ImageDraw.Draw(tile)
    edge, side, top = ('#53897e', '#93caba', '#d8f0dc') if esc else ('#c7604b', '#ef9980', '#ffdfc8')
    draw.rounded_rectangle(_box(4, 12, 132, 110), 24*_S, side, edge, 4*_S)
    draw.rounded_rectangle(_box(9, 5, 127, 92), 22*_S, top, edge, 4*_S)
    draw.arc(_box(18, 14, 54, 50), 180, 275, '#fffdf7', 4*_S)
    if esc:
        _center(tile, _text('Esc', 36, edge, 'latin'), 68, 48)
    else:
        _heart(draw, 68, 45, 25, '#e56b54')
    return tile


def _seal():
    """A scalloped paw-print stamp with two paper ribbon tails."""
    stamp = Image.new('RGBA', _box(240, 255))
    draw = ImageDraw.Draw(stamp)
    red = '#d85e44'
    for side in (-1, 1):
        points = [(20, 163), (69, 151), (95, 233), (63, 221), (43, 249)]
        draw.polygon([_box(120+side*x, y) for x, y in points], red)
        draw.line([_box(120+side*40, 173), _box(120+side*58, 225)], '#ffad86', 4*_S)
    draw.ellipse(_circle(120, 108, 98), red)
    for i in range(26):
        a = math.tau*i/26
        draw.ellipse(_circle(120+93*math.cos(a), 108+93*math.sin(a), 14), red)
    draw.ellipse(_circle(120, 108, 90), '#fff1d7', '#ffc399', _S*4)
    draw.ellipse(_circle(120, 108, 80), outline=red, width=_S*2)
    _center(stamp, _paw(red), 120, 89)
    for x in (66, 174):
        _spark(draw, x, 122, 11, red)
    _center(stamp, _text('V C C', 23, red, 'latin'), 120, 153)
    return stamp


def _ticket():
    """Cut a notched, perforated paper ticket out of a peach gingham background."""
    card = Image.new('RGB', _box(1080, 1350), '#ffddbc')
    draw = ImageDraw.Draw(card, 'RGBA')
    for i in range(0, 1350, 80):
        draw.rectangle(_box(i, 0, i+40, 1350), '#f28a6638')
        draw.rectangle(_box(0, i, 1080, i+40), '#f28a6638')
    paper = Image.new('RGBA', card.size)
    draw = ImageDraw.Draw(paper)
    edge = '#b65b39'
    draw.rounded_rectangle(_box(53, 47, 1027, 1291), 62*_S, _PAPER, edge, 5*_S)
    draw.rounded_rectangle(_box(76, 70, 1004, 1268), 41*_S, outline='#efb383', width=2*_S)
    for x, direction in ((53, 1), (1027, -1)):
        # Break the inner hairline for a concentric arc around each ticket notch.
        start = -60 if direction == 1 else 120
        draw.line([_box(x+direction*23, 915), _box(x+direction*23, 995)], _PAPER, 6*_S)
        draw.arc(_circle(x, 955, 47), start, start+120, '#efb383', 2*_S)
        draw.ellipse(_circle(x, 955, 30), (0, 0, 0, 0), edge, 5*_S)
    draw.rectangle(_box(0, 900, 52, 1010), (0, 0, 0, 0))
    draw.rectangle(_box(1028, 900, 1080, 1010), (0, 0, 0, 0))
    for x in range(123, 960, 34):
        draw.rounded_rectangle(_box(x, 953, x+17, 957), 2*_S, '#da956b')
    card.paste('#d7875f', _box(0, 12, 1080, 1362), paper.getchannel('A'))
    card.paste(paper, mask=paper)
    return card


def make_certificate(data):
    """Return a 1080 × 1350 RGB keepsake using only the supplied cat."""
    card = _ticket()
    draw = ImageDraw.Draw(card)
    chinese = _font(60, 'bold') is not None
    _center(card, _text('A D O P T I O N    C E R T I F I C A T E', 23, _RUST, 'latin'), 540, 123)
    for sign in (-1, 1):
        draw.line([_box(540+sign*245, 123), _box(540+sign*335, 123)], '#eb9d6c', 3*_S)
        draw.ellipse(_circle(540+sign*335, 123, 5), _ORANGE)
        _center(card, _paw(_ORANGE), 540+sign*373, 240, sign*21)
    if chinese:
        stroke = 2.5 if _font(98, 'title').getname()[0] in ('YouYuan', '幼圆') else .5
        for i, char in enumerate('猫咪领养证', -2):
            x, y = 540+i*124, 218+5*i*i
            _center(card, _text(char, 98, '#ffcc91', 'title', stroke+2), x, y+7, -i*4)
            _center(card, _text(char, 98, _INK, 'title', stroke), x, y, -i*4)
    else:
        _center(card, _text('Keyboard Cat', 86, _INK, 'latin'), 540, 228)

    # The cat's body lies a little left of the full bounding box when the tail is long.
    cx = 540 if data['short'] else 571
    draw.ellipse(_circle(540, 613, 290), '#ffe3bb')
    draw.ellipse(_box(305, 868, 775, 915), '#edba8a')
    for x, y, size, color in [(257, 468, 41, '#f5a924'), (184, 524, 21, '#ff9860'),
                              (854, 772, 38, '#f5a924'), (921, 724, 18, '#f19e73'),
                              (687, 423, 24, '#fffcf1'), (311, 601, 20, '#fffaf1')]:
        _spark(draw, x, y, size, color)
    for x, y, r in [(168, 605, 7), (233, 823, 8), (774, 389, 7), (868, 625, 8)]:
        draw.ellipse(_circle(x, y, r), '#f69d6b')
    _center(card, _keycap(True), 209, 700, 14)
    _center(card, _keycap(False), 863, 509, -14)
    _center(card, portrait(data, _box(492, 587)), cx, 619)

    # Keep a dedicated name area so even a legacy, unusually long name clears the seal.
    name = ' '.join(data['name'][:128].split()) or ('小猫' if chinese else 'Cat')
    if len(name) > 20:
        name = name[:19]+'…'
    label = _text('我的名字' if chinese else 'MY NAME', 30, _RUST)
    _center(card, label, 137+label.width/(2*_S), 1027)
    name_label = _text(name, 68, _INK, max_width=578)
    w = name_label.width/_S
    draw.rounded_rectangle(_box(130, 1125, 144+w, 1142), 8*_S, '#ffdd93')
    _center(card, name_label, 137+w/2, 1104)
    promise = ('从今天起，陪你敲下每一个字。' if chinese else 'Together, one keystroke at a time.')
    message = _text(promise, 35, _INK, max_width=585)
    _center(card, message, 137+message.width/(2*_S), 1200)
    _center(card, _seal(), 849, 1115, -11)
    return card.resize((1080, 1350), Image.Resampling.LANCZOS)

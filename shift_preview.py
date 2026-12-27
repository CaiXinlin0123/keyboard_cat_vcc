"""Resting portraits for the shift picker and adoption certificates."""

from functools import lru_cache

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageTk

from cat_colors import PRESETS, is_rgb
from coat_painter import HEAD, LAYERS, SIZE, atlas, coat_outline, pixel, spline, texture


_WHITE = PRESETS['身体']['白色']
_BLACK = PRESETS['身体']['黑色']
_ORANGE = PRESETS['身体']['橘色']


def preset_base(key):
    """Match the fur under the pattern of a built-in or solid-colour cat."""
    if is_rgb(key):
        return key
    return {'tabby': '#94816b', 'tuxedo': _BLACK, 'tuxedo_white': _BLACK}.get(key, _WHITE)


@lru_cache(maxsize=4)
def _masks(short, zoom=1):
    ids = atlas(short_tail=short)

    def smooth(mask):
        if zoom == 1:
            return mask
        # Smooth the pixel steps of the small paint atlas at print size.
        size = tuple(n*zoom for n in SIZE)
        mask = mask.filter(ImageFilter.GaussianBlur(1.35)).resize(size, Image.Resampling.BICUBIC)
        return mask.point(lambda i: (i-128)*4+128)

    def parts(*names):
        indices = {LAYERS.index(name)+1 for name in names}
        return smooth(ids.point(lambda i: 255 if i in indices else 0))

    silhouette = ids.point(lambda i: 255 if i else 0)
    rim = ImageChops.invert(smooth(silhouette.filter(ImageFilter.MinFilter(7))))
    return (smooth(silhouette), rim, parts('tail'), parts('left', 'right'),
            parts('250', '528', 'left_paw', 'right_paw'))


def _coordinates(zoom):
    def xy(x, y):
        u, v = pixel(x, y)
        return u*zoom, v*zoom
    return xy


def _preset(image, key, base, masks, short):
    """Use the same coat coordinates and colour splits as the desktop pose."""
    _, _, tail, arms, paws = masks
    draw = ImageDraw.Draw(image)
    zoom = image.width // SIZE[0]
    xy = _coordinates(zoom)

    def patch(color, points):
        draw.polygon([xy(x, y) for x, y in spline(points)], fill=color)

    tuxedo = key in ('tuxedo', 'tuxedo_white')
    tabby = key in ('tabby', _ORANGE)
    stripe = '#af5628' if key == _ORANGE else '#493c34'
    spot = '#d98543' if key == 'ginger_white' else '#191919'
    if tuxedo:
        bib = ([(545,510),(551,650),(503,727),(389,794),(255,738),(213,634),(221,491)]
               if key == 'tuxedo_white' else
               [(526,489),(478,553),(389,596),(260,553),(221,485)])
        patch(_WHITE, HEAD[:21]+[(511,378)]+bib+[(244,368)]+HEAD[-6:])
        patch(base, HEAD[:18]+[(565,302),(545,313),(513,320),(475,316),(446,307),
                               (419,292),(402,264),(391,226),(379,203),(383,240),
                               (378,270),(362,300),(331,317),(294,327),(254,324),
                               (224,312)]+HEAD[-3:])
    elif key in ('calico', 'ginger_white'):
        patch(spot, [(229,207),(230,148),(241,103),(253,83),(271,86),(304,118),
                     (329,141),(355,136),(388,133),(383,174),(364,199),(359,246),
                     (341,276),(303,285),(277,303),(240,312),(215,299),(211,269)])
        patch('#e69a55', [(390,134),(417,135),(447,142),(476,108),(503,82),(520,82),
                          (539,111),(545,158),(545,215),(561,252),(564,288),(551,305),
                          (520,301),(487,279),(454,278),(427,260),(419,219),(402,208),
                          (408,182),(395,195)])
        patch('#e69a55', [(459,413),(511,395),(534,479),(487,450)])
        patch(spot, [(513,493),(542,455),(557,513),(530,522)])
        if key == 'ginger_white':
            patch('#e69a55', [(201,618),(227,536),(281,610),(259,662)])
            patch(spot, [(523,587),(581,554),(588,676),(553,641)])
    elif tabby:
        patch('#f4be83' if key == _ORANGE else '#c8b599',
              [(268,385),(495,385),(458,502),(379,605),(294,500)])
        patch(stripe, [(337,143),(354,155),(368,179),(386,151),(397,145),
                       (413,178),(435,148),(447,143),(426,190),(412,205),
                       (391,167),(368,205),(353,184)])
        for side in (-1, 1):
            for y, extent in ((276,167),(303,167),(458,151),(521,167),(589,184),(655,192)):
                x = 390+extent*side
                depth = 30 if y < 350 else 48
                patch(stripe, [(x,y-9),(x,y+14),(x-side*depth*2.4,y+depth),(x-side*36,y+3)])
    else:
        return

    image.paste({'calico': _BLACK, 'ginger_white': spot}.get(key, base), mask=tail)
    if not tuxedo:
        for a,b in [((606,690),(634,686)),((671,660),(688,635)),((715,599),(733,580))]:
            draw.line([xy(*a),xy(*b)], fill=stripe if tabby else '#e69a55', width=25*zoom)
    if not short and (tuxedo or tabby):
        draw.ellipse([xy(731,533),xy(810,598)], fill=_WHITE if tuxedo else stripe)
    # Merge neighbouring masks before compositing to avoid a hairline at the wrist.
    if key == 'tuxedo':
        image.paste(base, mask=arms)
        image.paste(_WHITE, mask=paws)
    else:
        image.paste(_WHITE if tuxedo else base, mask=ImageChops.add(arms, paws))


def preset_paint(key, short):
    """An editable pattern layer in paint-atlas coordinates, without facial details."""
    image = Image.new('RGBA', SIZE)
    masks = _masks(short)
    _preset(image, key, (0, 0, 0, 0), masks, short)
    image.putalpha(ImageChops.darker(image.getchannel('A'), masks[0]))
    return image


def portrait(data, size=(86, 104)):
    """Render a single cat without reading a Tk variable or changing the active pet."""
    key, short = data.get('preset'), data['short']
    base = preset_base(key) if key else data['base']
    zoom = 3 if size[0] > SIZE[0] or size[1] > SIZE[1] else 1
    xy = _coordinates(zoom)
    masks = _masks(short, zoom)
    silhouette, rim = masks[:2]
    image = Image.new('RGBA', silhouette.size, base)
    if key:
        _preset(image, key, base, masks, short)
    elif data.get('png'):
        try:
            paint = texture(data)
            if zoom > 1:
                paint = paint.resize(image.size, Image.Resampling.BICUBIC)
            image.alpha_composite(paint)
        except (OSError, TypeError, ValueError, SyntaxError, Image.DecompressionBombError):
            # A damaged saved PNG should not prevent opening the shift picker.
            pass

    ink = coat_outline(base) if not key or key == _BLACK else '#171717'
    image.paste(ink, mask=rim)
    draw = ImageDraw.Draw(image)
    for x, iris in ((316,data['left']),(459,data['right'])):
        draw.ellipse([xy(x-50,205),xy(x+50,287)], fill=iris, outline='#171717', width=3*zoom)
        draw.ellipse([xy(x-15,216),xy(x+15,276)], fill=data['pupil'])
    for start,end in ((301,230),(477,547)):
        for i in range(3):
            draw.line([xy(start,325+i*19),xy(end,334+i*32)], fill=ink, width=2*zoom)
    leg_ink = '#a6a69f' if key in (_BLACK, 'tuxedo') else ink
    for start,end in ((306,331),(458,447)):
        for side in (-1,1):
            draw.line([xy(start+side*52,609),xy(end+side*35,828)], fill=leg_ink, width=2*zoom)
        draw.arc([xy(end-36,793),xy(end+36,856)], 0, 180, fill=ink, width=2*zoom)
    image.putalpha(silhouette)
    # Recenter bobtails without changing the scale of the body.
    x0, _, x1, _ = silhouette.getbbox()
    offset = (x0+x1-image.width)//2
    image = image.crop((offset, 0, offset+image.width, image.height))
    return image.resize(size, Image.Resampling.LANCZOS)


def make_preview(colors, key, size=(86, 104)):
    record = next((item for k, _, item in colors.members() if k == key), None)
    left, right, pupil, short = colors.member_look(key)
    data = dict(record or {'preset': key, 'base': preset_base(key)})
    data.update(left=left, right=right, pupil=pupil, short=short)
    return ImageTk.PhotoImage(portrait(data, size), master=getattr(colors, 'root', None))

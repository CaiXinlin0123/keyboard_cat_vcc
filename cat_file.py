"""Exchange one VCC cat as UTF-8 JSON or a PNG certificate with the same data."""
import base64
import json
import os
from pathlib import Path
import struct
import tempfile
import unicodedata
import zlib

from PIL import Image, PngImagePlugin

from cat_colors import PRESETS, is_rgb
from coat_painter import SIZE, encode_texture, texture


_CARD_SIZE = (1080, 1350)
_KEY = 'VCCCat'
_TEXT_PREFIX = _KEY.encode('ascii') + b'\0'
_LAYER_LIMIT = 1024 * 1024  # Base64 characters. A noisy RGBA layer takes about 790k.
_JSON_LIMIT = 2 * _LAYER_LIMIT + 4096
_LIMITS = {'.vcccat': _JSON_LIMIT, '.png': 8 * 1024 * 1024}
_COLORS = ('left', 'right', 'pupil', 'base')
_FIELDS = {'name', *_COLORS, 'short', 'preset', 'png', 'underpaint', 'tail_version'}
_BAD_JSON = '文件损坏或不是小猫 VCC 导出的猫咪文件。'
_BAD_PNG = '证书或花色图片损坏，请重新导出。'


def clean_name(name):
    if not isinstance(name, str):
        raise ValueError('猫咪名字必须是文字。')
    name = name.strip()
    # Bound combining sequences before Unicode normalization.
    if len(name) > 80:
        raise ValueError('猫咪名字最多 20 个字符。')
    name = unicodedata.normalize('NFC', name)
    if not 1 <= len(name) <= 20 or not name.isprintable():
        raise ValueError('请给猫咪取一个 1～20 个字符的名字，不能包含换行或控制字符。')
    return name


def _png(raw, size):
    """Check the static 8-bit PNG subset written by VCC before decoding anything.

    Never inflate third-party metadata or hand it on to the paint editor.
    """
    if not raw.startswith(b'\x89PNG\r\n\x1a\n'):
        raise ValueError(_BAD_PNG)
    card = size == _CARD_SIZE
    offset, payload, previous = 8, None, None
    compressed, clean = bytearray(), bytearray()
    for index in range(256):
        if offset + 12 > len(raw):
            raise ValueError(_BAD_PNG)
        length, kind = struct.unpack_from('>I4s', raw, offset)
        end = offset + 12 + length
        if not kind.isalpha() or end > len(raw):
            raise ValueError(_BAD_PNG)
        if zlib.crc32(raw[offset+4:end-4]) != struct.unpack_from('>I', raw, end-4)[0]:
            raise ValueError(_BAD_PNG)
        body = raw[offset+8:end-4]
        if index == 0:
            if kind != b'IHDR' or length != 13:
                raise ValueError(_BAD_PNG)
            w, h, bits, mode, compression, method, interlace = struct.unpack('>IIBBBBB', body)
            if (w, h) != size:
                raise ValueError(f'图片尺寸不符，需为 {size[0]} × {size[1]} 像素。')
            if (bits, compression, method, interlace) != (8, 0, 0, 0) or mode not in (2, 6):
                raise ValueError(_BAD_PNG)
            stride = 1 + w * (4 if mode == 6 else 3)
            clean.extend(raw[:end])
        elif kind == b'IDAT':
            if compressed and previous != b'IDAT':
                raise ValueError(_BAD_PNG)
            compressed.extend(body)
            if not card:
                clean.extend(raw[offset:end])
        elif kind == b'IEND':
            if length or end != len(raw) or not compressed:
                raise ValueError(_BAD_PNG)
            clean.extend(raw[offset:end])
            break
        elif kind == b'tEXt' and card and body.startswith(_TEXT_PREFIX):
            if payload is not None or length > _JSON_LIMIT + len(_TEXT_PREFIX):
                raise ValueError('证书中的猫咪数据重复或过大。')
            payload = body[len(_TEXT_PREFIX):]
        elif not kind[:1].islower() or kind in (b'acTL', b'fcTL', b'fdAT'):
            raise ValueError(_BAD_PNG)
        offset, previous = end, kind
    else:
        raise ValueError('图片包含过多数据块。')

    if card and payload is None:
        raise ValueError('图片中没有猫咪数据。请使用导出的 PNG 证书原图，截图或压缩转发可能会丢失数据。')
    # Check the exact expanded length, including one filter byte per row. A
    # decoder may stop at the last row even if the stream is truncated or padded.
    inflater = zlib.decompressobj()
    try:
        rows = inflater.decompress(compressed, stride * h + 1)
    except zlib.error:
        raise ValueError(_BAD_PNG) from None
    if (len(rows) != stride * h or not inflater.eof or inflater.unused_data
            or max(rows[::stride]) > 4):
        raise ValueError(_BAD_PNG)
    return payload if card else clean


def _layer(value, version=2):
    if not isinstance(value, str) or not value or len(value) > _LAYER_LIMIT:
        raise ValueError('花色图层缺失、格式不正确或过大。')
    try:
        raw = base64.b64decode(value, validate=True)
    except ValueError:
        raise ValueError('花色图层编码损坏。') from None
    image = _png(raw, SIZE)
    try:
        # Reuse the editor's legacy tail repair, then save pixels only.
        paint = texture(dict(png=base64.b64encode(image), tail_version=version))
    except (OSError, ValueError, SyntaxError):
        raise ValueError(_BAD_PNG) from None
    return encode_texture(paint)


def _normalize(data):
    if not isinstance(data, dict):
        raise ValueError(_BAD_JSON)
    result = dict(name=clean_name(data.get('name')))
    for field in _COLORS:
        color = data.get(field)
        if not isinstance(color, str) or not is_rgb(color.lower()):
            raise ValueError('猫咪颜色无效，请使用 #rrggbb 格式。')
        result[field] = color.lower()
    short, preset = data.get('short'), data.get('preset')
    version = data.get('tail_version', 1)
    if type(short) is not bool or type(version) is not int or version not in (1, 2):
        raise ValueError('猫咪尾巴数据无效或版本不受支持。')
    result.update(short=short, preset=preset, png=None, underpaint=None, tail_version=2)
    if preset is not None:
        if not isinstance(preset, str) or preset not in PRESETS['身体'].values():
            raise ValueError('无法识别这只猫咪的预设花色。')
    else:
        result['png'] = _layer(data.get('png'), version)
        if data.get('underpaint') is not None:
            result['underpaint'] = _layer(data['underpaint'])
    return result


def _one_cat(pairs):
    data = dict(pairs)
    if len(pairs) != len(data) or data.keys() != _FIELDS:
        raise ValueError(_BAD_JSON)
    return data


def _version(number):
    if number not in ('1', '2'):
        raise ValueError(_BAD_JSON)
    return int(number)


def _limit(path):
    limit = _LIMITS.get(path.suffix.lower())
    if not limit:
        raise ValueError('请选择 .vcccat 猫咪文件或 .png 猫咪证书。')
    return limit


def read_cat(path):
    path = Path(path)
    limit = _limit(path)
    with path.open('rb') as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise ValueError('猫咪文件过大，请检查文件是否正确。')
    if path.suffix.lower() == '.png':
        raw = _png(raw, _CARD_SIZE)
    # This is a flat ten-field object. Only the 20-character name can add
    # punctuation. Bound array lengths and nesting before allocating JSON objects.
    if sum(raw.count(c) for c in (b'{', b'[', b',')) > 64:
        raise ValueError(_BAD_JSON)
    try:
        data = json.loads(raw.decode('utf-8'), object_pairs_hook=_one_cat,
                          parse_int=_version, parse_float=_version, parse_constant=_version)
    except (ValueError, RecursionError):
        raise ValueError(_BAD_JSON) from None
    return _normalize(data)


def write_cat(path, data, certificate=None):
    path = Path(path)
    limit = _limit(path)
    card = path.suffix.lower() == '.png'
    if card and (not isinstance(certificate, Image.Image) or certificate.mode != 'RGB'
                 or certificate.size != _CARD_SIZE):
        raise ValueError('导出证书需要一张 1080 × 1350 像素的 RGB 图片。')
    payload = json.dumps(_normalize(data), ensure_ascii=card, separators=(',', ':'))
    temp = tempfile.NamedTemporaryFile(dir=str(path.parent), delete=False)
    try:
        with temp:
            if card:
                # Uncompressed ASCII tEXt accommodates two noisy layers without
                # raising Pillow's per-chunk limit for compressed metadata.
                info = PngImagePlugin.PngInfo()
                info.add_text(_KEY, payload, zip=False)
                image = certificate.copy()
                image.info.clear()
                image.save(temp, 'PNG', pnginfo=info)
            else:
                temp.write(payload.encode('utf-8'))
            if temp.tell() > limit:
                raise ValueError('猫咪文件过大，无法导出。')
        os.replace(temp.name, path)
    except BaseException:
        Path(temp.name).unlink(missing_ok=True)
        raise

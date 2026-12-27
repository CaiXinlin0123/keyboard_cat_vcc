"""Local profile checks. Return only fixed diagnostic phrases, never profile contents."""
import json
import os
from pathlib import Path
import re
import stat
from tempfile import NamedTemporaryFile


# Match CatColors' load-time fallbacks. Absent keys are valid in an older save.
_RANGES = {'size_percent': (50, 175, 100), 'brightness_percent': (50, 150, 100),
           'transparency_percent': (0, 90, 0)}
_CHOICES = {'performance_mode': ('balanced', 'eco', 'smooth'),
            'floating_style': ('black', 'white', 'text', 'bubble', 'custom', 'keycap')}
_OBJECTS = ('身体', '瞳孔', '眼睛', '鼠标', 'palettes', 'palette_history',
            'member_names', 'member_looks', 'shifts', 'themes')


def _unique(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError('duplicate fields')
    return data


def _invalid_number(value):
    raise ValueError('invalid number')


def _read(path, source):
    try:
        selected = path
        try:
            raw = path.read_bytes()
        except FileNotFoundError:
            if source is None or source == path:
                raise
            selected = source
            raw = selected.read_bytes()
    except FileNotFoundError:
        return '首次未保存', None
    except OSError:
        return '存档无法读取', None
    try:
        data = json.loads(raw.decode('utf-8'), object_pairs_hook=_unique, parse_constant=_invalid_number)
    except (ValueError, RecursionError):
        return '存档格式损坏', None
    if not isinstance(data, dict) or any(not isinstance(data.get(k, {}), dict) for k in _OBJECTS):
        return '存档结构异常', None
    drawings = data.get('drawings', [])
    if not isinstance(drawings, list) or any(
            not isinstance(item, dict) or not isinstance(item.get('name'), str)
            or not isinstance(item.get('png'), str) or not isinstance(item.get('base'), str)
            or not re.fullmatch(r'#[0-9a-f]{6}', item['base']) for item in drawings):
        return '存档结构异常', None
    fixes = {}
    for key, (low, high, default) in _RANGES.items():
        value = data.get(key, default)
        if type(value) is not int or not low <= value <= high:
            fixes[key] = default
    for key, values in _CHOICES.items():
        if data.get(key, values[0]) not in values:
            fixes[key] = values[0]
    # Leave unexpected nested records untouched, even for a familiar field.
    if any(isinstance(data[key], (dict, list)) for key in fixes):
        return '存档结构异常', None
    status = '正常' if selected == path else '沿用旧版'
    return status, (selected, raw, data, fixes)


def _write_probe(path):
    # Try replacement as well as creation, without opening any user file for writing.
    scratch = []
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.is_symlink():
            return '存档为链接'
        if path.exists() and (not path.is_file() or not path.stat().st_mode & stat.S_IWRITE):
            return '存档只读'
        for content in (b'1', b'2'):
            with NamedTemporaryFile(dir=str(path.parent), delete=False) as f:
                scratch.append(Path(f.name))
                f.write(content)
        scratch[1].replace(scratch[0])
        if scratch[0].read_bytes() == b'2':
            return '正常'
    except OSError:
        pass
    finally:
        for item in scratch:
            try:
                item.unlink()
            except OSError:
                pass
    return '无法写入或替换'


def inspect_profile(path, source=None):
    status, result = _read(path, source)
    count = len(result[3]) if result else 0
    return ('%d 项设置异常' % count if count else status), _write_probe(path), count


def repair_profile(path, source=None):
    status, result = _read(path, source)
    if result is None:
        return status + '，未改动'
    selected, original, data, fixes = result
    if not fixes:
        return '存档无需修复'
    if _write_probe(path) != '正常':
        return '存档无法写入，未改动'
    temp = None
    try:
        data.update(fixes)
        encoded = json.dumps(data, ensure_ascii=False, allow_nan=False).encode('utf-8')
        # A backup cannot collide with the pet's .tmp file or an earlier backup.
        with NamedTemporaryFile(dir=str(path.parent), prefix=path.name + '.',
                                suffix='.bak', delete=False) as backup:
            backup.write(original)
            backup.flush()
            os.fsync(backup.fileno())
        with NamedTemporaryFile(dir=str(path.parent), delete=False) as f:
            temp = Path(f.name)
            f.write(encoded)
            f.flush()
            os.fsync(f.fileno())
        if selected.read_bytes() != original:
            return '存档已变化，请重新检查'
        if selected == path:
            temp.replace(path)
        elif os.name == 'nt':
            # Windows rename fails if another copy created the test save in the meantime.
            temp.rename(path)
        else:
            os.link(temp, path)
        return '已备份并修复 %d 项设置' % len(fixes)
    except (OSError, ValueError, RecursionError):
        return '存档修复失败，原件保留'
    finally:
        if temp is not None:
            try:
                temp.unlink()
            except OSError:
                pass

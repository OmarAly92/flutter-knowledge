import argparse
import re
import sys
from collections import Counter
from pathlib import Path

CLASS = re.compile(r'^(?:abstract |final |sealed |base )*class (\w+)(?:[^{;]*?\bextends (\w+))?[^{;]*\{', re.M)
GETTER = re.compile(r'\b(Color|double|BorderRadius(?:Geometry)?|TextStyle|List<BoxShadow>)\??\s+get\s+(\w+)\s*(?:=>\s*([^;]*);|\{\s*return\s+([^;]*);)', re.S)
SHADOWS = re.compile(r'\bList<BoxShadow>\??\s+(?:get\s+)?(\w+)\s*(?:\([^)]*\))?\s*(?:=>\s*([^;]*);|\{\s*return\s+([^;]*);)', re.S)
FIELD = re.compile(r'\bstatic const (?:Color |double |String )?(\w+)\s*=\s*([^;]*);', re.S)
FAMILY = re.compile(r'\bfontFamily:\s*(?:\w+\s*\?\?\s*)?([\w.]+|\'[^\']+\')')
USE = re.compile(r'\b(skin|space|radius|text|elevation)\s*\.\s*(\w+)')
COMMENT = re.compile(r'^\s*//.*$', re.M)
NUMBER = r'-?(?:\d+(?:\.\d+)?|\.\d+)'
WEIGHTS = {'thin': 100, 'extralight': 200, 'light': 300, 'regular': 400, 'normal': 400, 'medium': 500, 'semibold': 600, 'bold': 700, 'extrabold': 800, 'black': 900}
MATERIAL = {'Colors.white': '#ffffffff', 'Colors.black': '#000000ff', 'Colors.transparent': '#00000000'}
PILL = 500
ROLES = {'text': {'text', 'foreground', 'label', 'ink', 'hint', 'placeholder', 'icon', 'on'}, 'line': {'border', 'divider', 'outline', 'stroke', 'line'}, 'fill': {'background', 'surface', 'fill', 'container', 'canvas', 'track', 'bg', 'card', 'sheet', 'scaffold'}}
MOST_NAMED = 2


def number(text):
    parts = re.fullmatch(rf'\s*({NUMBER})\s*(?:/\s*({NUMBER}))?\s*', text or '')
    return None if not parts else float(parts[1]) / float(parts[2]) if parts[2] else float(parts[1])


def argument(name, call):
    found = re.search(rf'\b{name}:\s*({NUMBER}(?:\s*/\s*{NUMBER})?)', call)
    return number(found[1]) if found else None


class Skin:
    def __init__(self, own, base, constants, is_dark):
        self.slots, self.constants, self.is_dark = {**base, **own}, constants, is_dark

    def color(self, code, depth=0):
        code = re.sub(r'^\s*const\s+', '', code.strip())
        if depth > 8:
            return None
        if code in MATERIAL:
            return MATERIAL[code]
        choice = re.fullmatch(r'themeMode\s*==\s*ThemeMode\.(dark|light)\s*\?(.*?):(.*)', code, re.S)
        if choice:
            return self.color(choice[2] if (choice[1] == 'dark') == self.is_dark else choice[3], depth + 1)
        plain = re.fullmatch(r'Color\(\s*0x([0-9a-fA-F]{8})\s*,?\s*\)', code)
        if plain:
            return f'#{plain[1][2:]}{plain[1][:2]}'.lower()
        faded = re.fullmatch(rf'(.*?)\s*\.(?:withValues\(\s*alpha:\s*({NUMBER})\s*,?\s*\)|withOpacity\(\s*({NUMBER})\s*\))', code, re.S)
        if faded:
            under = self.color(faded[1], depth + 1)
            return under and f'{under[:7]}{round(float(faded[2] or faded[3]) * 255):02x}'
        next_code = self.slots.get(code) or self.constants.get(code)
        return self.color(next_code, depth + 1) if next_code else None


class ProjectTokens:
    @classmethod
    def near(cls, folder):
        for root in (folder, *folder.parents):
            if (root / 'pubspec.yaml').is_file():
                return cls(root) if (root / 'lib/core/theme/app_tokens.dart').is_file() else None
        return None

    def __init__(self, root):
        self.root = root
        self.getters, self.shadows, constants, parents, dark, family = {}, {}, {}, {}, {}, None
        for path in sorted((root / 'lib/core/theme').rglob('*.dart')):
            text = COMMENT.sub('', path.read_text(encoding='utf-8', errors='replace'))
            found = list(CLASS.finditer(text))
            for at, one in enumerate(found):
                body = text[one.end():found[at + 1].start() if at + 1 < len(found) else len(text)]
                self.getters[one[1]] = {name: (kind, short or long) for kind, name, short, long in GETTER.findall(body)}
                constants.update({f'{one[1]}.{name}': value for name, value in FIELD.findall(body)})
                self.shadows.update({name: short or long for name, short, long in SHADOWS.findall(body)} if one[1] == 'AppElevation' else {})
                family = family or FAMILY.search(body)
                parents[one[1]] = one[2]
                dark[one[1]] = bool(re.search(r'themeMode\s*=>\s*ThemeMode\.dark', body))
        self.constants = constants
        fonts = re.search(r'^\s+-\s+family:\s*(.+?)\s*$', (root / 'pubspec.yaml').read_text(encoding='utf-8', errors='replace'), re.M)
        self.family = (family and self.word(family[1])) or next((self.word(value) for name, value in constants.items() if re.match(r'AppFonts?\.', name)), '') or (fonts[1].strip('"\'') if fonts else '')
        colors = lambda name: {slot: code for slot, (kind, code) in self.getters.get(name, {}).items() if kind == 'Color'}
        skins = {name: Skin(colors(name), colors('AppSkin'), constants, dark[name]) for name, parent in parents.items() if parent == 'AppSkin'}
        is_written = lambda name, skin: 2 * sum(skin.color(slot) is not None for slot in colors(name)) > len(colors(name))
        self.skins = {name: skin for name, skin in skins.items() if is_written(name, skin)}
        self.used = Counter()
        for path in (root / 'lib').rglob('*.dart'):
            if 'lib/core/theme/' not in path.as_posix() and not path.name.endswith('.g.dart'):
                self.used.update(USE.findall(path.read_text(encoding='utf-8', errors='replace')))
        self.colors, self.skin, self.usual = {}, '', ''

    def word(self, code):
        value = self.constants.get(code, code).strip()
        return value.strip('\'"') if value[:1] in '\'"' else ''

    def drawn_in(self, colors, usual=''):
        self.usual = usual
        shown = {name: {slot: skin.color(slot) for slot in skin.slots} for name, skin in self.skins.items()}
        self.skin = max(shown, key=lambda name: (len(set(colors) & {plain(value) for value in shown[name].values() if value}), not self.skins[name].is_dark), default='')
        self.colors = {slot: plain(value) for slot, value in shown.get(self.skin, {}).items() if value}
        return self

    def best(self, group, names, kind=''):
        order = lambda name: (self.fits(name, kind), -self.used[(group, name)], len(name))
        return sorted(names, key=order)[:MOST_NAMED]

    def fits(self, name, kind):
        role = role_of(name)
        return 0 if not kind or role == kind else 2 if role else 1

    def color(self, value, kind=''):
        found = self.best('skin', [slot for slot, known in self.colors.items() if known == value], kind)
        for name, skin in () if found else self.skins.items():
            slots = [slot for slot in skin.slots if name != self.skin and skin.color(slot) and plain(skin.color(slot)) == value]
            if slots:
                return [f'{slot} of {name}' for slot in self.best('skin', slots, kind)]
        return found

    def space(self, value):
        return self.best('space', [name for name, (kind, code) in self.getters.get('AppSpacing', {}).items() if kind == 'double' and number(code) == value])

    def radii(self):
        getters = self.getters.get('AppRadius', {})
        size = lambda code: number(code) if number(code) is not None else number(getters.get(code.strip(), ('', ''))[1])
        def corners(code, depth=0):
            code = code.strip()
            if code in getters and depth < 5:
                return corners(getters[code][1], depth + 1)
            whole = re.fullmatch(r'(?:const\s+)?BorderRadius\.(?:circular|all)\(\s*(?:Radius\.circular\()?\s*([\w.]+)\s*\)?\s*,?\s*\)', code)
            upper = re.fullmatch(r'(?:const\s+)?BorderRadius\.(?:vertical|only)\(\s*top(?:Left)?:\s*(?:const\s+)?Radius\.circular\(\s*([\w.]+)\s*\)\s*,?\s*(?:topRight:\s*(?:const\s+)?Radius\.circular\(\s*\1\s*\)\s*,?\s*)?\)', code)
            return size(whole[1]) if whole else (size(upper[1]),) if upper else None
        shapes = {name: corners(code) for name, (kind, code) in getters.items() if kind.startswith('BorderRadius')}
        return shapes, {name: number(code) for name, (kind, code) in getters.items() if kind == 'double'}

    def radius(self, value):
        alike = lambda one: one is not None and not isinstance(one, tuple) and (one == value or min(one, value) >= PILL)
        corners, sizes = ([name for name, size in some.items() if alike(size)] for some in self.radii())
        return self.best('radius', corners) or self.best('radius', sizes)

    def upper_radius(self, value):
        return self.best('radius', [name for name, size in self.radii()[0].items() if size == (value,)])

    def text(self, size, weight, spacing=0, line=None, font=''):
        known = {bare(self.family_in(code)) for _, code in self.getters.get('AppTypography', {}).values()}
        wanted = bare(font or self.usual)
        wanted = wanted if font or wanted in known else bare(self.family)
        found, near = [], []
        for name, (kind, code) in self.getters.get('AppTypography', {}).items():
            own = re.search(rf'(?:\(|fontSize:)\s*({NUMBER})', code) if kind == 'TextStyle' else None
            named = re.search(r'\bFontWeight\w*\.(\w+)', code)
            if not own or float(own[1]) != size or not named:
                continue
            heavy = int(named[1][1:]) if re.fullmatch(r'w\d00', named[1]) else WEIGHTS.get(named[1].lower())
            tracking, letters, height = argument('tracking', code), argument('letterSpacing', code), argument('height', code)
            apart = letters if letters is not None else (tracking or 0) * size
            if heavy != weight or abs(apart - spacing) >= 0.03 or bare(self.family_in(code)) != wanted:
                continue
            is_same = height is None if line is None else height is not None and abs(height * size - line) < 0.6
            (found if is_same else near).append(name)
        return self.best('text', found) or [f'{name} but for the line height' for name in self.best('text', near)[:1]]

    def family_in(self, code):
        own = re.search(r"\b(?:family|fontFamily):\s*([\w.]+|'[^']+')", code)
        return (self.word(own[1]) if own else '') or self.family

    def shadow(self, across, down, blur, spread, color):
        for name, skin in sorted(self.skins.items(), key=lambda pair: pair[0] != self.skin):
            found = self.best('elevation', [shadow for shadow, code in self.shadows.items() if drawn_by(code, skin) == ((across, down), blur, spread, color)])
            if found:
                return found if name == self.skin else [f'{shadow} of {name}' for shadow in found]
        return []


def drawn_by(code, skin):
    offset = re.search(rf'Offset\(\s*({NUMBER})\s*,\s*({NUMBER})\s*\)', code)
    soft, wide = (re.search(rf'{part}:\s*(?:\w+\(\s*)?({NUMBER})', code) for part in ('blurRadius', 'spreadRadius'))
    ink = re.search(r'color:\s*(?:\(?\s*\w+\s*\?\?\s*)?_?(?:skin\.)?(\w+(?:\([^()]*\))?(?:\.with\w+\([^()]*\))?)(\))?(\.with\w+\([^()]*\))?', code)
    color = skin.color(ink[1] + (ink[3] or '')) if ink else None
    if code.count('BoxShadow(') != 1 or not soft or not color:
        return None
    return (float(offset[1]), float(offset[2])) if offset else (0, 0), float(soft[1]), float(wide[1]) if wide else 0, plain(color)


def role_of(name):
    words = [word.lower() for word in re.findall(r'[A-Z]?[a-z]+|[A-Z]+(?![a-z])', name)]
    if words[:1] == ['on']:
        return 'text'
    return next((role for word in reversed(words) for role, known in ROLES.items() if word in known and word != 'on'), '')


def bare(family):
    return re.sub(r'[\W_]+', '', family).lower()


def plain(color):
    return color[:7] if color.endswith('ff') and len(color) == 9 else color


def style_of(code, family):
    size = re.search(rf'(?:\(|fontSize:)\s*({NUMBER})', code)
    named = re.search(r'\bFontWeight\w*\.(\w+)', code)
    if not size or not named:
        return None
    heavy = named[1][1:] if re.fullmatch(r'w\d00', named[1]) else WEIGHTS.get(named[1].lower(), 400)
    tracking, letters, height = argument('tracking', code), argument('letterSpacing', code), argument('height', code)
    line = 'normal' if height is None else f'{height:.3g}'
    spacing = f' letter-spacing: {letters:g}px;' if letters else f' letter-spacing: {tracking:g}em;' if tracking else ''
    font = f"'{family}', var(--fontFamily)" if family else 'var(--fontFamily)'
    return f'font: {heavy} {float(size[1]):g}px/{line} {font};{spacing}'


def sheet_of(tokens, least):
    wanted = lambda group, names: sorted((name for name in names if tokens.used[(group, name)] >= least), key=lambda name: (-tokens.used[(group, name)], name))
    lines = [f'/* The tokens of this app, by the names its code uses, the most used first */']
    for index, (name, skin) in enumerate(sorted(tokens.skins.items(), key=lambda pair: pair[1].is_dark)):
        place = ':root' if index == 0 else f'[data-skin="{name.removesuffix("Skin").lower()}"]'
        known = {slot: skin.color(slot) for slot in wanted('skin', skin.slots)}
        lines += [f'{place} {{', *(f'  --{slot}: {plain(color)};' for slot, color in known.items() if color), '}']
    sizes = {name: number(code) for name, (kind, code) in tokens.getters.get('AppSpacing', {}).items() if kind == 'double' and number(code) is not None}
    corners = {name: f'{size[0]:g}px {size[0]:g}px 0 0' if isinstance(size, tuple) else f'{size:g}px' for name, size in tokens.radii()[0].items() if size not in (None, (None,))}
    lines += [':root {', f"  --fontFamily: {repr(tokens.family) + ', ' if tokens.family else ''}sans-serif;", *(f'  --space-{name}: {sizes[name]:g}px;' for name in wanted('space', sizes))]
    lines += [*(f'  --radius-{name}: {corners[name]};' for name in wanted('radius', corners)), '}']
    styles = {name: style_of(code, tokens.family_in(code) if tokens.family_in(code) != tokens.family else '') for name, (kind, code) in tokens.getters.get('AppTypography', {}).items() if kind == 'TextStyle'}
    lines += [f'.text-{name} {{ {styles[name]} }}' for name in wanted('text', styles) if styles[name]]
    return '\n'.join(lines)


def main():
    parser = argparse.ArgumentParser(description='Print the tokens of a Flutter project as CSS, so that a new design uses the names and values the app has.')
    parser.add_argument('--project', type=Path, default=Path('.'))
    parser.add_argument('--least', type=int, default=3, help='Leave out what the code uses less often. 3 by default')
    args = parser.parse_args()
    tokens = ProjectTokens.near(args.project.resolve())
    if not tokens:
        sys.exit('This project has no lib/core/theme/app_tokens.dart to read.')
    print(sheet_of(tokens, args.least))


if __name__ == '__main__':
    main()

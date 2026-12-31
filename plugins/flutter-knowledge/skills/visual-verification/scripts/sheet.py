import argparse
import io
import re
import subprocess
import sys
from pathlib import Path

try:
    from PIL import Image, ImageChops, ImageDraw, ImageFont
except ImportError:
    print('error: install Pillow first: python3 -m pip install --user pillow', file=sys.stderr)
    sys.exit(2)

KINDS = {'.png', '.jpg', '.jpeg', '.webp'}
LARGEST = 1900
WIDTHS = ((3, 585), (8, 415))
LEAST_WIDE = 300
GAP = 16
TITLE = 26
GROUND, INK, MARK, LINE = (236, 236, 239), (24, 24, 27), (255, 45, 85), (190, 190, 196)
CELL = 24
LEAST = 2
MANNER = {'golden', 'test', 'png', 'light', 'dark', 'ar', 'en', 'rtl', 'ltr', 'large', 'small', 'text', 'phone', 'tablet', 'skin', 'screen', 'default', 'usual', 'arabic', 'english'}


def git(folder, *args):
    done = subprocess.run(['git', '-C', str(folder), *args], capture_output=True)
    return done.stdout if done.returncode == 0 else None


def listed(folder, command, *args):
    return [name for name in (git(folder, command, '-z', *args) or b'').decode().split('\0') if name]


def changed(folder):
    top = Path((git(folder, 'rev-parse', '--show-toplevel') or b'').decode().strip() or folder)
    names = listed(folder, 'diff', '--name-only', '--diff-filter=d', '--no-renames', 'HEAD', '--', '.')
    fresh = [str((folder / name).resolve().relative_to(top.resolve())) for name in listed(folder, 'ls-files', '--others', '--exclude-standard', '--', '.')]
    return [top / name for name in dict.fromkeys([*names, *fresh]) if Path(name).suffix.lower() in KINDS]


def pictures(paths):
    found = []
    for path in paths:
        if path.is_dir():
            found += sorted(one for one in path.rglob('*') if one.suffix.lower() in KINDS and 'failures' not in one.relative_to(path).parts)
        elif path.is_file():
            found.append(path)
        else:
            sys.exit(f'Not found: {path}')
    return list(dict.fromkeys(found))


def opened(source):
    return Image.open(source).convert('RGB')


def before(path):
    data = git(path.resolve().parent, 'show', f'HEAD:./{path.name}')
    return opened(io.BytesIO(data)) if data else None


def words(path):
    return set(re.findall(r'[^\W_]+', re.sub(r'(?<=[a-z])(?=[A-Z])', ' ', path.stem).lower()))


def partner(path, folder):
    others = pictures([folder])
    same = [one for one in others if one.stem.lower() == path.stem.lower()]
    of_a_screen = words(path) - MANNER
    shared = lambda one: len((words(one) - MANNER) & of_a_screen) / max(1, len((words(one) - MANNER) | of_a_screen))
    near = max(others, key=lambda one: (shared(one), len(words(one) & words(path)) / max(1, len(words(one) | words(path)))), default=None)
    return same[0] if same else near if near and shared(near) >= 0.5 else None


def places(one, other):
    if one is None or other is None or one.size != other.size:
        return []
    red, green, blue = ImageChops.difference(one, other).split()
    away = ImageChops.lighter(ImageChops.lighter(red, green), blue).point(lambda value: 255 if value > LEAST else 0)
    small = away.resize((max(1, one.width // CELL), max(1, one.height // CELL)), Image.BOX).point(lambda value: 255 if value > 0 else 0)
    cells = {(x, y) for y in range(small.height) for x in range(small.width) if small.getpixel((x, y))}
    found = []
    while cells:
        waiting = [cells.pop()]
        box = [waiting[0][0], waiting[0][1], waiting[0][0], waiting[0][1]]
        while waiting:
            x, y = waiting.pop()
            box = [min(box[0], x), min(box[1], y), max(box[2], x), max(box[3], y)]
            for near in ((x + dx, y + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)):
                if near in cells:
                    cells.remove(near)
                    waiting.append(near)
        scale = one.width / small.width, one.height / small.height
        found.append((box[0] * scale[0], box[1] * scale[1], (box[2] + 1) * scale[0], (box[3] + 1) * scale[1]))
    return found


def font(size):
    try:
        return ImageFont.load_default(size)
    except TypeError:
        return ImageFont.load_default()


def fitted(text, face, width):
    while text and face.getlength(text) > width:
        text = text[:-2].rstrip() + '…' if len(text) > 2 else ''
    return text


class Row:
    def __init__(self, title, parts, marks):
        self.title, self.parts, self.marks = title, parts, marks


def rows_of(args):
    folder = Path.cwd()
    found = changed(folder) if args.changed else pictures(args.pictures)
    rows, alone = [], []
    for path in found:
        now = opened(path)
        parts, marks = [('', now)], []
        if args.changed or args.before:
            old = before(path)
            parts = [('before', old), ('now', now)] if old else [('new', now)]
            marks = places(old, now)
            if args.before and old and not marks and old.size == now.size:
                continue
        elif args.beside:
            design = partner(path, args.beside)
            if not design:
                alone.append(path.stem)
                continue
            parts = [('design' if design.stem.lower() == path.stem.lower() else f'design {design.stem}', opened(design)), ('app', now)]
        rows.append(Row(path.stem, parts, marks))
    return rows, alone


def drawn(row, width, crop, scale, face):
    cells = []
    for name, picture in row.parts:
        area = tuple(int(round(edge * scale)) for edge in (crop[0], crop[1], crop[0] + crop[2], crop[1] + crop[3])) if crop else (0, 0, *picture.size)
        shown = picture.crop(area)
        size = max(1, round(shown.width * min(1 if not crop else 4, width / shown.width))), max(1, round(shown.height * min(1 if not crop else 4, width / shown.width)))
        shown = shown.resize(size, Image.LANCZOS)
        pen = ImageDraw.Draw(shown)
        for left, top, right, bottom in row.marks[:12]:
            ratio = shown.width / (area[2] - area[0])
            pen.rectangle([(left - area[0]) * ratio - 2, (top - area[1]) * ratio - 2, (right - area[0]) * ratio + 2, (bottom - area[1]) * ratio + 2], outline=MARK, width=2)
        cells.append((name, shown))
    height = max(shown.height for _, shown in cells)
    tile = Image.new('RGB', (len(cells) * (width + 4) - 4, height + TITLE), GROUND)
    pen = ImageDraw.Draw(tile)
    label = ' · '.join(part for part in (row.title, ' | '.join(name for name, _ in cells if name)) if part)
    pen.text((0, 3), fitted(label, face, tile.width), fill=INK, font=face)
    for at, (_, shown) in enumerate(cells):
        left = at * (width + 4)
        tile.paste(shown, (left, TITLE))
        pen.rectangle([left, TITLE, left + shown.width - 1, TITLE + shown.height - 1], outline=LINE)
    return tile


def sheets(tiles):
    found, lines, line, across = [], [], [], GAP
    for tile in tiles:
        if line and across + tile.width + GAP > LARGEST:
            lines.append(line)
            line, across = [], GAP
        line.append(tile)
        across += tile.width + GAP
    lines += [line] if line else []
    page, down = [], GAP
    for line in lines:
        height = max(tile.height for tile in line)
        if page and down + height + GAP > LARGEST:
            found.append(page)
            page, down = [], GAP
        page.append((down, line))
        down += height + GAP
    return [*found, *([page] if page else [])]


def painted(page):
    width = max(sum(tile.width + GAP for tile in line) + GAP for _, line in page)
    height = max(down + max(tile.height for tile in line) + GAP for down, line in page)
    sheet = Image.new('RGB', (width, height), GROUND)
    for down, line in page:
        across = GAP
        for tile in line:
            sheet.paste(tile, (across, down))
            across += tile.width + GAP
    return sheet


def main():
    parser = argparse.ArgumentParser(description='Put several pictures on one sheet, each with its name, small enough to read at once.')
    parser.add_argument('pictures', nargs='*', type=Path, help='Pictures or folders of them')
    parser.add_argument('--changed', action='store_true', help='Every picture that git calls changed or new here, before and now')
    parser.add_argument('--before', action='store_true', help='Each of the given pictures beside its last commit, with the places marked')
    parser.add_argument('--beside', type=Path, help='A folder with the pictures of the design: each goes beside the one with its name')
    parser.add_argument('--crop', help='Only this part, enlarged: x,y,width,height in the pixels of the design')
    parser.add_argument('--scale', type=float, default=2, help='Pixels of the picture for one of the design, for --crop. 2 by default')
    parser.add_argument('--width', type=int, default=0, help='The width of one picture on the sheet')
    parser.add_argument('--out', type=Path, default=Path('build/sheet.png'))
    args = parser.parse_args()
    if not args.pictures and not args.changed:
        parser.error('name some pictures or a folder, or use --changed')
    crop = [float(part) for part in args.crop.split(',')] if args.crop else None
    if crop and len(crop) != 4:
        parser.error('--crop wants x,y,width,height')
    rows, alone = rows_of(args)
    if alone:
        print(f"Without a picture of that name in {args.beside}: {', '.join(alone[:40])}{'…' if len(alone) > 40 else ''}")
    if not rows:
        print('No picture has changed.' if args.changed or args.before else 'There is no picture to show.')
        return 0
    count = len(rows) * max(len(row.parts) for row in rows)
    width = args.width or next((wide for most, wide in WIDTHS if count <= most), LEAST_WIDE)
    face = font(15)
    pages = sheets([drawn(row, width, crop, args.scale, face) for row in rows])
    args.out.parent.mkdir(parents=True, exist_ok=True)
    names = [args.out if len(pages) == 1 else args.out.with_name(f'{args.out.stem}-{number}{args.out.suffix}') for number in range(1, len(pages) + 1)]
    for name, page in zip(names, pages):
        painted(page).save(name)
    print(f"{len(rows)} picture{'' if len(rows) == 1 else 's'} on {', '.join(map(str, names))}: {', '.join(row.title for row in rows[:40])}{'…' if len(rows) > 40 else ''}")
    return 0


if __name__ == '__main__':
    sys.exit(main())

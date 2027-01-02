import argparse
import base64
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import zlib
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote, unquote

sys.dont_write_bytecode = True

from boards import SUFFIX, Board, facts_of, is_board, name_of, overview, page_of, variant_name, variants
from page_boxes import boxes, over_the_page
from page_outline import LEGEND, outline, prepared, summary
from page_states import apart
from symbol_font import SHAPES, blank_font, symbol_font

HERE = Path(__file__).resolve().parent
sys.path.append(str(HERE.parents[1] / 'flutter-app-theme/scripts'))

from project_tokens import ProjectTokens

CHROMES = ('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', 'google-chrome', 'google-chrome-stable', 'chromium', 'chromium-browser', 'chrome')
ROUNDED = 'Flutter rounds the height of a line of text to whole pixels, and that adds up.'
REMEDIES = {'lower': 'Lines that get lower, so give their row this minHeight', 'taller': 'Lines that get taller, so take the difference off a space beside them'}
FLOW = ('Is this a flow with an API? Then its first file is the list of its cases, before any code: '
        'flutter-testing, "Before the code: the whole picture".')
MOST_PRINTED = 28000
LONGEST = 60
LOWEST = 120
TALLEST = 16384
SMALL, LARGER = (320, 568), 1.3
PHONES = range(340, 481)
MOST_SMALL = 8
AT_ONCE = 6
UNSIZED = (375, 812)
LOCAL = re.compile(r'''((?:\b(?:src|href|poster)\s*=\s*|\burl\(\s*)["']?)(?![a-z][a-z0-9+.-]*:|//|#)([^"'()\s>]+)''', re.I)
MOST_KEPT = 20_000_000
USABLE = {'.css', '.js', '.mjs', '.json', '.png', '.jpg', '.jpeg', '.gif', '.webp', '.avif', '.svg', '.ico', '.ttf', '.otf', '.woff', '.woff2'}
READ = '''
const frame = document.querySelector('iframe');
frame.addEventListener('load', async () => {
  const page = frame.contentWindow;
  const script = page.document.createElement('script');
  script.textContent = SOURCE;
  page.document.head.append(script);
  const found = await CALL;
  document.documentElement.dataset.found = btoa(Array.from(new TextEncoder().encode(JSON.stringify(found)), (byte) => String.fromCharCode(byte)).join(''));
});
'''


def find_chrome():
    for name in (os.environ.get('CHROME'), *CHROMES):
        found = name and shutil.which(name)
        if found:
            return found
    sys.exit('Chrome was not found. Put its path in the CHROME variable.')


def opened(page, props, folder):
    if not is_board(page):
        return page
    folder.mkdir(parents=True, exist_ok=True)
    shown = folder / 'board.html'
    shown.write_text(page_of(Board(page), props or {}), encoding='utf-8')
    return shown


def shortened(picture, height):
    data, at, parts = picture.read_bytes(), 8, []
    while at < len(data):
        size, kind = struct.unpack('>I4s', data[at:at + 8])
        parts.append((kind, data[at + 8:at + 8 + size]))
        at += size + 12
    head = dict(parts)[b'IHDR']
    row = 1 + struct.unpack('>I', head[:4])[0] * {2: 3, 6: 4}[head[9]]
    rows = zlib.decompress(b''.join(part for kind, part in parts if kind == b'IDAT'))[:row * height]
    kept = [(b'IHDR', head[:4] + struct.pack('>I', height) + head[8:]), (b'IDAT', zlib.compress(rows)), (b'IEND', b'')]
    picture.write_bytes(data[:8] + b''.join(struct.pack('>I', len(part)) + kind + part + struct.pack('>I', zlib.crc32(kind + part)) for kind, part in kept))


def browse(chrome, page, size, window, scale, picture, folder, scripts, call, **given):
    frame = f"<body style='margin:0'><iframe src='{page.resolve().as_uri()}' style='display:block;border:0;width:{size[0]}px;height:{size[1]}px'></iframe>"
    given['SOURCE'] = '\n'.join((HERE / script).read_text() for script in scripts)
    values = ''.join(f'const {key} = {json.dumps(value)};' for key, value in given.items()).replace('</', '<\\/')
    folder.mkdir(parents=True, exist_ok=True)
    picture.parent.mkdir(parents=True, exist_ok=True)
    shown = folder / 'page.html'
    shown.write_text(f"{frame}<script>{values}{READ.replace('CALL', call)}</script>")
    try:
        dom = subprocess.run([chrome, '--headless=new', '--disable-gpu', '--no-first-run', '--allow-file-access-from-files', '--hide-scrollbars', '--run-all-compositor-stages-before-draw',
                              f'--window-size={window[0]},{max(window[1], LOWEST)}', f'--force-device-scale-factor={scale}', '--virtual-time-budget=6000', f"--user-data-dir={folder / 'profile'}",
                              f'--screenshot={picture.resolve()}', '--dump-dom', shown.as_uri()], capture_output=True, text=True, timeout=LONGEST).stdout
    except subprocess.TimeoutExpired:
        return None
    found = re.search(r'data-found="([^"]+)"', dom)
    if not found or not picture.exists():
        return None
    if window[1] < LOWEST:
        shortened(picture, window[1] * scale)
    return json.loads(base64.b64decode(found[1]))


def capture(chrome, page, size, scale, out, folder, run_first='', name='', props=None):
    name = name or name_of(page)
    picture, folder = out / f'{name}.png', folder / 'full' / name
    data = browse(chrome, opened(page, props, folder), size, size, scale, picture, folder, ('still-page.js', 'layout-tree.js', 'read-page.js'),
                  'page.readPage(page, RUN, BLANK)', RUN=run_first, BLANK=base64.b64encode(blank_font()).decode())
    if data:
        moved(data['tree'], *data['at'])
    return {'page': page, 'name': name, **({'size': size, 'picture': picture, **data} if data else {})}


def moved(node, across, down):
    if 'x' in node:
        node['x'], node['y'] = round(node['x'] + across, 2), round(node['y'] + down, 2)
    for child in (*node.get('children', []), *(node[made] for made in ('before', 'after') if made in node)):
        moved(child, across, down)


def on_a_small_phone(chrome, page, size, out, folder, run_first, name, props):
    picture, folder = out / f'{name}.png', folder / 'small' / name
    found = browse(chrome, opened(page, props, folder), size, SMALL, 2, picture, folder, ('still-page.js', 'small-phone.js'),
                   'page.smallPhone(page, frame, RUN, SMALL, LARGER)', RUN=run_first, SMALL=dict(zip(('width', 'height'), SMALL)), LARGER=LARGER)
    if not found:
        picture.unlink(missing_ok=True)
    return found or []


def small_notes(found, out):
    lines = []
    for name, problems in found.items():
        parts = {}
        for problem in problems:
            parts.setdefault((problem['kind'], problem.get('other', ''), problem.get('isToTheEnd', False)), []).append(f"\"{problem['text']}\"")
        told = []
        for (kind, other, is_to_the_end), texts in parts.items():
            texts = list(dict.fromkeys(texts))
            many = len(texts) > 1
            shown = f"{', '.join(texts[:MOST_SMALL])}{'…' if len(texts) > MOST_SMALL else ''}"
            told.append({
                'cut': f"{f'everything from {texts[0]} on is' if many and is_to_the_end else f'{shown} are' if many else f'{shown} is'} cut off, and nothing scrolls there",
                'under': f"{shown} {'lie' if many else 'lies'} under {json.dumps(other, ensure_ascii=False) if other else 'something without a text'}",
                'out': f"{shown} {'run out of their boxes' if many else 'runs out of its box'}",
                'broken': f"{shown} {'break' if many else 'breaks'} into two lines",
            }[kind])
        if told:
            lines.append(f"- {name}: {'; '.join(told)}")
    return [f"The same pages on a {SMALL[0]}x{SMALL[1]} phone with the text {LARGER} times as large, in {out}/ with these texts marked. No design shows it, so decide before the code what scrolls, what wraps and what stays in one line:", *lines] if lines else []


def icon_names(done, folder):
    names, taken = {}, {}
    for shown in done:
        shown['files'] = []
        for index, icon in enumerate(shown.get('icons', [])):
            code = re.sub(r'(<svg[^>]*?) width="[^"]*" height="[^"]*"', r'\1', icon['code'], count=1)
            key = code.replace(icon['color'], 'currentColor') if icon['color'] else code
            if key not in names:
                stem = re.sub(r'[^a-z0-9]+', '_', icon['name'].lower()).strip('_') or (f"{shown['name']}_{index + 1}" if icon['width'] > 64 else 'icon')
                taken[stem] = taken.get(stem, 0) + 1
                names[key] = f"{stem}{f'_{taken[stem]}' if taken[stem] > 1 or stem == 'icon' else ''}.svg"
                folder.mkdir(parents=True, exist_ok=True)
                (folder / names[key]).write_text(icon['code'] + '\n')
            shown['files'].append(f"{names[key]}{' ' + icon['color'] if icon['color'] else ''}")
    return list(names.values())


def symbols(done, out):
    found, others = {}, []
    metrics = next((shown['metrics'] for shown in done if shown.get('metrics')), {})
    for symbol in (symbol for shown in done for symbol in shown.get('symbols', [])):
        if symbol['char'] in SHAPES and not symbol['colored']:
            found.setdefault(symbol['weight'], {}).setdefault(symbol['char'], (symbol['advance'], *symbol['box'], symbol['ink']))
        elif symbol['char'] not in others:
            others.append(symbol['char'])
    files = {}
    everywhere = {char: symbol for measured in found.values() for char, symbol in measured.items()}
    for weight, measured in sorted(found.items()):
        files[weight] = out / f'symbols-{weight}.ttf'
        files[weight].write_bytes(symbol_font('DesignSymbols', weight, metrics['ascent'], metrics['descent'], {**everywhere, **measured}))
    lines = []
    if files:
        lines.append(f"{metrics['family']} has no {' '.join(sorted(everywhere))}, so a phone takes them from another font than the browser did. "
                     f"{', '.join(map(str, files.values()))}: a font with them as they look here. Copy it to assets/fonts/, declare the family DesignSymbols with "
                     f"{'these weights' if len(files) > 1 else 'this weight'} in pubspec.yaml, and add `fontFamilyFallback: const ['DesignSymbols']` where the text styles set the design's fontFamily.")
    if others:
        lines.append(f"{metrics['family']} has no {' '.join(others)} either. Draw it as an icon, or leave it to the phone when it is an emoji.")
    return lines


def scripts_in(page):
    lines = page.read_text(encoding='utf-8', errors='replace').splitlines()
    return [number for number, line in enumerate(lines, 1) if re.search(r'<script(?![^>]*\bsrc=)', line, re.I)]


def page_text(shown, tree, scale):
    width, height = shown['size']
    head = f"## {shown['name']} ({shown['picture']}, {width}x{height} at {scale}x)"
    before = shown.get('splash')
    splash = [f"Before this the page showed {', '.join(json.dumps(text, ensure_ascii=False) for text in before) or 'a screen without a text'} for a moment."] if before is not None else []
    hidden = [f"Hidden until a script or a rule shows it: {'; '.join(shown['hidden'][:8])}"] if shown['hidden'] else []
    scripts = scripts_in(shown['page'])
    behavior = [f"What its script does: {shown['page']}, from line {', '.join(map(str, scripts))}"] if scripts else []
    failures = [f"Wrong in the design itself, so a part of it is missing here: {'; '.join(shown['failures'])}"] if shown.get('failures') else []
    return '\n'.join([head, *outline(tree, shown['files']), *failures, *splash, *hidden, *behavior])


def printed(pages, families, out):
    texts, shown = [], 0
    for name, text in pages.items():
        near = [apart(pages[other], text) for other in pages if other != name and families[other] == families[name] and list(pages).index(other) < list(pages).index(name)]
        short = min([text, *near], key=len)
        shown += len(short)
        head = text.split('\n', 1)[0]
        texts.append(short if shown <= MOST_PRINTED else f'{head}: read its layout in {out / name}.txt')
    return texts


def project_of(path):
    return next((folder for folder in (path.resolve(), *path.resolve().parents) if (folder / 'pubspec.yaml').is_file()), None)


def origin_of(page):
    return '/'.join(page.resolve().parts[-2:])


def used_by(page, text, folder, kept, top=None):
    top = top or page.resolve().parent

    def moved_to(match):
        way, _, rest = match[2].partition('#')
        file = page.parent / unquote(way.partition('?')[0])
        if file.suffix.lower() not in USABLE or not file.is_file() or top not in file.resolve().parents:
            return match[0]
        if file.resolve() not in kept:
            names = {name for name, _ in kept.values()}
            name = next(name for name in (file.name, *(f'{number}_{file.name}' for number in range(2, 999))) if name not in names)
            kept[file.resolve()] = (name, file.read_bytes())
            if file.suffix.lower() == '.css':
                kept[file.resolve()] = (name, used_by(file, file.read_text(encoding='utf-8', errors='replace'), '', kept, top).encode())
        return f"{match[1]}{folder}{quote(kept[file.resolve()][0])}{'#' + rest if rest else ''}"

    return LOCAL.sub(moved_to, text)


def kept_page(shown, out):
    page, project = shown['page'], project_of(out)
    if not project or is_board(page) or project in page.resolve().parents:
        return None
    kept = {}
    text = used_by(page, page.read_text(encoding='utf-8', errors='replace'), f"{shown['name']}_files/", kept)
    if len(text) + sum(len(data) for _, data in kept.values()) > MOST_KEPT:
        return None
    place, files = out / f"{shown['name']}.html", out / f"{shown['name']}_files"
    if files.is_dir():
        shutil.rmtree(files)
    for name, data in kept.values():
        files.mkdir(exist_ok=True)
        (files / name).write_bytes(data)
    place.write_text(text, encoding='utf-8')
    return place


def names_of(pages, out):
    def is_free(page, name):
        try:
            facts = json.loads((out / f'{name}.json').read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return True
        return facts.get('from') == origin_of(page) if 'from' in facts else facts.get('page') in (None, os.path.relpath(page))

    found = {}
    for deep in range(1, max((len(page.resolve().parts) for page in pages), default=1)):
        names = {page: '_'.join([*page.resolve().parts[-deep:-1], name_of(page)]) for page in pages if page not in found}
        many = Counter(name.lower() for name in [*names.values(), *found.values()])
        found.update({page: name for page, name in names.items() if many[name.lower()] == 1 and is_free(page, name)})
    return {page: found.get(page, name_of(page)) for page in pages}


def jobs_of(args):
    given = dict(prop.partition('=')[::2] for prop in args.props)
    sized = tuple(int(part) for part in args.size.lower().split('x')) if args.size else None
    boards = {page: Board(page) for page in args.pages if is_board(page)}
    unknown = [name for name in given if not any(name in board.own for board in boards.values())]
    if unknown:
        sys.exit('\n'.join([f"No property {', '.join(unknown)} here.", *(f'{board.path.name} has: {facts_of(board)}' for board in boards.values())]))
    names, jobs, taken = names_of(args.pages, args.out), [], Counter()
    for page in args.pages:
        board = boards.get(page)
        own = {name: board.value_of(name, text) for name, text in given.items() if name in board.own} if board else {}
        if board and board.wrong(own):
            sys.exit(board.wrong(own))
        for props in [{**own, **state} for state in variants(board)] if board and args.states else [own]:
            name = variant_name(board, {prop: value for prop, value in props.items() if not args.name or prop not in own}, args.name or names[page]) if board else args.name or names[page]
            taken[name.lower()] += 1
            jobs.append({'page': page, 'size': sized or (board and board.size) or UNSIZED, 'is_guessed': bool(board) and not sized and not board.size, 'props': props,
                         'name': name if taken[name.lower()] == 1 else f'{name}_{taken[name.lower()]}'})
    return jobs


def main():
    parser = argparse.ArgumentParser(description='Take the reference picture of HTML pages and print their layout, styles, icons and symbols.')
    parser.add_argument('pages', nargs='+', type=Path)
    parser.add_argument('--size', default='', help='The viewport of the design, such as 390x844. A board of Claude Design has its own, any other page 375x812')
    parser.add_argument('--scale', type=int, default=2)
    parser.add_argument('--out', type=Path, default=Path('design/reference'))
    parser.add_argument('--run', default='', help='JavaScript that brings one page to the wanted state first, such as "openSheet()"')
    parser.add_argument('--name', default='', help='The name of the files for that state')
    parser.add_argument('--props', action='append', default=[], metavar='NAME=VALUE', help='A property of a board of Claude Design, such as step=wrong. Repeatable')
    parser.add_argument('--states', action='store_true', help='Take a board in each state that its own properties offer')
    parser.add_argument('--page', default='', help='With the folder of the boards: list only this page of the canvas')
    args = parser.parse_args()
    if (args.run or args.name) and len(args.pages) > 1:
        sys.exit('--run and --name are for one page at a time.')
    canvas = next((page if page.is_dir() else page.parent for page in args.pages if page.name == 'canvas.json' or (page.is_dir() and any(page.glob(f'*{SUFFIX}')))), None)
    if canvas:
        print(overview(canvas, args.page))
        return False
    missing = [str(page) for page in args.pages if not page.is_file()]
    if missing:
        sys.exit('Not found: ' + ', '.join(missing))
    jobs = jobs_of(args)
    chrome = find_chrome()
    pictures = Path('build/small_phone') if Path('pubspec.yaml').is_file() else args.out / 'small_phone'
    args.out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder, ThreadPoolExecutor(AT_ONCE) as pool:
        take = lambda job: capture(chrome, job['page'], job['size'], args.scale, args.out, Path(folder), args.run, job['name'], job['props'])
        first = [job for index, job in enumerate(jobs) if job['size'][0] in PHONES and job['page'] not in [other['page'] for other in jobs[:index]]]
        small = {job['name']: pool.submit(on_a_small_phone, chrome, job['page'], job['size'], pictures, Path(folder), args.run, job['name'], job['props']) for job in first}
        done = [shown if 'tree' in shown else take(job) for job, shown in zip(jobs, list(pool.map(take, jobs)))]
        small = {name: found.result() for name, found in small.items()}
    failed = [shown for shown in done if 'tree' not in shown]
    done = [shown for shown in done if 'tree' in shown]
    trees = prepared([shown['tree'] for shown in done])
    names = icon_names(done, args.out / 'icons')
    pages, sources = {}, []
    for shown, tree in zip(done, trees):
        (width, height), files = shown['size'], shown['files']
        found = boxes(tree, files, shown['size'])
        kept = kept_page(shown, args.out)
        source = {'page': os.path.relpath(kept), 'from': origin_of(shown['page'])} if kept else {'page': os.path.relpath(shown['page'])}
        sources += [str(kept)] if kept else []
        facts = {'width': width, 'height': height, 'scale': args.scale, 'texts': shown['texts'], 'boxes': found, **over_the_page(found, shown['texts'], shown['size']), **source}
        (args.out / f"{shown['name']}.json").write_text(json.dumps(facts, ensure_ascii=False, indent=1))
        text = page_text(shown, tree, args.scale)
        (args.out / f"{shown['name']}.txt").write_text(f'{LEGEND}\n{text}\n')
        pages[shown['name']] = text
    notes = summary(trees, ProjectTokens.near(Path.cwd()))
    notes += [f"{args.out / 'icons'}/ has the svg files named above. Copy the ones you use to assets/icons/."] if names else []
    notes += symbols(done, args.out)
    tall = [shown['name'] for shown in done if shown['size'][1] * args.scale > TALLEST]
    notes += [f"{', '.join(tall)}: too tall for one picture of the browser, so its end may be empty there. The layout is whole."] if tall else []
    guessed = list(dict.fromkeys(job['page'].name for job in jobs if job['is_guessed']))
    notes += [f"{', '.join(guessed)}: no size is given in the file or on the canvas, so {'x'.join(map(str, UNSIZED))} is a guess. --size sets it."] if guessed else []
    changed = {way: dict.fromkeys(line for shown in done for line in shown[way]) for way in REMEDIES}
    notes += [' '.join([ROUNDED, *(f"{REMEDIES[way]}: {', '.join(found)}." for way, found in changed.items() if found)])] if any(changed.values()) else []
    notes += [f"{', '.join(sources)}: {'the page itself, which lay' if len(sources) == 1 else 'the pages themselves, which lay'} outside of the project, kept beside {'its picture' if len(sources) == 1 else 'their pictures'} with what {'it uses' if len(sources) == 1 else 'they use'}. The next change of the design begins there."] if sources else []
    if done:
        notes += small_notes(small, pictures)
        notes += [f"The layout of each page is also in {args.out}/<name>.txt. When the app shows one, `drive_app` with the step `match {args.out / done[0]['name']}.png` names each text, box and icon that is off, with its line in the code.", *([FLOW] if len(done) > 1 else [])]
        print('\n\n'.join([LEGEND, *printed(pages, {shown['name']: shown['page'] for shown in done}, args.out), '\n'.join(notes)]))
    for shown in failed:
        print(f"{shown['page']}: Chrome could not open it")
    return bool(failed)


if __name__ == '__main__':
    sys.exit(main())

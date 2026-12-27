import argparse
import base64
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.dont_write_bytecode = True

from page_outline import LEGEND, outline, prepared, summary
from symbol_font import SHAPES, blank_font, symbol_font

HERE = Path(__file__).resolve().parent
CHROMES = ('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', 'google-chrome', 'google-chrome-stable', 'chromium', 'chromium-browser', 'chrome')
ROUNDED = 'Flutter rounds the height of a line of text to whole pixels, and that adds up.'
REMEDIES = {'lower': 'Lines that get lower, so give their row this minHeight', 'taller': 'Lines that get taller, so take the difference off a space beside them'}
FLOW = ('Is this a flow with an API? Then its first file is the list of its cases, before any code: '
        'flutter-testing, "Before the code: the whole picture".')
MOST_PRINTED = 28000
READ = '''
const frame = document.querySelector('iframe');
frame.addEventListener('load', async () => {
  const page = frame.contentWindow;
  const script = page.document.createElement('script');
  script.textContent = SOURCE;
  page.document.head.append(script);
  const found = await page.readPage(page, RUN, BLANK);
  document.documentElement.dataset.found = btoa(String.fromCharCode(...new TextEncoder().encode(JSON.stringify(found)).reduce((all, byte) => (all.push(byte), all), [])));
});
'''


def find_chrome():
    for name in (os.environ.get('CHROME'), *CHROMES):
        found = name and shutil.which(name)
        if found:
            return found
    sys.exit('Chrome was not found. Put its path in the CHROME variable.')


def capture(chrome, page, size, scale, out, folder, run_first='', name=''):
    width, height = size
    name = name or page.stem
    frame = f"<body style='margin:0'><iframe src='{page.resolve().as_uri()}' style='display:block;border:0;width:{width}px;height:{height}px'></iframe>"
    source = '\n'.join((HERE / script).read_text() for script in ('layout-tree.js', 'read-page.js'))
    given = {'RUN': run_first, 'SOURCE': source, 'BLANK': base64.b64encode(blank_font()).decode()}
    values = ''.join(f'const {key} = {json.dumps(value)};' for key, value in given.items()).replace('</', '<\\/')
    shown, picture = folder / f'{name}.html', out / f'{name}.png'
    shown.write_text(f'{frame}<script>{values}{READ}</script>')
    dom = subprocess.run([chrome, '--headless=new', '--disable-gpu', '--no-first-run', '--allow-file-access-from-files', '--hide-scrollbars',
                          f'--window-size={width},{height}', f'--force-device-scale-factor={scale}', '--virtual-time-budget=3000', f'--user-data-dir={folder / name}',
                          f'--screenshot={picture.resolve()}', '--dump-dom', shown.as_uri()], capture_output=True, text=True, timeout=90).stdout
    found = re.search(r'data-found="([^"]+)"', dom)
    if not found or not picture.exists():
        return {'page': page, 'name': name}
    data = json.loads(base64.b64decode(found[1]))
    (out / f'{name}.json').write_text(json.dumps({'width': width, 'height': height, 'scale': scale, 'texts': data['texts']}, ensure_ascii=False, indent=1))
    return {'page': page, 'name': name, 'picture': picture, **data}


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


def page_text(shown, tree, size, scale):
    head = f"## {shown['name']} ({shown['picture']}, {size[0]}x{size[1]} at {scale}x)"
    hidden = [f"Hidden until a script or a rule shows it: {'; '.join(shown['hidden'][:8])}"] if shown['hidden'] else []
    scripts = scripts_in(shown['page'])
    behavior = [f"What its script does: {shown['page']}, from line {', '.join(map(str, scripts))}"] if scripts else []
    return '\n'.join([head, *outline(tree, shown['files']), *hidden, *behavior])


def main():
    parser = argparse.ArgumentParser(description='Take the reference picture of HTML pages and print their layout, styles, icons and symbols.')
    parser.add_argument('pages', nargs='+', type=Path)
    parser.add_argument('--size', default='375x812', help='The viewport of the design, such as 390x844')
    parser.add_argument('--scale', type=int, default=2)
    parser.add_argument('--out', type=Path, default=Path('design/reference'))
    parser.add_argument('--run', default='', help='JavaScript that brings one page to the wanted state first, such as "openSheet()"')
    parser.add_argument('--name', default='', help='The name of the files for that state')
    args = parser.parse_args()
    if (args.run or args.name) and len(args.pages) > 1:
        sys.exit('--run and --name are for one page at a time.')
    missing = [str(page) for page in args.pages if not page.is_file()]
    if missing:
        sys.exit('Not found: ' + ', '.join(missing))
    size = tuple(int(part) for part in args.size.lower().split('x'))
    chrome = find_chrome()
    args.out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder, ThreadPoolExecutor(8) as pool:
        done = list(pool.map(lambda page: capture(chrome, page, size, args.scale, args.out, Path(folder), args.run, args.name), args.pages))
    failed = [shown for shown in done if 'tree' not in shown]
    done = [shown for shown in done if 'tree' in shown]
    trees = prepared([shown['tree'] for shown in done])
    names = icon_names(done, args.out / 'icons')
    pages = []
    for shown, tree in zip(done, trees):
        text = page_text(shown, tree, size, args.scale)
        (args.out / f"{shown['name']}.txt").write_text(f'{LEGEND}\n{text}\n')
        pages.append(text)
    notes = summary(trees)
    notes += [f"{args.out / 'icons'}/ has the svg files named above. Copy the ones you use to assets/icons/."] if names else []
    notes += symbols(done, args.out)
    changed = {way: dict.fromkeys(line for shown in done for line in shown[way]) for way in REMEDIES}
    notes += [' '.join([ROUNDED, *(f"{REMEDIES[way]}: {', '.join(found)}." for way, found in changed.items() if found)])] if any(changed.values()) else []
    if sum(map(len, pages)) > MOST_PRINTED:
        pages = [text.split('\n', 1)[0] for text in pages]
    if done:
        notes += [f"The layout of each page is also in {args.out}/<name>.txt.", *([FLOW] if len(done) > 1 else [])]
        print('\n\n'.join([LEGEND, *pages, '\n'.join(notes)]))
    for shown in failed:
        print(f"{shown['page']}: Chrome could not open it")
    return bool(failed)


if __name__ == '__main__':
    sys.exit(main())

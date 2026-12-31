import html
import json
import re
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path

RUNTIME = Path(__file__).resolve().parent / 'board-runtime.js'
SUFFIX = '.dc.html'
PAGE = re.compile(r'<(html|body)\b((?:"[^"]*"|\'[^\']*\'|[^>"\'])*)>')
TEMPLATE = re.compile(r'<x-dc\b[^>]*>(.*)</x-dc>', re.S)
HELMET = re.compile(r'<helmet\b([^>]*)>(.*?)</helmet>', re.S)
SCRIPT = re.compile(r'<script\b([^>]*\bdata-dc-script\b(?:"[^"]*"|\'[^\']*\'|[^>])*)>(.*?)</script>', re.S)
PROPS = re.compile(r'\bdata-props=(?:\'([^\']*)\'|"([^"]*)")')
IMPORT = re.compile(r'<dc-import\b[^>]*?\bname=(?:"([^"]+)"|\'([^\']+)\')')
LINK = re.compile(r'\bhref=["\'](?:\./)?([^"\'{}#:?]+?)\.dc\.html')
HEAD = re.compile(r'<(?:link\b[^>]*>|style\b.*?</style>|script\b(?![^>]*(?:\bsupport\.js\b|\bdata-dc-script\b)).*?</script>)', re.S)
CLOSED = re.compile(r'<(dc-import)\b((?:"[^"]*"|\'[^\']*\'|[^>"\'])*?)/>')
TAG = re.compile(r'<([a-z][\w-]*)(?:"[^"]*"|\'[^\']*\'|[^>"\'])*>')
QUOTED = re.compile(r'"[^"]*"|\'[^\']*\'|(?<=\s)[a-z]+[A-Z][A-Za-z0-9]*(?=\s*=)')
RENAMED = {'className': 'class', 'htmlFor': 'for', 'defaultValue': 'value', 'defaultChecked': 'checked'}
IN_SVG = re.compile(r'(?:stroke|fill|clip|stop|text|font|letter|dominant|alignment|color|marker|paint|word|baseline)(?=[A-Z])(?!PathUnits|Length)')
TITLE = re.compile(r'<title>(.*?)</title>', re.S)
FIRST = re.compile(r'<[a-z](?:"[^"]*"|\'[^\']*\'|[^>"\'])*>')
STYLE = re.compile(r'\bstyle="([^"]*)"')
COMMENT = re.compile(r'<!--.*?-->', re.S)
YES_OR_NO = {'true': True, 'yes': True, 'false': False, 'no': False}
TAGS = {'sc-if': 'if', 'sc-for': 'for', 'dc-import': 'import'}
FILLS = 'html,body,#dc-root,#dc-root>.sc-host{height:100%}'
MOST_NAMED = 12
ATOMICS = ''.join(f'.{name}{{{rule}}}' for name, rule in {
    'fx': 'display:flex', 'col': 'display:flex;flex-direction:column', 'grid': 'display:grid', 'ac': 'align-items:center', 'jc': 'justify-content:center', 'jb': 'justify-content:space-between', 'f1': 'flex:1',
    'noshrink': 'flex-shrink:0', 'wrap': 'flex-wrap:wrap', 'upper': 'text-transform:uppercase', 'tc': 'text-align:center', 'nowrap': 'white-space:nowrap', 'm0': 'margin:0', 'posrel': 'position:relative',
    'posabs': 'position:absolute', 'round': 'border-radius:50%', 'ohide': 'overflow:hidden', 'bbox': 'box-sizing:border-box', 'w100': 'width:100%', 'b0': 'border:none',
    **{f'fw{size}': f'font-weight:{size}00' for size in (5, 6, 7, 8)}, **{f'fs{size}': f'font-size:{size}px' for size in (11, 12, 13, 14, 15, 16, 20, 22)}, **{f'gap{size}': f'gap:{size}px' for size in (8, 10, 12, 16, 24)},
    **{f'm{side[0]}{size}': f'margin-{side}:{size}px' for side in ('top', 'bottom') for size in (8, 12, 16)},
}.items())


class Roots(HTMLParser):
    EMPTY = {'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link', 'meta', 'source', 'track', 'wbr'}

    def __init__(self, template):
        super().__init__()
        self.depth = self.count = 0
        self.feed(template)

    def handle_starttag(self, tag, attrs):
        self.count += self.depth == 0
        self.depth += tag not in self.EMPTY

    def handle_startendtag(self, tag, attrs):
        self.count += self.depth == 0

    def handle_endtag(self, tag):
        self.depth = max(0, self.depth - (tag not in self.EMPTY))


def is_board(path):
    return path.name.endswith(SUFFIX)


def word(value):
    return json.dumps(value) if isinstance(value, bool) else str(value)


def name_of(path):
    return path.name[:-len(SUFFIX)] if is_board(path) else path.stem


class Board:
    def __init__(self, path):
        self.path, self.name = path, name_of(path)
        text = path.read_text(encoding='utf-8', errors='replace')
        found, script = TEMPLATE.search(text), SCRIPT.search(text)
        body = found[1] if found else text
        given = PROPS.search(script[1]) if script else None
        try:
            self.props = json.loads(html.unescape(given[1] or given[2] or '{}')) if given else {}
        except ValueError:
            self.props = {}
        self.script = script[2] if script else ''
        self.outer = HEAD.findall(text[:found.start()] if found else '')
        self.page = dict(PAGE.findall(text[:found.start()] if found else ''))
        self.helmet = [part for given, head in HELMET.findall(body) for part in ([f'<style>{ATOMICS}</style>'] if 'data-dc-atomics' in given else []) + [head]]
        self.template = HELMET.sub('', body)
        self.title = html.unescape(TITLE.search(text)[1].strip()) if TITLE.search(text) else self.name
        self.imports = list(dict.fromkeys(html.unescape(one or other) for one, other in IMPORT.findall(body)))
        self.links = [name for name in dict.fromkeys(LINK.findall(text)) if name != self.name]

    @property
    def defaults(self):
        return {name: prop['default'] for name, prop in self.props.items() if not name.startswith('$') and isinstance(prop, dict) and 'default' in prop}

    @property
    def own(self):
        return {name: prop if isinstance(prop, dict) else {} for name, prop in self.props.items() if not name.startswith('$')}

    @property
    def choices(self):
        found = {}
        for name, prop in self.own.items():
            if prop.get('editor') == 'boolean' or isinstance(prop.get('default'), bool):
                found[name] = [False, True]
            elif prop.get('editor') == 'enum' and prop.get('options'):
                found[name] = [option.get('value', option.get('label')) if isinstance(option, dict) else option for option in prop['options']]
        return found

    @property
    def size(self):
        preview, placed = self.props.get('$preview') or {}, canvas_of(self.path.parent).get('boards', {}).get(self.path.name, {})
        first = FIRST.search(COMMENT.sub('', self.template))
        style = STYLE.search(first[0]) if first and Roots(self.template).count == 1 else None
        written = lambda side: re.search(rf'(?:^|[;\s])(?:min-)?{side}:\s*([\d.]+)px', style[1]) if style else None
        found = [preview.get(side) or placed.get(side[0]) or (written(side) and float(written(side)[1])) for side in ('width', 'height')]
        return tuple(map(round, found)) if all(found) else None

    def value_of(self, name, text):
        offered = next((option for option in self.choices.get(name, []) if word(option).lower() == text.lower()), None)
        if offered is not None:
            return offered
        if self.choices.get(name) == [False, True]:
            return YES_OR_NO.get(text.lower(), text)
        try:
            return text if isinstance(self.own[name].get('default'), str) or self.own[name].get('editor') in ('text', 'enum') else json.loads(text)
        except ValueError:
            return text

    def wrong(self, given):
        for name, value in given.items():
            options = self.choices.get(name)
            if options and value not in options:
                return f"{name} of {self.path.name} is one of {', '.join(map(word, options))}, not {word(value)}."
        return ''

    def for_the_runtime(self, is_root):
        template = TAG.sub(as_html, CLOSED.sub(r'<\1\2></\1>', self.template))
        for tag, kind in TAGS.items():
            template = re.sub(rf'<{tag}\b', f'<template data-dc="{kind}"', template)
            template = re.sub(rf'</{tag}\s*>', '</template>', template)
        return {'template': template, 'script': self.script, 'head': '\n'.join([*(self.outer if is_root else []), *self.helmet])}


def as_html(tag):
    def named(found):
        word = found[0]
        if word[0] in '"\'' or not (tag[1] == 'dc-import' or word in RENAMED or IN_SVG.match(word)):
            return word
        return RENAMED.get(word) if tag[1] != 'dc-import' and word in RENAMED else re.sub(r'[A-Z]', lambda letter: f'-{letter[0].lower()}', word)
    return QUOTED.sub(named, tag[0])


def canvas_of(folder):
    try:
        return json.loads((folder / 'canvas.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def boards_behind(board):
    found, waiting = {board.name: board}, list(board.imports)
    while waiting:
        name = waiting.pop()
        path = board.path.parent / f'{name}{SUFFIX}'
        if name in found:
            continue
        if '{{' in name:
            waiting += [name_of(other) for other in board.path.parent.glob(f'*{SUFFIX}')]
        elif path.is_file():
            found[name] = Board(path)
            waiting += found[name].imports
    return found


def page_of(board, props):
    data = {'boards': {name: one.for_the_runtime(name == board.name) for name, one in boards_behind(board).items()}, 'name': board.name, 'props': {**board.defaults, **props}}
    given = json.dumps(data, ensure_ascii=False).replace('</', '<\\/')
    fills = '' if board.props.get('$preview') else FILLS
    return (f'<!doctype html><html{board.page.get("html", "")}><head><meta charset="utf-8"><style>body{{margin:0}}{fills}</style><base href="{board.path.resolve().parent.as_uri()}/"></head><body{board.page.get("body", "")}><div id="dc-root"></div></body>'
            f'<script>const BOARD = {given};\n{RUNTIME.read_text(encoding="utf-8")}</script></html>')


def variants(board):
    usual = board.defaults
    return [{}, *({name: option} for name, options in board.choices.items() for option in options if option != usual.get(name))]


def variant_name(board, props, name=''):
    offered = Counter(word(option) for options in board.choices.values() for option in options)
    def told(prop, value):
        if isinstance(value, bool):
            return prop if value else f'no {prop}'
        return f'{prop} {word(value)}' if offered[word(value)] > 1 else word(value)
    other = {prop: value for prop, value in props.items() if prop not in board.defaults or value != board.defaults[prop]}
    return '-'.join([name or board.name, *(re.sub(r'[^\w]+', '_', told(*pair)) for pair in other.items())])


def facts_of(board):
    return ', '.join(f"{name} ({', '.join(map(word, board.choices[name][:MOST_NAMED]))})" if name in board.choices else name for name in board.own) or 'none'


def described(board, title=''):
    size = 'x'.join(map(str, board.size)) if board.size else ''
    choices = '; '.join(f"{name}: {', '.join(map(word, options[:MOST_NAMED]))}{'…' if len(options) > MOST_NAMED else ''}" for name, options in board.choices.items())
    links = f"goes to {', '.join(board.links[:MOST_NAMED])}{'…' if len(board.links) > MOST_NAMED else ''}" if board.links else ''
    return ' | '.join(part for part in (f'{board.path.name} {size}'.strip(), title or board.title, choices, links) if part)


def overview(folder, wanted=''):
    canvas = canvas_of(folder)
    placed = canvas.get('boards', {})
    names = [name for name in dict.fromkeys([*canvas.get('order', []), *placed, *sorted(path.name for path in folder.glob(f'*{SUFFIX}'))]) if (folder / name).is_file()]
    pages = {page.get('id'): page.get('name') or page.get('id') for page in canvas.get('pages', []) if isinstance(page, dict)}
    listed = {}
    for name in names:
        listed.setdefault(placed.get(name, {}).get('page'), []).append(name)
    lines = [f"{canvas.get('title') or folder.name}: {len(names)} boards"]
    for page, found in listed.items():
        title = pages.get(page) or 'Not on a page'
        if wanted and wanted.lower() not in (str(page).lower(), title.lower()):
            continue
        lines += ['', f'## {title} ({page}, {len(found)})' if page else f'## {title} ({len(found)})']
        if wanted or len(names) <= 40:
            lines += [described(Board(folder / name), placed.get(name, {}).get('title', '')) for name in found]
    if not wanted and len(names) > 40:
        lines += ['', 'Name one page with --page to see its boards, their sizes, their states and where they lead.']
    return '\n'.join(lines)

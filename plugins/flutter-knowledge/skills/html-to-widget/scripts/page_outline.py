import re
from collections import Counter

LEGEND = '''One line per element, indented under the one that holds it: what it is, @x,y and width x height with padding and border included, then only what its CSS sets.
main and cross are the alignments of a row or col, cross is stretch when it is not named. pad and margin go top,right,bottom,left as in CSS, r is the radius. over is position: absolute, with bottom: or right: when it is held at that edge.
A text has its size/weight, color, ls (letter spacing) and lh (line height). Without lh it has the line height of the font itself, which is kTextHeightNone in Flutter.
like @a @b is an element at b with the layout and styles of the one at a, and the texts that follow.'''
ALIGN = {'space-between': 'between', 'space-around': 'around', 'space-evenly': 'evenly', 'flex-end': 'end', 'flex-start': 'start', 'flow-start': 'start', 'flow-end': 'end', 'self-start': 'start', 'self-end': 'end'}
SCROLLS = {'hidden': 'clips', 'clip': 'clips', 'auto': 'scrolls', 'scroll': 'scrolls'}
LOOKS = ('bg', 'bgImage', 'border', 'radius', 'shadow', 'padding', 'opacity', 'transform', 'effects')
FIELDS = ('input', 'textarea', 'select')
MADE = ('before', 'after')


def made(node, name):
    if name not in node:
        return []
    part = {**node[name], 'tag': name}
    if 'font' in part:
        part['runs'] = [{**{key: part['font'][key] for key in ('family', 'size', 'weight')}, 'color': part['color'], 'text': part['content'].strip('"')}]
    return [part]


def drawn(node):
    first, last = made(node, 'before'), made(node, 'after')
    children = [*first, *map(drawn, node.get('children', [])), *last]
    return {**node, **({'children': children} if children else {}), **({'textAt': node['textAt'] + len(first)} if 'textAt' in node else {})}


def written_in(node):
    return [*node.get('runs', []), *([node['hint']] if 'hint' in node else []), *(run for child in node.get('children', []) for run in written_in(child))]


def prepared(trees):
    trees = [drawn(tree) for tree in trees]
    runs = [run for tree in trees for run in written_in(tree)]
    usual = Counter(run['family'] for run in runs).most_common(1)
    for run in runs:
        if run['family'] != usual[0][0]:
            run['font'] = run['family']
    return trees


def short(source):
    return re.sub(r'(data:[\w.+/-]+)[^"]{400,}', r'\1…', source)


def number(value):
    return f'{value:g}' if isinstance(value, (int, float)) else str(value)


def sides(values):
    top, right, bottom, left = map(number, values)
    if left != right:
        return ','.join((top, right, bottom, left))
    if top != bottom:
        return ','.join((top, right, bottom))
    return top if top == right else f'{top},{right}'


def shadows(text):
    found = []
    for shadow in text.split(', '):
        color, *sizes = shadow.split(' ')
        lengths = [size[:-2] for size in sizes if size.endswith('px')]
        found.append(','.join([*(lengths[:3] if lengths[3:] == ['0'] else lengths), color, *(['inset'] if 'inset' in sizes else [])]))
    return '+'.join(found)


def borders(border):
    if isinstance(border, str):
        return [f"border:{border.replace('px ', ',').replace(' ', ',')}"]
    return [f"border-{side}:{line.replace('px ', ',').replace(' ', ',')}" for side, line in border.items()]


def face(run):
    words = [f"{number(run['size'])}/{run['weight']}", run['color']]
    words += [f"ls:{number(run['spacing'])}"] if 'spacing' in run else []
    words += [f"lh:{number(run['height'])}"] if 'height' in run else []
    words += [f"font:{run['font']}"] if 'font' in run else []
    return ' '.join([*words, *(str(run[name]) for name in ('transform', 'decoration') if name in run), *(['italic'] if run.get('italic') else [])])


def written(node):
    runs = []
    for run in node['runs']:
        look = face({**run, **({'height': node['pitch']} if node.get('pitch') else {})})
        if runs and runs[-1][1] == look:
            runs[-1][0] += run['text']
        else:
            runs.append([run['text'], look])
    align = node.get('font', {}).get('align')
    lines = [f"{node['lines']} lines"] if node.get('lines', 1) > 1 else []
    return ' '.join([' + '.join(f'"{text}" {look}' for text, look in runs), *([f'align:{align}'] if align else []), *lines]).replace('\n', '\\n')


def kind(node, icons):
    display = node.get('display', '')
    if node['tag'] == 'svg':
        return f"svg {icons[node['icon']]}"
    if node['tag'] == 'img':
        return f"image {short(node.get('src') or '')}"
    if 'flex' in display:
        return 'col' if node['dir'].startswith('column') else 'row'
    if 'grid' in display:
        widths = [round(float(width), 1) for width in re.findall(r'([\d.]+)px', node['columns'])]
        return f'grid columns:{len(widths)}' if max(widths, default=0) - min(widths, default=0) < 0.3 else f"grid columns:{','.join(map(number, widths))}"
    if 'checked' in node:
        return f"{node['type']} {'on' if node['checked'] else 'off'}"
    if node['tag'] in MADE:
        return node['tag']
    return 'field' if node['tag'] in FIELDS else 'box'


def described(node, icons, place=True):
    words = [kind(node, icons)]
    words += ['wraps'] if 'wrap' in node else []
    words += [f"{word}:{ALIGN.get(node[key], node[key])}" for key, word in (('justify', 'main'), ('align', 'cross')) if key in node]
    words += [f'{word}:{number(node[key])}' for key, word in (('gap', 'gap'), ('rowGap', 'row-gap'), ('colGap', 'col-gap')) if key in node]
    if place and 'x' in node:
        words += [f"@{number(node['x'])},{number(node['y'])}"]
    if node['tag'] not in MADE or node['w'] or node['h']:
        words += [f"{number(node['w'])}x{number(node['h'])}"]
    if node.get('position') in ('absolute', 'fixed', 'sticky'):
        words += [{'absolute': 'over', 'fixed': 'fixed', 'sticky': 'sticky'}[node['position']]]
        words += [f'{edge}:{number(node[edge])}' for edge in ('bottom', 'right') if edge in node]
    words += [f"grow:{number(node['grow'])}"] if 'grow' in node else []
    words += [f"self:{ALIGN.get(node['self'], node['self'])}"] if 'self' in node else []
    words += [f'{word}:{sides(node[key])}' for key, word in (('margin', 'margin'), ('padding', 'pad')) if key in node]
    if node['tag'] != 'svg':
        words += [f'bg:{short(node[key])}' for key in ('bg', 'bgImage') if key in node]
        words += borders(node['border']) if 'border' in node else []
        words += [f"r:{sides(node['radius']) if isinstance(node['radius'], list) else number(node['radius'])}"] if 'radius' in node else []
        words += [f"shadow:{shadows(node['shadow'])}"] if 'shadow' in node else []
        words += [SCROLLS[node['overflow']]] if node.get('overflow') in SCROLLS and node['tag'] not in FIELDS else []
    words += [f'{key}:{number(node[key])}' for key in ('opacity', 'transform', 'z') if key in node]
    words += [f"{name}:{shadows(value) if name == 'text-shadow' else value}" for name, value in node.get('effects', {}).items()]
    if 'hint' in node:
        words += [f'"{node[key]}" {face(dict(node["hint"], **({} if key == "placeholder" else {"color": node["color"]})))}{" (hint)" if key == "placeholder" else ""}' for key in ('value', 'placeholder') if key in node]
    words += [f"label:{node['label']}"] if 'label' in node else []
    return ' '.join(words)


def plain(node):
    return node['tag'] not in ('svg', 'img', *FIELDS, *MADE) and not any(key in node for key in (*LOOKS, 'label', 'position', 'margin', 'grow', 'self', 'overflow'))


def whole(node):
    return 'runs' in node and 'textAt' not in node


def parts(node):
    return [child for child in node.get('children', []) if not whole(node) or not plain(child)]


def lines_of(node, icons, depth=0, place=True):
    if 'like' in node:
        first, here = node['like'], node['at']
        size = '' if (first['w'], first['h']) == (here['w'], here['h']) else f" {number(here['w'])}x{number(here['h'])}"
        texts = f": {', '.join(node['texts'])}" if node['texts'] else ''
        return [f"{'  ' * depth}like @{number(first['x'])},{number(first['y'])} @{number(here['x'])},{number(here['y'])}{size}{texts}"]
    children = parts(node)
    text = written(node) if 'runs' in node else ''
    if text and plain(node) and not children:
        return [f"{'  ' * depth}{text} {described(node, icons, place).split(' ', 1)[1]}"]
    if not text and plain(node) and len(children) == 1 and 'display' not in node:
        return lines_of(children[0], icons, depth, place)
    head = described(node, icons, place)
    inner = [lines_of(child, icons, depth + 1, place) for child in children]
    if text and children:
        inner.insert(node.get('textAt', sum(child['tag'] == 'before' for child in children)), [f"{'  ' * (depth + 1)}{text}"])
    elif text:
        head += f' {text}'
    return [f"{'  ' * depth}{head}", *(line for part in inner for line in part)]


def looks(node, icons):
    bare = {**node, 'w': 0, 'h': 0, 'label': '', 'runs': [{**run, 'text': ''} for run in node.get('runs', [])]}
    return (described(bare, icons, place=False), written(bare) if 'runs' in node else '', node.get('textAt'), tuple(looks(child, icons) for child in node.get('children', [])))


def texts_of(node):
    own = [' + '.join(f'"{run["text"]}"' for run in node['runs'])] if 'runs' in node else []
    return own + [text for child in ([] if whole(node) else parts(node)) for text in texts_of(child)]


def folded(node, icons):
    seen, children = {}, []
    for child in node.get('children', []):
        if child['tag'] == 'svg' and 'icon' not in child:
            continue
        key = looks(child, icons) if child.get('children') else None
        if key is not None and key in seen:
            children.append({'like': seen[key], 'at': child, 'texts': texts_of(child)})
            continue
        if key is not None:
            seen[key] = child
        children.append(folded(child, icons))
    return {**node, **({'children': children} if children else {})}


def outline(tree, icons):
    return lines_of(folded(tree, icons), icons)


def counted(counts, order):
    return ', '.join(f'{value} x{times}' if times > 1 else str(value) for value, times in sorted(counts.items(), key=order))


def by_count(item):
    return -item[1]


def by_size(item):
    return [-float(part) for part in re.findall(r'^[\d.]+|(?<=/)\d+', item[0])]


def by_value(item):
    return float(re.match(r'[\d.]+', item[0])[0])


def summary(trees):
    orders = {'Fonts': by_count, 'Text styles': by_size, 'Text colors': by_count, 'Backgrounds': by_count, 'Borders': by_count, 'Radii': by_value, 'Shadows': by_count, 'Gaps and padding': by_value}
    found = {name: Counter() for name in orders}

    def visit(node, told=False):
        for run in [] if told else node.get('runs', []):
            size, _, *rest = face({**run, 'color': '-'}).split(' ')
            found['Text styles'][' '.join([size, *rest])] += 1
            found['Text colors'][run['color']] += 1
            found['Fonts'][run['family']] += 1
        if node['tag'] != 'svg':
            found['Backgrounds'].update(short(node[key]) for key in ('bg', 'bgImage') if key in node)
            found['Borders'].update(line.split(':', 1)[1] for line in (borders(node['border']) if 'border' in node else []))
            found['Radii'].update([sides(node['radius']) if isinstance(node['radius'], list) else number(node['radius'])] if 'radius' in node else [])
            found['Shadows'].update([shadows(node['shadow'])] if 'shadow' in node else [])
        found['Gaps and padding'].update(number(node[key]) for key in ('gap', 'rowGap', 'colGap') if key in node)
        found['Gaps and padding'].update({number(value) for value in node.get('padding', []) if value})
        for child in node.get('children', []):
            visit(child, (told or whole(node)) and child['tag'] not in MADE)

    for tree in trees:
        visit(tree)
    return [f'{name}: {counted(counts, orders[name])}' for name, counts in found.items() if counts]

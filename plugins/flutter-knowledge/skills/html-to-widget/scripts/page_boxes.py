import re

COLOR = re.compile(r'#[0-9a-f]{6,8}')
SIDES = ('top', 'right', 'bottom', 'left')
LEAST_PHOTO = 24
AROUND_A_TEXT = 4
LEAST_FILL = 25
SHEER = re.compile(r'gradient\(.*#[0-9a-f]{6}(?!ff)[0-9a-f]{2}\b')


def corners(radius, width, height):
    given = radius if isinstance(radius, list) else [radius] * 4
    sizes = [min(width, height) * float(one.rstrip('%')) / 100 if isinstance(one, str) else float(one) for one in given]
    most = min(width, height) / 2
    return [round(min(size, most), 1) for size in sizes]


def line(text):
    width, *style, color = text.split(' ')
    return {'width': float(width.removesuffix('px')), 'style': style[0] if style else 'solid', 'color': color}


def shadows(text):
    found = []
    for one in text.split(', '):
        color = COLOR.search(one)
        lengths = [float(part.removesuffix('px')) for part in one.split(' ') if part.endswith('px')]
        if color and len(lengths) >= 3 and 'inset' not in one:
            found.append({'x': lengths[0], 'y': lengths[1], 'blur': lengths[2], 'spread': lengths[3] if len(lengths) > 3 else 0, 'color': color[0]})
    return found


def is_photo(node):
    return 'url(' in node.get('bgImage', '') and min(node['w'], node['h']) >= LEAST_PHOTO


def look(node, icons):
    if node['tag'] == 'svg':
        name, _, color = icons[node['icon']].partition(' ') if 'icon' in node else ('', '', '')
        return {'kind': 'icon', 'name': name, **({'color': color} if color else {})} if name else None
    if node['tag'] == 'img':
        return {'kind': 'picture'}
    border = node.get('border')
    lines = {side: line(border if isinstance(border, str) else border[side]) for side in SIDES if isinstance(border, str) or side in border} if border else {}
    found = {
        **({'fill': node['bg']} if 'bg' in node else {}),
        **({'gradient': True} if 'gradient(' in node.get('bgImage', '') and not is_photo(node) else {}),
        **({'sheer': True} if SHEER.search(node.get('bgImage', '')) else {}),
        **({'border': lines} if lines else {}),
        **({'shadow': shadows(node['shadow'])} if shadows(node.get('shadow', '')) else {}),
    }
    return {'kind': 'box', **found} if found else None


def within(one, other):
    left, top, right, bottom = max(one[0], other[0]), max(one[1], other[1]), min(one[2], other[2]), min(one[3], other[3])
    return (left, top, max(left, right), max(top, bottom))


def in_order(found, above):
    return found + [box for _, layer in sorted(above, key=lambda one: one[0]) for box in layer]


def boxes(tree, icons, size):
    def visit(node, clip, into, above):
        if node.get('opacity') == 0:
            return
        if 'x' in node:
            x, y = round(node['x'], 1), round(node['y'], 1)
            clip = (0, 0, *size) if node.get('position') == 'fixed' else clip
            rect = (x, y, x + node['w'], y + node['h'])
            shown = look(node, icons)
            seen = within(rect, clip)
            if seen[2] - seen[0] >= 1 and seen[3] - seen[1] >= 1:
                place = {'x': x, 'y': y, 'w': node['w'], 'h': node['h'],
                         **({'radius': corners(node['radius'], node['w'], node['h'])} if node.get('radius') else {}),
                         **({'seen': [round(edge, 1) for edge in seen]} if seen != rect else {}),
                         **({'opacity': node['opacity']} if 'opacity' in node else {})}
                into += [{**one, **place} for one in (shown, {'kind': 'picture'} if is_photo(node) else None) if one]
            if 'overflow' in node and node is not tree:
                clip = seen
        for child in node.get('children', []):
            if 'z' not in child and 'layer' not in child:
                visit(child, clip, into, above)
                continue
            own, over = [], []
            visit(child, clip, own, over)
            if child.get('z', 0) > 0:
                above.append((child['z'], in_order(own, over)))
            else:
                into += in_order(own, over)

    found, above = [], []
    visit(tree, (0, 0, *size), found, above)
    return in_order(found, above)


def covers(box, size):
    dims = 0.1 < int(box['fill'][7:] or 'ff', 16) / 255 * box.get('opacity', 1) < 0.95 if 'fill' in box else False
    return dims and box['x'] <= 1 and box['y'] <= 1 and box['x'] + box['w'] >= size[0] - 1 and box['y'] + box['h'] >= size[1] - 1


def edges_of(box, size):
    return within(box.get('seen') or (box['x'], box['y'], box['x'] + box['w'], box['y'] + box['h']), (0, 0, *size))


def is_filled(box):
    return box['kind'] == 'picture' or box.get('gradient', False) or int(box.get('fill', '#00000000')[7:] or 'ff', 16) * box.get('opacity', 1) > LEAST_FILL


def over_the_page(found, texts, size):
    at = max((index for index, box in enumerate(found) if covers(box, size)), default=None)
    if at is None or not any(text.get('behind') for text in texts):
        return {}
    for box in found[:at + 1]:
        box['behind'] = True
    regions = []

    def takes(edges, more=0):
        seen = within(edges, (0, 0, *size))
        if seen[2] - seen[0] >= 1 and seen[3] - seen[1] >= 1 and not any(within(seen, other) == tuple(seen) for other in regions):
            regions.append(within((seen[0] - more, seen[1] - more, seen[2] + more, seen[3] + more), (0, 0, *size)))

    over = sorted(found[at + 1:], key=lambda box: (lambda left, top, right, bottom: (left - right) * (bottom - top))(*edges_of(box, size)))
    for box in over:
        takes(edges_of(box, size))
    for text in texts:
        if not text.get('behind'):
            takes((text['x'], text['y'], text['right'], text['bottom']), AROUND_A_TEXT)
    if not regions:
        return {}
    dimmed = found[at]
    color = f"{dimmed['fill'][:7]}{round(int(dimmed['fill'][7:] or 'ff', 16) * dimmed.get('opacity', 1)):02x}"
    sheet = next((edges_of(box, size) for box in over if is_filled(box)), None)
    return {'front': [[round(edge, 1) for edge in one] for one in regions], 'barrier': color, **({'sheet': [round(edge, 1) for edge in sheet]} if sheet else {})}

import math
import struct

UNITS = 1000
BLANK_ADVANCE = 3
SYMBOLS = range(0x2010, 0x2C00)
STAR_SHARE = 5 * math.sin(math.pi / 5) / (4 * math.cos(math.pi / 10) * (1 + math.cos(math.pi / 5)) / 2)


def area(contour):
    return sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(contour, contour[1:] + contour[:1])) / 2


def clockwise(contour, wanted=True):
    return contour if (area(contour) < 0) == wanted else contour[::-1]


def stroked(points, thick, closed=False):
    count = len(points)
    sides = ([], [])
    for index, (x, y) in enumerate(points):
        around = [points[(index + step) % count] if closed or 0 <= index + step < count else None for step in (-1, 1)]
        normals = []
        for start, end in ((around[0], (x, y)), ((x, y), around[1])):
            if start is None or end is None:
                continue
            length = math.hypot(end[0] - start[0], end[1] - start[1])
            normals.append(((start[1] - end[1]) / length, (end[0] - start[0]) / length))
        across = [sum(axis) for axis in zip(*normals)]
        scale = thick / (across[0] * normals[0][0] + across[1] * normals[0][1]) / 2
        for side, sign in zip(sides, (1, -1)):
            side.append((x + sign * across[0] * scale, y + sign * across[1] * scale))
    if not closed:
        return [clockwise(sides[0] + sides[1][::-1])]
    inner, outer = sorted(sides, key=lambda side: abs(area(side)))
    return [clockwise(outer), clockwise(inner, False)]


def turned(contours, quarter):
    for _ in range(quarter):
        contours = [[(1 - y, x) for x, y in contour] for contour in contours]
    return contours


def circle(x, y, radius, points=28):
    return [(x + radius * math.cos(2 * math.pi * step / points), y + radius * math.sin(2 * math.pi * step / points)) for step in range(points)]


def star(inner):
    return [(0.5 + reach * math.sin(math.pi * step / 5), 0.5 + reach * math.cos(math.pi * step / 5)) for step in range(10) for reach in [0.5 if step % 2 == 0 else inner / 2]]


def fitted(contours, box):
    xs, ys = zip(*(point for contour in contours for point in contour))
    left, bottom, width, height = min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)
    return [[(box[0] + (x - left) / width * (box[2] - box[0]), box[1] + (y - bottom) / height * (box[3] - box[1])) for x, y in contour] for contour in contours]


def lines(*paths, closed=False):
    def draw(box, ink):
        width, height = box[2] - box[0], box[3] - box[1]
        length = sum(math.hypot((x2 - x1) * width, (y2 - y1) * height) for path in paths for (x1, y1), (x2, y2) in zip(path, path[1:] + (path[:1] if closed else [])))
        thick = min(ink / length, min(width, height) / 2)
        inner = [box[0] + thick / 2, box[1] + thick / 2, box[2] - thick / 2, box[3] - thick / 2]
        placed = [[(inner[0] + x * (inner[2] - inner[0]), inner[1] + y * (inner[3] - inner[1])) for x, y in path] for path in paths]
        return fitted([contour for path in placed for contour in stroked(path, thick, closed)], box)
    return draw


def filled(*contours):
    return lambda box, ink: fitted([clockwise(contour) for contour in contours], box)


def solid_star(box, ink):
    share = ink / ((box[2] - box[0]) * (box[3] - box[1]))
    return fitted([clockwise(star(min(0.6, max(0.36, share / STAR_SHARE))))], box)


def arrow(quarter):
    def draw(box, ink):
        wide, high = box[2] - box[0], box[3] - box[1]
        if quarter % 2:
            wide, high = high, wide
        reach = min(high / 2, wide)
        length = wide + 2 * math.hypot(reach, high / 2)
        thick = min(ink / length, high / 3)
        head = [(wide - reach, high - thick / 2), (wide - thick * 0.7, high / 2), (wide - reach, thick / 2)]
        shape = [*stroked([(0, high / 2), (wide - thick, high / 2)], thick), *stroked(head, thick)]
        return fitted(turned([[(x / wide, y / high) for x, y in contour] for contour in shape], quarter), box)
    return draw


def slanted(quarter):
    def draw(box, ink):
        side = min(box[2] - box[0], box[3] - box[1])
        thick = min(ink / side / 3.1, side / 4) / side
        corner = [(0.25, 1 - thick / 2), (1 - thick / 2, 1 - thick / 2), (1 - thick / 2, 0.25)]
        return fitted(turned([*stroked([(0, 0), (1 - thick, 1 - thick)], thick), *stroked(corner, thick)], quarter), box)
    return draw


CHEVRON = [(0, 1), (1, 0.5), (0, 0)]
TRIANGLE = [(0, 0), (0, 1), (1, 0.5)]
SQUARE = [(0, 0), (0, 1), (1, 1), (1, 0)]


def chevron(quarter):
    return lines(turned([CHEVRON], quarter)[0])


def triangle(quarter):
    return filled(turned([TRIANGLE], quarter)[0])


SHAPES = {
    '→': arrow(0), '↑': arrow(1), '←': arrow(2), '↓': arrow(3), '↗': slanted(0), '↖': slanted(1), '↙': slanted(2), '↘': slanted(3),
    '✓': lines([(0, 0.45), (0.35, 0), (1, 1)]), '✔': lines([(0, 0.45), (0.35, 0), (1, 1)]),
    '✕': lines([(0, 0), (1, 1)], [(0, 1), (1, 0)]), '✖': lines([(0, 0), (1, 1)], [(0, 1), (1, 0)]), '✗': lines([(0, 0), (1, 1)], [(0, 1), (1, 0)]),
    '★': solid_star, '☆': lines(star(0.42), closed=True),
    '●': filled(circle(0.5, 0.5, 0.5)), '•': filled(circle(0.5, 0.5, 0.5)), '○': lines(circle(0.5, 0.5, 0.5), closed=True), '◦': lines(circle(0.5, 0.5, 0.5), closed=True),
    '■': filled(SQUARE), '□': lines(SQUARE, closed=True),
    '▶': triangle(0), '▲': triangle(1), '◀': triangle(2), '▼': triangle(3), '▸': triangle(0), '▴': triangle(1), '◂': triangle(2), '▾': triangle(3),
    '›': chevron(0), '⌃': chevron(1), '‹': chevron(2), '⌄': chevron(3), '❯': chevron(0), '❮': chevron(2),
    '⋮': filled(circle(0, 0, 0.14), circle(0, 0.86, 0.14), circle(0, 1.72, 0.14)), '⋯': filled(circle(0, 0, 0.14), circle(0.86, 0, 0.14), circle(1.72, 0, 0.14)),
    '☰': filled([(0, 0), (0, 0.16), (1, 0.16), (1, 0)], [(0, 0.42), (0, 0.58), (1, 0.58), (1, 0.42)], [(0, 0.84), (0, 1), (1, 1), (1, 0.84)]),
}
MIRRORED = {one: two for pair in ('→←', '↗↖', '↘↙', '▶◀', '▸◂', '›‹', '❯❮') for one, two in (pair, pair[::-1])}


def glyph(contours):
    if not contours:
        return b'', (0, 0, 0, 0)
    drawn = [[(round(x * UNITS), round(y * UNITS)) for x, y in contour] for contour in contours]
    points = [point for contour in drawn for point in contour]
    xs, ys = zip(*points)
    box = (min(xs), min(ys), max(xs), max(ys))
    ends = [sum(map(len, drawn[:index + 1])) - 1 for index in range(len(drawn))]
    steps = [[here - before for here, before in zip(axis, (0, *axis))] for axis in (xs, ys)]
    data = struct.pack('>h4h', len(drawn), *box) + struct.pack(f'>{len(ends)}HH', *ends, 0) + b'\x01' * len(points)
    data += b''.join(struct.pack(f'>{len(axis)}h', *axis) for axis in steps)
    return data + b'\0' * (-len(data) % 4), box


def character_map(characters, only_long):
    long_groups = b''.join(struct.pack('>3I', code, code, index) for code, index in sorted(characters.items()))
    long_table = struct.pack('>2H3I', 12, 0, 16 + len(long_groups), 0, len(characters)) + long_groups
    if only_long:
        return struct.pack('>2H', 0, 1) + struct.pack('>2HI', 3, 10, 12) + long_table
    codes = sorted(characters)
    count = len(codes) + 1
    search = 2 ** int(math.log2(count)) * 2
    short = struct.pack('>7H', 4, 0, 0, count * 2, search, int(math.log2(search / 2)), count * 2 - search)
    short += struct.pack(f'>{count}HH{count}H', *codes, 0xFFFF, 0, *codes, 0xFFFF)
    short += struct.pack(f'>{count}H{count}H', *((characters[code] - code) & 0xFFFF for code in codes), 1, *[0] * count)
    short = short[:2] + struct.pack('>H', len(short)) + short[4:]
    start = 4 + 3 * 8
    records = [(0, 3, start), (3, 1, start), (3, 10, start + len(short))]
    return struct.pack('>2H', 0, 3) + b''.join(struct.pack('>2HI', *record) for record in records) + short + long_table


def checksum(data):
    data += b'\0' * (-len(data) % 4)
    return sum(struct.unpack(f'>{len(data) // 4}I', data)) & 0xFFFFFFFF


def font_file(family, weight, ascent, descent, glyphs, characters, only_long=False):
    drawn = [glyph(contours) for _, contours in glyphs]
    advances = [round(advance * UNITS) for advance, _ in glyphs]
    boxes = [box for data, box in drawn if data] or [(0, 0, 0, 0)]
    box = (min(item[0] for item in boxes), min(item[1] for item in boxes), max(item[2] for item in boxes), max(item[3] for item in boxes))
    up, down = round(ascent * UNITS), round(descent * UNITS)
    points = [struct.unpack('>H', data[8 + 2 * struct.unpack('>h', data[:2])[0]:][:2])[0] + 1 if data else 0 for data, _ in drawn]
    offsets = [sum(len(data) for data, _ in drawn[:index]) for index in range(len(drawn) + 1)]
    style = {400: 'Regular', 500: 'Medium', 600: 'SemiBold', 700: 'Bold', 800: 'ExtraBold', 900: 'Black'}.get(weight, str(weight))
    names = {1: f'{family} {style}', 2: 'Regular', 3: f'{family}-{style}', 4: f'{family} {style}', 5: 'Version 1.0', 6: f'{family}-{style}', 16: family, 17: style}
    text = b''.join(name.encode('utf-16-be') for name in names.values())
    records, at = b'', 0
    for key, name in names.items():
        size = len(name) * 2
        records += struct.pack('>6H', 3, 1, 0x409, key, size, at)
        at += size
    moment = 3_900_000_000
    tables = {
        b'OS/2': struct.pack('>HhHHH11h10s4I4sHHHhhhHHIIhhHHH', 4, sum(advances) // len(advances), weight, 5, 0, 650, 600, 0, 75, 650, 600, 0, 350, 50, 300, 0, bytes(10), 0, 0, 0, 0, b'NONE', 0x40,
                             min(min(characters), 0xFFFF), min(max(characters), 0xFFFF), up, -down, 0, up, down, 1, 0, 500, 700, 0, 32, 0),
        b'cmap': character_map(characters, only_long),
        b'glyf': b''.join(data for data, _ in drawn) or b'\0\0\0\0',
        b'head': struct.pack('>4I2H2Q4h2H3h', 0x10000, 0x10000, 0, 0x5F0F3CF5, 3, UNITS, moment, moment, *box, 0, 8, 2, 1, 0),
        b'hhea': struct.pack('>I3hH11hH', 0x10000, up, -down, 0, max(advances), box[0], 0, box[2], 1, 0, 0, 0, 0, 0, 0, 0, len(glyphs)),
        b'hmtx': b''.join(struct.pack('>Hh', advance, item[0]) for advance, (_, item) in zip(advances, drawn)),
        b'loca': struct.pack(f'>{len(offsets)}I', *offsets),
        b'maxp': struct.pack('>I14H', 0x10000, len(glyphs), max(points), max((len(contours) for _, contours in glyphs), default=0), 0, 0, 2, 0, 0, 0, 0, 0, 0, 0, 0),
        b'name': struct.pack('>3H', 0, len(names), 6 + len(records)) + records + text,
        b'post': struct.pack('>2I2h5I', 0x30000, 0, -100, 50, 0, 0, 0, 0, 0),
    }
    count = len(tables)
    search = 2 ** int(math.log2(count)) * 16
    head = struct.pack('>I4H', 0x10000, count, search, int(math.log2(search / 16)), count * 16 - search)
    at = len(head) + 16 * count
    body = b''
    for tag, data in sorted(tables.items()):
        head += struct.pack('>4s3I', tag, checksum(data), at + len(body), len(data))
        body += data + b'\0' * (-len(data) % 4)
    whole = head + body
    place = whole.index(b'\x5f\x0f\x3c\xf5') - 4
    return whole[:place] + struct.pack('>I', (0xB1B0AFBA - checksum(whole)) & 0xFFFFFFFF) + whole[place + 4:]


def blank_font():
    return font_file('Blank', 400, 0.8, 0.2, [(BLANK_ADVANCE, []), (BLANK_ADVANCE, [])], dict.fromkeys(SYMBOLS, 1), only_long=True)


def symbol_font(family, weight, ascent, descent, measured):
    glyphs, characters = [(0.6, [])], {}
    for char, (advance, left, bottom, right, top, ink) in sorted(measured.items()):
        contours = SHAPES[char]((left, bottom, right, top), ink)
        for letter, drawn in ((char, contours), (MIRRORED.get(char), [[(advance - x, y) for x, y in contour][::-1] for contour in contours])):
            if letter == char or letter and letter not in measured:
                characters[ord(letter)] = len(glyphs)
                glyphs.append((advance, drawn))
    return font_file(family, weight, ascent, descent, glyphs, characters)

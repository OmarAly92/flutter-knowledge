import argparse
import json
import sys

try:
    import numpy as np
    from PIL import Image
except ImportError:
    print('error: install dependencies first: python3 -m pip install --user pillow numpy', file=sys.stderr)
    sys.exit(2)

SEARCH = 20
CONTRAST = 5
SAME = 8
LARGE = 64
WHOLE = 0.8
LEAST_ALIKE, MOST_ALIKE = 4, 24
SURE = 0.96
LEAST_FIT = 0.45
LEAST_SIZE, MOST_SIZE = 0.35, 1.8
TURNS_ALIKE = 0.85
RIM = (2, 0, -1, -3)
MOST_WAYS = 5
LEAST_TURN = 0.12
SEEN_OF_A_BLUR = 0.75
APART = 2.5
MOST_AROUND = 40
BLOCK = 16
SLIGHT = 2.5
WHOLLY_ROUND = 0.9
CORNERS = ('top left', 'top right', 'bottom right', 'bottom left')
SIDES = ('left', 'top', 'right', 'bottom')
PLACES = ('left of', 'above', 'right of', 'below')


def middle_of(shares, near):
    return float(np.median([size for size, share in shares.items() if share >= max(shares.values()) - near]))


def pixels(places):
    return np.floor(np.asarray(places) + 0.5).astype(int)


def is_solid(box):
    is_filled = box['kind'] != 'box' or len(box.get('fill', '')) == 7 or (box.get('gradient') and not box.get('sheer'))
    return is_filled and box.get('opacity', 1) > 0.95


def rgb(color):
    return np.array([int(color[at:at + 2], 16) for at in (1, 3, 5)], float)


def named(color):
    return '#%02x%02x%02x' % tuple(int(round(part)) for part in color)


def number(value):
    return f'{round(value * 2) / 2:g}'


class Pictures:
    def __init__(self, expected, actual, scale, texts):
        self.expected, self.actual, self.scale = expected.astype(float), actual.astype(float), scale
        self.height, self.width = expected.shape[:2]
        self.covered = np.zeros((self.height, self.width), bool)
        for text in texts:
            left, top, right, bottom = (int(round(text[edge] * scale)) for edge in ('x', 'y', 'right', 'bottom'))
            self.cover(left - 4, top - 4, right + 4, bottom + 4)

    def cover(self, left, top, right, bottom, mask=None):
        (self.covered if mask is None else mask)[max(0, top):max(0, bottom), max(0, left):max(0, right)] = True

    def at(self, picture, x, y):
        x, y = pixels(x), pixels(y)
        inside = (x >= 0) & (x < self.width) & (y >= 0) & (y < self.height)
        found = np.full((*np.shape(x), 3), np.nan)
        found[inside] = picture[y[inside], x[inside]]
        return found


class Box:
    def __init__(self, data, pictures, later):
        scale = pictures.scale
        self.data, self.pictures, self.scale = data, pictures, scale
        self.edges = [int(round(edge * scale)) for edge in (data['x'], data['y'], data['x'] + data['w'], data['y'] + data['h'])]
        seen = data.get('seen')
        self.seen = [int(round(edge * scale)) for edge in seen] if seen else list(self.edges)
        self.seen = [max(0, self.seen[0]), max(0, self.seen[1]), min(pictures.width, self.seen[2]), min(pictures.height, self.seen[3])]
        self.radius = [size * scale for size in data.get('radius', [0] * 4)]
        self.covered = pictures.covered.copy()
        for other in later:
            left, top, right, bottom = (int(round(edge * scale)) for edge in (other['x'], other['y'], other['x'] + other['w'], other['y'] + other['h']))
            far = lambda along, way: max((round((shadow['blur'] * SEEN_OF_A_BLUR + shadow['spread'] + shadow[along] * way) * scale) for shadow in other.get('shadow', [])), default=0)
            whole = (left - max(0, far('x', -1)) - 4, top - max(0, far('y', -1)) - 4, right + max(0, far('x', 1)) + 4, bottom + max(0, far('y', 1)) + 4)
            sides = [whole] if is_solid(other) else [(whole[0], whole[1], whole[2], top + 4), (whole[0], bottom - 4, whole[2], whole[3]), (whole[0], top, left + 4, bottom), (right - 4, top, whole[2], bottom)]
            for side in sides:
                pictures.cover(*side, self.covered)
        self.moved = [0.0, 0.0, 0.0, 0.0]
        self.found = [None] * 4
        self.is_found = False

    def free(self, x, y):
        x, y = pixels(x), pixels(y)
        inside = (x >= 0) & (x < self.pictures.width) & (y >= 0) & (y < self.pictures.height)
        found = np.zeros(np.shape(x), bool)
        found[inside] = ~self.covered[y[inside], x[inside]]
        return found

    def edge(self, side, near, slide):
        axis = 1 if side in (1, 3) else 0
        start, stop = self.edges[1 - axis], self.edges[3 - axis]
        ends = {0: (0, 3), 1: (0, 1), 2: (1, 2), 3: (3, 2)}[side]
        first, last = start + self.radius[ends[0]] + 3, stop - self.radius[ends[1]] - 3
        if self.edges[side] != self.seen[side] or stop - start < 6:
            return []
        middle = (start + stop - 1) / 2
        along = np.unique(np.linspace(first, last, 7).round()) if last - first >= 4 else np.unique(np.round([middle - 1, middle, middle + 1]))
        inward = 1 if side < 2 else -1
        line = self.edges[side] if side < 2 else self.edges[side] - 1
        found = []
        for place in along:
            offsets = np.arange(-SEARCH * self.scale, SEARCH * self.scale + 1)
            def points(offsets, shift=0, slid=0):
                across = line + shift + offsets * inward
                beside = np.full_like(across, place + slid, dtype=float)
                return (across, beside) if axis == 0 else (beside, across)
            own = np.array([-3.0, -2.0, -1.0, 0.0, 1.0])
            places = points(own)
            nearby, is_free = self.pictures.at(self.pictures.expected, *places), self.free(*places)
            if not is_free.all() or np.isnan(nearby).any():
                continue
            outside, inside = nearby[0], nearby[3]
            step = inside - outside
            if np.abs(step).max() < CONTRAST or np.abs(nearby[1] - outside).max() > np.abs(step).max() / 3:
                continue
            colors = self.pictures.at(self.pictures.actual, *points(offsets.astype(float), near, slide))
            share = ((colors - outside) @ step) / (step @ step)
            before = ((nearby[1:] - outside) @ step) / (step @ step)
            first_rise = next((one for one in range(1, 4) if before[one - 1] < 0.5 <= before[one]), 2)
            own_part = first_rise - 3 + (0.5 - before[first_rise - 1]) / max(before[first_rise] - before[first_rise - 1], 1e-6)
            rises = [at for at in range(1, len(share)) if share[at - 1] < 0.5 <= share[at] < 1.6]
            found.append([near + (offsets[at - 1] + (0.5 - share[at - 1]) / (share[at] - share[at - 1]) - own_part) * inward for at in rises])
        return self.agreed(found, near)

    def agreed(self, found, near):
        every = sorted(shift for some in found for shift in some)
        ways = []
        while every:
            near_first = [shift for shift in every if shift - every[0] <= 1.5]
            every = every[len(near_first):]
            count = sum(any(near_first[0] <= shift <= near_first[-1] for shift in some) for some in found)
            if count >= max(2, len(found) / 2):
                ways.append(float(np.median(near_first)))
        return sorted(ways, key=lambda shift: abs(shift - near))[:MOST_WAYS]

    def by_border(self, side, near):
        line = self.data.get('border', {}).get(SIDES[side])
        if not line or line['style'] != 'solid' or len(line['color']) > 7:
            return []
        points, _ = self.outline(line['width'] * self.scale / 2 - 0.5, [SIDES[side]])
        points = points[self.free(points[:, 0], points[:, 1])] if len(points) else points
        if len(points) < 6:
            return []
        wanted, shares = rgb(line['color']), {}
        for shift in range(-SEARCH * self.scale, SEARCH * self.scale + 1):
            move = (near + shift, 0) if side in (0, 2) else (0, near + shift)
            shares[shift] = (np.abs(self.pictures.at(self.pictures.actual, points[:, 0] + move[0], points[:, 1] + move[1]) - wanted).max(1) <= SAME).mean()
        tops = [shift for shift, share in shares.items() if share > 0.7 and share >= max(shares.get(shift - 1, 0), shares.get(shift + 1, 0))]
        return [float(near + shift) for shift in sorted(tops, key=abs)[:MOST_WAYS]]

    def rim(self):
        left, top, right, bottom = self.edges[0], self.edges[1], self.edges[2] - 1, self.edges[3] - 1
        most = min(right - left, bottom - top) / 2
        first, second, third, fourth = (min(size, most) for size in self.radius)
        rows = []
        for start, stop, place, normal in ((left + first, right - second, top, (0, -1)), (left + fourth, right - third, bottom, (0, 1)), (top + first, bottom - fourth, left, (-1, 0)), (top + second, bottom - third, right, (1, 0))):
            for along in np.arange(start, stop + 1, 3.0):
                rows.append((along, place, *normal) if normal[0] == 0 else (place, along, *normal))
        for x, y, size, begin in ((left + first, top + first, first, np.pi), (right - second, top + second, second, -np.pi / 2), (right - third, bottom - third, third, 0), (left + fourth, bottom - fourth, fourth, np.pi / 2)):
            for at in np.arange(1, size * np.pi / 2, 1.5):
                rows.append((x + size * np.cos(begin + at / size), y + size * np.sin(begin + at / size), np.cos(begin + at / size), np.sin(begin + at / size)))
        x, y, across, down = np.array(rows, float).T
        keep = self.free(x, y) & (x >= self.seen[0]) & (x <= self.seen[2] - 1) & (y >= self.seen[1]) & (y <= self.seen[3] - 1)
        for side, off in ((0, across < -0.7), (1, down < -0.7), (2, across > 0.7), (3, down > 0.7)):
            if self.edges[side] != self.seen[side]:
                keep &= ~off
        x, y, across, down = x[keep], y[keep], across[keep], down[keep]
        colors = np.stack([self.pictures.at(self.pictures.expected, x + across * step, y + down * step) for step in RIM]) if len(x) else np.zeros((len(RIM), 0, 3))
        told = ~np.isnan(colors).any((0, 2)) & (np.abs(colors - colors[-1]).max(2).max(0) >= CONTRAST)
        return x[told], y[told], across[told], down[told], colors[:, told]

    def fit(self, moved, rim):
        rings = self.rings(moved, rim)
        return None if rings is None else float(rings.mean())

    def rings(self, moved, rim):
        x, y, across, down, colors = rim
        if len(x) < 8:
            return None
        placed = self.held(x, y, moved)
        now = np.stack([self.pictures.at(self.pictures.actual, placed[0] + across * step, placed[1] + down * step) for step in RIM])
        contrast = np.abs(colors - colors[-1]).max(2).max(0)
        return (np.nan_to_num(np.abs(now - colors).max(2), nan=999) <= np.clip(contrast * 0.35, LEAST_ALIKE, MOST_ALIKE)).mean(1)

    def held(self, x, y, moved):
        reach = max(self.radius) + 1
        def put(at, start, stop, first, last):
            share = np.clip((at - start) / max(1, stop - start), 0, 1)
            return at + np.where(at <= start + reach, first, np.where(at >= stop - 1 - reach, last, first * (1 - share) + last * share))
        return put(x, self.edges[0], self.edges[2], moved[0], moved[2]), put(y, self.edges[1], self.edges[3], moved[1], moved[3])

    def settle(self, places):
        rim, tried = self.rim(), []
        for near in places:
            whole = [*near, *near]
            share = self.fit(whole, rim)
            if share is not None and share >= SURE:
                self.moved, self.found, self.is_found = whole, whole[:], True
                return
        for near in places:
            ways = [self.edge(side, near[side % 2], near[1 - side % 2]) or self.by_border(side, near[side % 2]) for side in range(4)]
            if any(ways):
                tried.append((*self.best_of(ways, near, rim), near))
        worth, moved, found, place = max(tried, key=lambda one: one[0], default=(0, None, None, places[0]))
        self.is_found = worth >= LEAST_FIT or (moved is not None and len(rim[0]) < 8)
        self.moved, self.found = (moved, found) if self.is_found else ([*place, *place], [None] * 4)

    def stay(self, near):
        for side in range(4):
            if self.found[side] is not None and abs(self.moved[side] - near[side % 2]) >= 1 and self.ends_at(side, near):
                self.moved[side] = self.found[side] = near[side % 2]

    def ends_at(self, side, near):
        axis = side % 2
        ends = {0: (0, 3), 1: (0, 1), 2: (1, 2), 3: (3, 2)}[side]
        along = np.linspace(self.edges[1 - axis] + self.radius[ends[0]] + 3, self.edges[3 - axis] - self.radius[ends[1]] - 4, 15)
        line, inward = (self.edges[side], 1) if side < 2 else (self.edges[side] - 1, -1)
        def colors(picture, step, move=(0, 0)):
            across, beside = np.full(len(along), line + inward * step + move[axis]), along + move[1 - axis]
            return self.pictures.at(picture, *((across, beside) if axis == 0 else (beside, across)))
        inside = colors(self.pictures.actual, 2, near)
        is_own = np.abs(inside - colors(self.pictures.expected, 2)).max(1) <= LEAST_ALIKE
        return (is_own & (np.abs(inside - colors(self.pictures.actual, -2, near)).max(1) >= CONTRAST)).mean() >= 0.8

    def stands_at(self, near):
        return sum(bool(self.edge(side, near[side % 2], near[1 - side % 2]) or self.by_border(side, near[side % 2])) for side in range(4)) >= 3

    def best_of(self, ways, near, rim):
        best = [*near, *near]
        for axis in (0, 1, 0):
            pairs = [(one, other) for one in [*ways[axis], None] for other in [*ways[axis + 2], None]]
            def told(pair):
                one, other = (pair[0] if pair[0] is not None else pair[1] if not ways[axis] else near[axis], pair[1] if pair[1] is not None else pair[0] if not ways[axis + 2] else near[axis])
                return (near[axis] if one is None else one, near[axis] if other is None else other)
            def worth(pair):
                moved = [*best]
                moved[axis], moved[axis + 2] = told(pair)
                size = self.edges[axis + 2] - self.edges[axis]
                if not LEAST_SIZE <= (size + moved[axis + 2] - moved[axis]) / size <= MOST_SIZE:
                    return -1
                share = self.fit(moved, rim)
                return (share or 0) - 0.002 * abs(moved[axis + 2] - moved[axis]) / self.scale - 0.001 * abs(moved[axis] - near[axis]) / self.scale
            chosen = max(pairs, key=worth)
            best[axis], best[axis + 2] = told(chosen)
        share = self.fit(best, rim)
        return (share or 0) - 0.001 * max(map(abs, best)) / self.scale, best, [best[side] if best[side] in ways[side] or (self.fit(best, self.along(side, rim)) or 0) >= 0.7 else None for side in range(4)]

    def along(self, side, rim):
        x, y, across, down, colors = rim
        own = [across < -0.99, down < -0.99, across > 0.99, down > 0.99][side]
        return x[own], y[own], across[own], down[own], colors[:, own]

    def inner(self):
        left, top, right, bottom = self.seen
        less = max(1, min(5, (right - left) // 3, (bottom - top) // 3))
        x, y = np.meshgrid(np.arange(left + less, right - less), np.arange(top + less, bottom - less))
        most = 4000
        if x.size > most:
            step = int(np.ceil(np.sqrt(x.size / most)))
            x, y = x[::step, ::step], y[::step, ::step]
        x, y = x.ravel(), y.ravel()
        keep = self.free(x, y)
        x, y = x[keep], y[keep]
        width, height = max(1, self.edges[2] - self.edges[0]), max(1, self.edges[3] - self.edges[1])
        across, down = (x - self.edges[0]) / width, (y - self.edges[1]) / height
        return self.pictures.at(self.pictures.expected, x, y), self.pictures.at(self.pictures.actual, *self.carried(x, y)), across, down

    def is_at_the_rim(self, side):
        limit = (self.pictures.width, self.pictures.height)[side % 2]
        return self.edges[side] <= 0 if side < 2 else self.edges[side] >= limit

    def size(self, least):
        words = []
        for name, one, other, own in (('width', 0, 2, self.data['w']), ('height', 1, 3, self.data['h'])):
            shifts = [self.moved[side] if self.found[side] is not None else 0.0 if self.is_at_the_rim(side) else None for side in (one, other)]
            if None in shifts or (self.found[one] is None and self.found[other] is None):
                continue
            more = (shifts[1] - shifts[0]) / self.scale
            if abs(more) >= least:
                words.append(f'{name} {number(own + more)} instead of {number(own)}')
        return words

    def thin(self):
        left, top, right, bottom = self.seen
        is_row = right - left >= bottom - top
        length = np.arange(left + 2, right - 2, 6) if is_row else np.arange(top + 2, bottom - 2, 6)
        middle = (top + bottom - 1) / 2 if is_row else (left + right - 1) / 2
        x, y = (length, np.full_like(length, middle, dtype=float)) if is_row else (np.full_like(length, middle, dtype=float), length)
        keep = self.free(x, y)
        x, y = x[keep].astype(float), y[keep].astype(float)
        if len(x) < 2:
            return []
        expected = self.pictures.at(self.pictures.expected, x, y)
        reach = range(-4, 5)
        shift = (self.moved[0], self.moved[1])
        around = np.stack([self.pictures.at(self.pictures.actual, x + shift[0] + (0 if is_row else one), y + shift[1] + (one if is_row else 0)) for one in reach])
        far = np.nanmin(np.abs(around - expected).max(2), 0)
        there = (far <= SAME).mean()
        return [] if there >= 0.7 else [f'{named(np.median(expected, 0))} is {"missing" if there < 0.2 else f"there for {there:.0%} of its length"}']

    def fill(self):
        if 'fill' not in self.data and (not self.data.get('gradient') or self.data.get('sheer')):
            return []
        if min(self.seen[2] - self.seen[0], self.seen[3] - self.seen[1]) <= 3 * self.scale:
            return self.thin()
        expected, actual, across, down = self.inner()
        keep = ~np.isnan(actual).any(1)
        expected, actual, across, down = expected[keep], actual[keep], across[keep], down[keep]
        if len(expected) < 12:
            return []
        if self.data.get('gradient'):
            worst = 0
            for row in range(3):
                for column in range(3):
                    zone = (np.minimum(across * 3, 2).astype(int) == column) & (np.minimum(down * 3, 2).astype(int) == row)
                    if zone.sum() >= 12:
                        worst = max(worst, np.abs(expected[zone].mean(0) - actual[zone].mean(0)).max())
            return [f'its gradient is {worst:.0f} of 255 off'] if worst > 10 else []
        usual = np.median(expected, 0)
        plain = np.abs(expected - usual).max(1) <= 2
        if plain.sum() < max(12, len(expected) * 0.3):
            return []
        actual = actual[plain]
        color = np.median(actual, 0)
        if np.abs(color - usual).max() >= 3:
            return [f'fill {named(color)} instead of {named(usual)}']
        missing = (np.abs(actual - usual).max(1) > 12).mean()
        return [f'{missing:.0%} of its fill {named(usual)} is not there'] if missing > 0.15 else []

    def outline(self, inset, sides, radius=None):
        left, top, right, bottom = self.edges[0] + inset, self.edges[1] + inset, self.edges[2] - 1 - inset, self.edges[3] - 1 - inset
        radius = [max(0.0, size - inset) for size in radius or self.radius]
        points, is_arc = [], []
        def straight(x0, y0, x1, y1):
            count = int(max(abs(x1 - x0), abs(y1 - y0)))
            for at in range(0, count + 1) if count > 0 else []:
                points.append((x0 + (x1 - x0) * at / count, y0 + (y1 - y0) * at / count))
                is_arc.append(False)
        def arc(x, y, size, start):
            for at in range(1, int(size * np.pi / 2)):
                turn = start + at / size
                points.append((x + size * np.cos(turn), y + size * np.sin(turn)))
                is_arc.append(True)
        whole = len(sides) == 4
        gap = 0 if whole else 3
        if 'top' in sides:
            straight(left + radius[0] + gap, top, right - radius[1] - gap, top)
        if whole:
            arc(right - radius[1], top + radius[1], radius[1], -np.pi / 2)
        if 'right' in sides:
            straight(right, top + radius[1] + gap, right, bottom - radius[2] - gap)
        if whole:
            arc(right - radius[2], bottom - radius[2], radius[2], 0)
        if 'bottom' in sides:
            straight(right - radius[2] - gap, bottom, left + radius[3] + gap, bottom)
        if whole:
            arc(left + radius[3], bottom - radius[3], radius[3], np.pi / 2)
        if 'left' in sides:
            straight(left, bottom - radius[3] - gap, left, top + radius[0] + gap)
        if whole:
            arc(left + radius[0], top + radius[0], radius[0], np.pi)
        return np.array(points, float).reshape(-1, 2), np.array(is_arc, bool)

    def carried(self, x, y):
        width, height = max(1, self.edges[2] - self.edges[0]), max(1, self.edges[3] - self.edges[1])
        across, down = (x - self.edges[0]) / width, (y - self.edges[1]) / height
        return x + self.moved[0] * (1 - across) + self.moved[2] * across, y + self.moved[1] * (1 - down) + self.moved[3] * down

    def turned(self, inset, is_there):
        most = min(self.edges[2] - self.edges[0], self.edges[3] - self.edges[1]) / 2
        shares = {}
        for size in np.arange(0, min(most, max(self.radius) * 1.6) + 1, self.scale / 2):
            points, _ = self.outline(inset, SIDES, [size] * 4)
            reach = max(size, max(self.radius))
            x, y = points[:, 0], points[:, 1]
            at_corner = (np.minimum(x - self.edges[0], self.edges[2] - x) < reach) & (np.minimum(y - self.edges[1], self.edges[3] - y) < reach)
            x, y = x[at_corner], y[at_corner]
            keep = self.free(x, y)
            if keep.sum() >= 12:
                shares[size / self.scale] = is_there(*self.carried(x[keep], y[keep])).mean()
        best = max(shares.values(), default=0)
        return float(np.mean([size for size, share in shares.items() if share >= best - 0.03])) if best >= 0.75 else None

    @property
    def is_even(self):
        return len(set(self.data.get('radius', [0]))) == 1

    def mixed(self, color, x, y):
        if len(color) == 7:
            return rgb(color)
        drawn = self.pictures.at(self.pictures.expected, x, y)
        usual = np.median(drawn, 0)
        inside = self.pictures.at(self.pictures.expected, *self.inward(x, y))
        is_plain = (np.abs(drawn - usual).max(1) <= SAME).mean() >= 0.8
        return usual if is_plain and np.abs(np.median(inside, 0) - usual).max() >= CONTRAST else None

    def inward(self, x, y):
        middle = (self.edges[0] + self.edges[2]) / 2, (self.edges[1] + self.edges[3]) / 2
        return x + np.sign(middle[0] - x) * 4 * self.scale, y + np.sign(middle[1] - y) * 4 * self.scale

    def border(self):
        kinds = {}
        for side, line in self.data.get('border', {}).items():
            if line['width'] * self.scale >= 1:
                kinds.setdefault((line['width'], line['style'], line['color']), []).append(side)
        words = []
        for (width, style, color), sides in kinds.items():
            points, is_arc = self.outline(width * self.scale / 2 - 0.5, sides)
            if len(points) == 0:
                continue
            x, y = points[:, 0], points[:, 1]
            keep = self.free(x, y) & (x >= self.seen[0]) & (x < self.seen[2]) & (y >= self.seen[1]) & (y < self.seen[3])
            x, y, is_arc = x[keep], y[keep], is_arc[keep]
            wanted = self.mixed(color, x, y) if len(x) >= 12 else None
            if wanted is None:
                continue
            def near(picture, x, y, reach):
                steps = range(-reach, reach + 1)
                far = np.stack([np.abs(self.pictures.at(picture, x + across, y + down) - wanted).max(1) for across in steps for down in steps])
                return np.nan_to_num(np.nanmin(np.where(np.isnan(far), 999, far), 0), nan=999) <= SAME
            expected = near(self.pictures.expected, x, y, 0 if style != 'solid' else 1)
            if expected.mean() < (0.6 if style == 'solid' else 0.2):
                continue
            there = self.carried(x, y)
            called = f"border {'' if style == 'solid' else style + ' '}{width:g} px {color}"
            if style == 'solid':
                actual = near(self.pictures.actual, *there, 2)
                share, arcs, lines = actual[expected].mean(), actual[expected & is_arc], actual[expected & ~is_arc]
                if share < 0.7:
                    words.append(f"{called} is {'missing' if share < 0.2 else f'there for {share:.0%} of its length'}")
                elif len(arcs) >= 12 and len(lines) >= 12 and arcs.mean() < 0.5 and lines.mean() > 0.8:
                    radius = self.turned(width * self.scale / 2 - 0.5, lambda x, y: near(self.pictures.actual, x, y, 1)) if self.is_even else None
                    words.append(f'{called} is missing at the corners' if radius is None else f"radius {round(radius)} instead of {number(self.data['radius'][0])}")
                elif share >= 0.7:
                    was, now = self.thickness(wanted, sides, self.pictures.expected, [0] * 4), self.thickness(wanted, sides, self.pictures.actual, self.moved)
                    if was and now and abs(now - was) >= 0.75 * self.scale:
                        words.append(f'{called} is {number(width + (now - was) / self.scale)} px wide')
                continue
            actual = near(self.pictures.actual, *there, 1)
            dashes = [int((line[1:] & ~line[:-1]).sum()) for line in (near(self.pictures.expected, x, y, 1), actual)]
            if actual.mean() < 0.2:
                words.append(f'{called} is missing')
            elif actual.mean() > 0.97 and dashes[1] <= 2:
                words.append(f'{called} is solid')
            elif self.is_even and self.radius[0] >= 3 and (turned := self.turned_dashes(width, near)) is not None:
                words.append(f"radius {round(turned)} instead of {number(self.data['radius'][0])}")
            elif dashes[0] >= 8 and abs(dashes[1] - dashes[0]) > dashes[0] * 0.15:
                words.append(f"{called} has {dashes[1]} {'dashes' if style == 'dashed' else 'dots'} instead of {dashes[0]}")
        return words

    def thickness(self, wanted, sides, picture, moved):
        counts = []
        for side in sides:
            index = SIDES.index(side)
            axis, sign = index % 2, 1 if index < 2 else -1
            start, stop = self.edges[1 - axis] + max(self.radius) + 4, self.edges[3 - axis] - max(self.radius) - 4
            along = np.linspace(start, stop, 9) if stop - start >= 12 else np.array([])
            steps = np.arange(-2, 6 * self.scale)
            beside, across = np.meshgrid(along, (self.edges[index] if index < 2 else self.edges[index] - 1) + sign * steps + moved[index])
            x, y = (across, beside) if axis == 0 else (beside, across)
            if len(along) and self.free(x[2], y[2]).mean() >= 0.8:
                counts += [int(line.sum()) for line in (np.abs(self.pictures.at(picture, x, y) - wanted).max(2) <= SAME).T]
        return float(np.median(counts)) if counts else None

    def turned_dashes(self, width, near):
        shares = {}
        for picture, moved in ((self.pictures.expected, False), (self.pictures.actual, True)):
            for size in np.arange(0, max(self.radius) * 2 + 1, self.scale):
                points, is_arc = self.outline(width * self.scale / 2 - 0.5, SIDES, [size] * 4)
                reach = max(self.radius) * 1.2
                x, y = points[:, 0], points[:, 1]
                corner = (np.minimum(x - self.edges[0], self.edges[2] - x) < reach) & (np.minimum(y - self.edges[1], self.edges[3] - y) < reach)
                x, y = x[corner], y[corner]
                keep = self.free(x, y)
                place = self.held(x[keep], y[keep], self.moved) if moved else (x[keep], y[keep])
                if keep.sum() >= 12:
                    shares[moved, size / self.scale] = near(picture, *place, 1).mean()
        def best(moved):
            own = {size: share for (which, size), share in shares.items() if which == moved}
            return middle_of(own, 0.03) if own else None, max(own.values(), default=0)
        (was, _), (now, share) = best(False), best(True)
        own = self.data['radius'][0]
        return now if was is not None and now is not None and share >= 0.4 and abs(was - own) <= max(2, own * 0.2) and abs(now - was) > max(3, own * 0.3) else None

    def corner(self, is_over_another):
        if self.edges != self.seen or not any(size >= 3 for size in self.radius):
            return []
        own, found, (x, y, across, down, colors) = self.data['radius'], {}, self.rim()
        for index, (side, below) in enumerate(((0, 1), (2, 1), (2, 3), (0, 3))):
            if is_over_another and not self.is_plain_around(index, side, below):
                continue
            turn = (across * (1 if side else -1) > 0.05) & (down * (1 if below == 3 else -1) > 0.05)
            rings = self.rings(self.moved, (x[turn], y[turn], across[turn], down[turn], colors[:, turn]))
            is_alike = rings is not None and min(rings[0], *rings[2:]) >= TURNS_ALIKE
            now = own[index] if is_alike else self.rounded(index, side, below)
            now = self.by_arc(index, side, below) if now is None else now
            if now is not None:
                found[index] = now
        sizes = [self.edges[axis + 2] - self.edges[axis] for axis in (0, 1)]
        shown = [size + self.moved[axis + 2] - self.moved[axis] for axis, size in enumerate(sizes)]
        is_round = lambda index, now: self.radius[index] * 2 >= min(sizes) * WHOLLY_ROUND and now * self.scale * 2 >= min(shown) * WHOLLY_ROUND
        is_off = lambda index, now: abs(now - own[index]) >= max(2, own[index] * LEAST_TURN) and not is_round(index, now)
        if self.is_even:
            now = float(np.median(list(found.values()))) if len(found) >= 2 else own[0]
            return [f'radius {round(now)} instead of {number(own[0])}'] if is_off(0, now) else []
        return [f'{CORNERS[index]} radius {round(now)} instead of {number(own[index])}' for index, now in found.items() if is_off(index, now)]

    def is_plain_around(self, index, side, down):
        inward = (1 if side == 0 else -1, 1 if down == 1 else -1)
        begin = (self.edges[side] - (0 if side == 0 else 1), self.edges[down] - (0 if down == 1 else 1))
        along = np.arange(0, self.radius[index] + 4 * self.scale, 2.0)
        x = np.concatenate([begin[0] + inward[0] * along, np.full(len(along), begin[0] - inward[0] * 3)])
        y = np.concatenate([np.full(len(along), begin[1] - inward[1] * 3), begin[1] + inward[1] * along])
        for picture, shift in ((self.pictures.expected, (0, 0)), (self.pictures.actual, (self.moved[side], self.moved[down]))):
            colors = self.pictures.at(picture, x + shift[0], y + shift[1])
            colors = colors[~np.isnan(colors).any(1)]
            if len(colors) and (colors.max(0) - colors.min(0)).max() > MOST_AROUND:
                return False
        return True

    def by_arc(self, index, side, down):
        most, own = min(self.edges[2] - self.edges[0], self.edges[3] - self.edges[1]) / 2, self.radius[index]
        across, below = (1 if side else -1), (1 if down == 3 else -1)
        corner = (self.edges[side] - (1 if side else 0), self.edges[down] - (1 if down == 3 else 0))
        away = np.arange(own + 2, own + 10, 2.0)
        away = away[away < most] if (away < most).any() else np.array([most])
        def usual(step):
            x = np.concatenate([corner[0] - across * away, np.full(len(away), corner[0] + across * step)])
            y = np.concatenate([np.full(len(away), corner[1] + below * step), corner[1] - below * away])
            colors = self.pictures.at(self.pictures.expected, x, y)
            colors = colors[~np.isnan(colors).any(1)]
            return np.median(colors, 0) if len(colors) else np.full(3, np.nan)
        inside, outside = usual(-3), usual(2)
        step = np.abs(inside - outside).max()
        if not step >= CONTRAST:
            return None
        def alike(size, picture, shift):
            turn = np.arange(0, np.pi / 2, min(0.4, 1 / max(size, 1)))
            x = corner[0] - across * (size - size * np.sin(turn))
            y = corner[1] - below * (size - size * np.cos(turn))
            rows = []
            for color, reach in ((inside, -1), (outside, 2)):
                at = x + across * np.sin(turn) * reach, y + below * np.cos(turn) * reach
                keep = self.free(*at)
                rows += list(np.abs(self.pictures.at(picture, at[0][keep] + shift[0], at[1][keep] + shift[1]) - color).max(1) <= max(4, step * 0.4))
            return float(np.mean(rows)) if len(rows) >= 6 else 0.0
        sizes = sorted({*np.arange(0, min(most, own * 2 + 4 * self.scale) + 0.1, self.scale), own}, key=lambda size: abs(size - own))
        if alike(own, self.pictures.expected, (0, 0)) < 0.8:
            return None
        shares = [alike(size, self.pictures.actual, (self.moved[side], self.moved[down])) for size in sizes]
        best = max(shares)
        return middle_of(dict(zip(sizes, shares)), 0.001) / self.scale if best >= 0.75 and best > shares[0] + 0.08 else self.data['radius'][index]

    def rounded(self, index, side, down):
        if not self.is_found:
            return None
        size = self.radius[index]
        space = int(min(max(size, max(self.radius)) + 4 * self.scale, (self.edges[2] - self.edges[0]) / 2, (self.edges[3] - self.edges[1]) / 2))
        if space < 4:
            return None
        way = (1 if side == 0 else -1, 1 if down == 1 else -1)
        begin = (self.edges[side] - (0 if side == 0 else 1), self.edges[down] - (0 if down == 1 else 1))
        along = np.arange(space)
        x, y = np.meshgrid(begin[0] + way[0] * along, begin[1] + way[1] * along)
        free = self.free(x, y)
        reaches = []
        for picture, shift in ((self.pictures.expected, (0, 0)), (self.pictures.actual, (self.moved[side], self.moved[down]))):
            at = lambda right, below: self.pictures.at(picture, np.array([begin[0] + right * way[0] + shift[0]]), np.array([begin[1] + below * way[1] + shift[1]]))[0]
            outside, inside = at(-2, -2), at(space - 1, 1)
            step = inside - outside
            if np.isnan(step).any() or np.abs(step).max() < CONTRAST:
                return None
            share = ((self.pictures.at(picture, x + shift[0], y + shift[1]) - outside) @ step) / (step @ step)
            reaches.append(np.array([next((at for at in along if row[at] >= 0.5), space) for row in share]))
        most = np.maximum(*reaches)
        told = np.array([free[row, :min(space, most[row] + 1)].all() for row in along])
        was, now = (float(reach[told].sum()) for reach in reaches)
        if told.mean() < 0.5:
            return None
        if size >= 3 and was > 1:
            return self.data['radius'][index] * np.sqrt(now / was)
        return self.data['radius'][index] + np.sqrt(max(0.0, now - was) / (1 - np.pi / 4)) / self.scale if told.mean() >= 0.9 else None

    def shadow(self):
        if not self.data.get('shadow'):
            return []
        reach = lambda side: max(one['blur'] / 2 + one['spread'] + (one['y'] if side % 2 else one['x']) * (1 if side > 1 else -1) for one in self.data['shadow'])
        for side in sorted(range(4), key=reach, reverse=True):
            off = self.shade(side) if reach(side) >= 4 else None
            if off is not None:
                return [f"its shadow is {'lighter' if off.sum() > 0 else 'darker'} than the design's, by {np.abs(off).max():.0f} of 255 {PLACES[side]} it"] if np.abs(off).max() >= 4 else []
        return []

    def shade(self, side):
        axis = side % 2
        if self.edges[side] != self.seen[side] or (self.found[side] is None and self.is_found):
            return None
        start, stop = self.edges[1 - axis], self.edges[3 - axis]
        ends = {0: (0, 3), 1: (0, 1), 2: (1, 2), 3: (3, 2)}[side]
        first, last = start + self.radius[ends[0]] + 4, stop - self.radius[ends[1]] - 4
        if last - first < 24:
            first, last = (start + stop) / 2 - (stop - start) * 0.18, (start + stop) / 2 + (stop - start) * 0.18
        along = np.linspace(first, last, max(4, min(60, int((last - first) / 6))))
        away = [self.edges[side] - step * self.scale / 2 if side < 2 else self.edges[side] - 1 + step * self.scale / 2 for step in (2, 4, 7)]
        beside, across = (one.ravel() for one in np.meshgrid(along, away))
        x, y = (across, beside) if axis == 0 else (beside, across)
        keep = self.free(x, y)
        x, y = x[keep], y[keep]
        if len(x) < 9:
            return None
        move = [0, 0]
        move[axis] = self.moved[side]
        move[1 - axis] = (self.moved[1 - axis] + self.moved[3 - axis]) / 2
        off = self.pictures.at(self.pictures.actual, x + move[0], y + move[1]) - self.pictures.at(self.pictures.expected, x, y)
        off = off[~np.isnan(off).any(1)]
        return np.median(off, 0) if len(off) >= 9 else None


def ink(patch):
    edge = np.concatenate([patch[0], patch[-1], patch[:, 0], patch[:, -1]])
    ground = np.median(edge, 0)
    return ground, np.abs(patch - ground).max(2) > 24


def smaller(picture, by):
    height, width = (size // by * by for size in picture.shape[:2])
    return picture[:height, :width].reshape(height // by, by, width // by, by, -1).mean((1, 3))


def drawing_off(data, pictures, places, moved):
    by = max(1, int(np.ceil(max(data['w'], data['h']) / LARGE)))
    if by == 1:
        return icon_off(data, pictures.expected, pictures.actual, pictures.scale, places, moved)
    less = [{shift / by for shift in some} for some in places]
    words = icon_off({**data, **{key: data[key] / by for key in 'xywh'}}, smaller(pictures.expected, by), smaller(pictures.actual, by), pictures.scale, less, moved)
    moved[:] = [shift * by for shift in moved]
    return words


def photo_off(data, pictures, places):
    scale = pictures.scale
    left, top, right, bottom = (int(round(edge * scale)) for edge in (data['x'], data['y'], data['x'] + data['w'], data['y'] + data['h']))
    def patch(picture, across=0, down=0):
        return picture[max(0, top + down):max(0, bottom + down), max(0, left + across):max(0, right + across)]
    lives = lambda some: some.size > 0 and some.reshape(-1, 3).std(0).max() > 6
    drawn = patch(pictures.expected)
    if not lives(drawn):
        return []
    found = next((shown for across in sorted(places[0], key=abs) for down in sorted(places[1], key=abs) if lives(shown := patch(pictures.actual, round(across), round(down)))), None)
    if found is None:
        return ['is missing']
    size = min(data.get('radius', [0])) * scale
    if size < 4 or found.shape != drawn.shape or 'seen' in data:
        return []
    y, x = np.indices(drawn.shape[:2])
    x, y = np.minimum(x, drawn.shape[1] - 1 - x), np.minimum(y, drawn.shape[0] - 1 - y)
    away = np.where((x < size) & (y < size), np.hypot(size - x, size - y), 0)
    ground = np.median(drawn[away > size + 2], 0) if (away > size + 2).sum() >= 8 else None
    if ground is None or (np.abs(drawn[away > size + 2] - ground).max(1) <= 12).mean() < 0.8:
        return []
    is_ground = np.abs(found - ground).max(2) <= 12
    if is_ground[away > size + 2].mean() < 0.4:
        return [f"its corners are not as round as {number(size / scale)}"]
    rim = (away < size - 3) & (away > size * 0.8)
    return [f"its corners are rounder than {number(size / scale)}"] if rim.sum() >= 8 and is_ground[rim].mean() > 0.6 and (np.abs(drawn[rim] - ground).max(1) <= 12).mean() < 0.4 else []


def icon_off(data, drawn_picture, shown_picture, scale, places, moved):
    height, width = drawn_picture.shape[:2]
    left, top, right, bottom = (int(round(edge * scale)) for edge in (data['x'], data['y'], data['x'] + data['w'], data['y'] + data['h']))
    if left < 0 or top < 0 or right > width or bottom > height or right - left < 6 or bottom - top < 6:
        return []
    expected = drawn_picture[top:bottom, left:right]
    ground, drawn = ink(expected)
    if drawn.sum() < 12:
        return []
    best = (-1.0, 0, 0, None, None, None)
    reach = range(-3 * scale, 3 * scale + 1)
    tried = {(round(x) + across, round(y) + down): (abs(across) + abs(down)) / scale for x in places[0] for y in places[1] for across in reach for down in reach}
    for (across, down), apart in tried.items():
        y, x = top + down, left + across
        if y < 0 or x < 0 or y + bottom - top > height or x + right - left > width:
            continue
        patch = shown_picture[y:y + bottom - top, x:x + right - left]
        own, there = ink(patch)
        both = (drawn | there).sum()
        alike = ((drawn & there).sum() / both if both else 0) - 0.004 * apart
        if alike > best[0]:
            best = (alike, across, down, patch, own, there)
    alike, across, down, patch, own, there = best
    if patch is None:
        return []
    if alike < 0.4:
        return ['is missing' if there.sum() < drawn.sum() * 0.2 else 'is another icon']
    def color_of(picture, mask, ground):
        inked = picture[mask]
        strongest = np.argsort(-np.abs(inked - ground).sum(1))[:max(4, len(inked) * 3 // 10)]
        return np.median(inked[strongest], 0)
    was, now = color_of(expected, drawn, ground), color_of(patch, there, own)
    words = [f'color {named(now)} instead of {named(was)}'] if np.abs(was - now).max() > 24 else []
    moved[:] = [across, down]
    return words


def away(shift, places):
    return min((shift - place for place in places), key=abs)


def holds(data, one):
    return data['x'] - 1 <= one['x'] and one['right'] <= data['x'] + data['w'] + 1 and data['y'] - 1 <= one['y'] and one['bottom'] <= data['y'] + data['h'] + 1


def around(data, texts):
    return next((text['text'] for text in texts if holds(data, text)), '')


def carried_along(data, shifts):
    inside = [shift for shift in shifts if holds(data, shift)]
    if not inside and shifts:
        middle = data['y'] + data['h'] / 2
        nearest = min(abs((shift['y'] + shift['bottom']) / 2 - middle) for shift in shifts)
        inside = [shift for shift in shifts if abs((shift['y'] + shift['bottom']) / 2 - middle) <= nearest + 4]
    return [float(np.median([shift[axis] for shift in inside])) if inside else 0.0 for axis in ('across', 'down')]


def is_same_behind(boxes, expected, actual, scale):
    beyond = np.ones((*expected.shape[:2], 1), float)
    for box in boxes:
        reach = max((one['blur'] + abs(one['spread']) + max(abs(one['x']), abs(one['y'])) for one in box.get('shadow', [])), default=0) + 4
        left, top = (max(0, int((box[edge] - reach) * scale)) for edge in ('x', 'y'))
        beyond[top:int((box['y'] + box['h'] + reach) * scale), left:int((box['x'] + box['w'] + reach) * scale)] = 0
    whole = smaller(beyond, BLOCK)[..., 0] == 1
    off = np.abs(smaller(expected.astype(float), BLOCK) - smaller(actual.astype(float), BLOCK)).max(2)
    return whole.any() and (off[whole] > SLIGHT).mean() < 0.01


def check(design, expected, actual, shifts=(), front=False):
    texts, boxes = ([one for one in design.get(kind, []) if not (front and one.get('behind'))] for kind in ('texts', 'boxes'))
    under = [text for text in design.get('texts', []) if front and text.get('behind') and any(is_solid(box) and holds(box, text) for box in boxes)]
    pictures = Pictures(expected, actual, design['scale'], [text for text in design.get('texts', []) if text not in under])
    has_ground = not front or is_same_behind(boxes, expected, actual, design['scale'])
    placed, found = [], []
    for index, data in enumerate(boxes):
        holders = [box for box in placed if box.is_found and box.data['x'] - 1 <= data['x'] and box.data['y'] - 1 <= data['y'] and box.data['x'] + box.data['w'] + 1 >= data['x'] + data['w'] and box.data['y'] + box.data['h'] + 1 >= data['y'] + data['h']]
        holder = min(holders, key=lambda box: box.data['w'] * box.data['h']) if holders else None
        along = [shift * design['scale'] for shift in carried_along(data, shifts)]
        near = [holder.moved[0], holder.moved[1]] if holder and not any(holds(data, shift) for shift in shifts) else [0.0 if abs(along[0]) < 1 else along[0], along[1]]
        near, moved = [float(np.floor(shift + 0.5)) for shift in near], [0.0, 0.0]
        places = [{0.0, along[axis], *((holder.moved[axis], holder.moved[axis + 2], (holder.moved[axis] + holder.moved[axis + 2]) / 2) if holder else ())} for axis in (0, 1)]
        stands = near
        if data['kind'] == 'icon':
            words = drawing_off(data, pictures, places, moved)
            stands = moved if any(moved) else near
        elif data['kind'] == 'picture':
            words = photo_off(data, pictures, places)
        elif data['kind'] == 'box':
            box = Box(data, pictures, boxes[index + 1:])
            ways = [near, [0.0, 0.0]] if max(map(abs, near)) >= 1 else [near]
            if len(ways) > 1 and any(holds(data, shift) for shift in shifts) and box.stands_at(near):
                ways = [near]
            box.settle(ways[::-1] if data['h'] >= WHOLE * design['height'] else ways)
            is_over_another = not (holder or has_ground)
            if is_over_another:
                box.stay(near)
            placed.append(box)
            stands = [(box.moved[axis] + box.moved[axis + 2]) / 2 for axis in (0, 1)]
            border = box.border()
            is_told = bool(around(data, texts))
            whole = [None not in (box.found[axis], box.found[axis + 2]) and abs(box.moved[axis] - box.moved[axis + 2]) < 1.5 * design['scale'] for axis in (0, 1)]
            moved = [(box.moved[axis] + box.moved[axis + 2]) / 2 if whole[axis] else 0 for axis in (0, 1)]
            if is_told:
                is_known = any(holds(data, shift) for shift in shifts)
                moved = [shift if is_known and abs(away(shift, places[axis])) >= APART * design['scale'] else 0 for axis, shift in enumerate(moved)]
            words = [*box.size(3 if is_told else 1.5), *box.fill(), *border, *([] if border else box.corner(is_over_another)), *([] if is_over_another else box.shadow())]
        else:
            words = []
        moved = [round(shift * 2) / 2 if abs(shift) >= 2 else 0 for shift in (away(moved[axis], places[axis]) / design['scale'] if moved[axis] else 0 for axis in (0, 1))]
        if words or any(moved):
            found.append({**{key: data[key] for key in ('kind', 'x', 'y', 'w', 'h')}, 'name': data.get('name', ''), 'near': around(data, texts), 'off': words, 'moved': moved, 'stands': [round(shift / design['scale'] * 2) / 2 for shift in stands]})
    return found


def main():
    parser = argparse.ArgumentParser(description='Check each box and icon of a design in the picture of the app.')
    parser.add_argument('--design', required=True, help='The .json that capture_html.py wrote beside the picture of the design')
    parser.add_argument('--expected', required=True)
    parser.add_argument('--actual', required=True)
    parser.add_argument('--shifts', default='[]', help='How far each text of the design has moved in the app: [{x, y, right, bottom, across, down}] in points')
    parser.add_argument('--front', action='store_true', help='Only what lies over the page, such as an open sheet')
    args = parser.parse_args()
    with open(args.design, encoding='utf-8') as file:
        design = json.load(file)
    expected, actual = (np.asarray(Image.open(path).convert('RGB')) for path in (args.expected, args.actual))
    if expected.shape != actual.shape:
        print(json.dumps({'error': 'the pictures have different sizes'}))
        return 2
    print(json.dumps(check(design, expected, actual, json.loads(args.shifts), args.front), ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.exit(main())

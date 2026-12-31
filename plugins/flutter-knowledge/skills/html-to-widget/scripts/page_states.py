import difflib
import re

COLOR = re.compile(r'#[0-9a-f]{6,8}\b')
PLACE = re.compile(r'@(-?[\d.]+),(-?[\d.]+)')
WIDE = re.compile(r'@\S+ ([\d.]+)x[\d.]+')
HELD = re.compile(r' (?:over|fixed)\b')
HEAD = re.compile(r'## (.+) \(.*, (\d+)x\d+ at ')
LEAST_TURNED = 3


def depth(line):
    return len(line) - len(line.lstrip())


def place(line):
    found = PLACE.search(line)
    return found and (float(found[1]), float(found[2]))


def is_mirrored(old, new, width):
    was, now, wide = place(old), place(new), WIDE.search(old)
    if not was or not now or not wide or abs(was[0] - now[0]) <= 1:
        return None
    return abs(width - was[0] - float(wide[1]) - now[0]) <= 1


class Moves:
    def __init__(self, is_turned, width):
        self.is_turned, self.width = is_turned, width
        self.above, self.beside = {}, {}

    def forget(self, lines):
        least = min(map(depth, lines))
        self.beside = {**{deep: shift if deep < least else None for deep, shift in self.beside.items()}, least: None}

    def is_new(self, old, new):
        deep, was, now = depth(new), place(old), place(new)
        self.above = {at: shift for at, shift in self.above.items() if at < deep}
        self.beside = {at: shift for at, shift in self.beside.items() if at <= deep}
        if not was or not now:
            return False
        shift, is_held = (round(now[0] - was[0], 1), round(now[1] - was[1], 1)), bool(HELD.search(new))
        parent = self.above[max(self.above)] if self.above else None
        sibling = self.beside.get(deep, parent)
        self.above[deep] = shift
        if not is_held:
            self.beside[deep] = shift
        if parent is None or shift == parent or (self.is_turned and is_mirrored(old, new, self.width)):
            return False
        return is_held or (sibling is not None and shift != sibling)


def apart(base, text):
    head, *lines = text.splitlines()
    first, *before = base.splitlines()
    name, width = HEAD.match(first)[1], int(HEAD.match(head)[2])
    if [COLOR.sub('#', line) for line in before] == [COLOR.sub('#', line) for line in lines]:
        colors = dict.fromkeys(pair for old, new in zip(before, lines) for pair in zip(COLOR.findall(old), COLOR.findall(new)) if pair[0] != pair[1])
        return '\n'.join([f"{head}: as {name}, {'in other colors:' if colors else 'the same layout'}", *([', '.join(f'{new} for {old}' for old, new in colors)] if colors else [])])
    steps = difflib.SequenceMatcher(None, *([PLACE.sub('@', line) for line in some] for some in (before, lines)), autojunk=False).get_opcodes()
    turned = [is_mirrored(old, new, width) for how, begin, end, start, stop in steps if how == 'equal' for old, new in zip(before[begin:end], lines[start:stop])]
    moves, found = Moves(turned.count(True) > max(LEAST_TURNED, 2 * turned.count(False)), width), []
    for how, begin, end, start, stop in steps:
        old, new = before[begin:end], lines[start:stop]
        if how == 'equal':
            found += [f'> {now.strip()} (was {PLACE.search(was)[0]})' for was, now in zip(old, new) if moves.is_new(was, now)]
        else:
            found += [*(f'- {line.strip()}' for line in old), *(f'+ {line}' for line in new)]
            moves.forget([*old, *new])
    how = f"{head}: as {name}{', from right to left' if moves.is_turned else ''}"
    return '\n'.join([f'{how}, except', *found] if found else [how])

const TAPS = ['button', 'link', 'tappable'];
const COLORS = ['ink', 'fill'];
const ASPECTS = [COLORS, ['edge'], ['weight'], ['drawn'], ['rest']];
const DRAWN = new Set(['text', 'icon', 'picture', 'label', 'image']);
const NAMED = { ffffff: 'white', '000000': 'black', gradient: 'a gradient' };
const VAGUE = /^(?:icons?|ic|im(?:g|age)|pic(?:ture)?|another)$/i;
const STATE = /^(?:(?:un|in|de)?(?:active|selected|checked|filled|marked|read)|(?:dis|en)abled|on|off|fill|full|half|empty|blank|outlined?|border|line|bold|solid|light|dark|check|tick|done|added|open|closed?|up|down)$/i;
const MOST_NAMES = 5;
const MOST_LOOKS = 4;

export const LOOKS = `
  String shadeOf(Object? color) {
    final value = color is Color ? tried(() => (color as dynamic).toARGB32()) ?? tried(() => (color as dynamic).value) : null;
    if (value is! int || value >>> 28 == 0) return '';
    final text = value.toRadixString(16).padLeft(8, '0');
    return text.startsWith('ff') ? text.substring(2) : text.substring(2) + text.substring(0, 2);
  }
  String tintOf(dynamic picture) {
    final own = shadeOf(tried(() => picture.color));
    if (own.isNotEmpty) return own;
    final text = '\${tried(() => picture.colorFilter)}';
    final parts = [for (final part in RegExp(r'(?:alpha|red|green|blue): ([\\d.]+)').allMatches(text)) (double.parse(part[1]!) * 255).round()];
    if (parts.length == 4) return shadeOf(Color.fromARGB(parts[0], parts[1], parts[2], parts[3]));
    final code = RegExp('0x([0-9a-f]{8})').firstMatch(text);
    return code == null ? '' : shadeOf(Color(int.parse(code[1]!, radix: 16)));
  }
  bool isGlyph(String text) => text.isNotEmpty && text.runes.every((rune) => rune >= 0xE000 && rune <= 0xF8FF || rune >= 0xF0000);
  Object? decorationOf(dynamic one) => const ['DecoratedBox', 'Ink'].contains('\${one.runtimeType}') ? tried(() => one.decoration) : null;
  String fillIn(Element element) {
    final dynamic one = element.widget;
    if (const ['ColoredBox', 'PhysicalModel', 'PhysicalShape'].contains('\${one.runtimeType}')) return shadeOf(tried(() => one.color));
    final dynamic decoration = decorationOf(one);
    if (decoration is! BoxDecoration && decoration is! ShapeDecoration) return '';
    return decoration.gradient != null ? 'gradient' : shadeOf(decoration.color);
  }
  String edgeIn(Element element) {
    final dynamic one = element.widget;
    final decoration = decorationOf(one);
    final shape = decoration is BoxDecoration ? decoration.border : decoration is ShapeDecoration ? decoration.shape : '\${one.runtimeType}' == 'Material' ? tried(() => one.shape) : null;
    final sides = shape is BoxBorder ? [shape.bottom, shape.top] : shape is OutlinedBorder ? [shape.side] : const <BorderSide>[];
    final thinnest = shape is BoxBorder && !shape.isUniform ? 1 : 0;
    for (final side in sides) {
      final shade = side.width > thinnest && side.style != BorderStyle.none ? shadeOf(side.color) : '';
      if (shade.isNotEmpty) return '\$shade \${side.width}';
    }
    return '';
  }
  bool takesTap(List<String> item) => item[5].isEmpty && item[2].split(',').any(const [${TAPS.map((mark) => `'${mark}'`).join(', ')}].contains);
  final targets = {for (final item in items) if (takesTap(item)) holders[item]}..remove(null);
  final zones = <Element, (Element, List<String>)>{};
  (Element, List<String>) zoneOf(Element target) {
    final own = (target.findRenderObject() as RenderBox).size;
    var root = target;
    var path = 0;
    var isNear = true;
    target.visitAncestorElements((parent) {
      path = Object.hash(path, parent.widget.runtimeType);
      if (!isNear) return true;
      final around = parent is RenderObjectElement ? parent.renderObject : null;
      isNear = !targets.contains(parent) && (parent is! RenderObjectElement || around is RenderBox && around.hasSize && around.size.width <= own.width + 24 && around.size.height <= own.height + 24);
      if (isNear) root = parent;
      return true;
    });
    var edge = '';
    final drawn = <String>[];
    final rest = <Object?>[];
    void seek(Element element) {
      if (element != target && targets.contains(element)) return;
      final dynamic one = element.widget;
      final name = '\${one.runtimeType}';
      final (fill, side) = (fillIn(element), edgeIn(element));
      if (edge.isEmpty) edge = side;
      if (fill.isNotEmpty || side.isNotEmpty) rest.addAll([fill, side]);
      final decoration = decorationOf(one);
      if (decoration is BoxDecoration) rest.addAll([for (final Object? part in [decoration.gradient, decoration.image, ...?decoration.boxShadow]) if (part != null) part]);
      if (one is RichText) {
        final text = one.text.toPlainText();
        if (isGlyph(text)) drawn.add(':\${text.runes.first.toRadixString(16)} \${one.text.style?.fontFamily}');
        rest.addAll([shadeOf(one.text.style?.color), one.text.style?.fontWeight, one.text.style?.decoration]);
      }
      if (const ['Image', 'SvgPicture'].contains(name)) {
        final file = (drawnIn(element)?.\$2 ?? '').replaceAll(RegExp('[;|]'), ' ');
        if (file.isNotEmpty) drawn.add(file);
        rest.add(tintOf(one));
      }
      onStage(element).forEach(seek);
    }
    seek(root);
    return (root, ['\${identityHashCode(target)}', '\$path', edge, drawn.join('|'), '\${Object.hashAll(rest)}']);
  }
  String lookOf(List<String> item, Element element) {
    final target = holders[item];
    if (target == null || !takesTap(item)) return '';
    final (root, [card, path, edge, drawn, rest]) = zones[target] ??= zoneOf(target);
    Element? inked = element.widget is RichText ? element : null;
    void seek(Element child) {
      if (inked != null || child != target && targets.contains(child)) return;
      if (const ['RichText', 'Image', 'SvgPicture'].contains('\${child.widget.runtimeType}')) inked = child;
      onStage(child).forEach(seek);
    }
    if (inked == null) seek(target);
    final dynamic one = inked?.widget;
    final style = one is RichText ? one.text.style : null;
    var fill = '';
    var isInside = inked == root;
    if (inked != root) {
      inked?.visitAncestorElements((parent) {
        if (fill.isEmpty) fill = fillIn(parent);
        isInside = parent == root;
        return !isInside;
      });
    }
    return [card, path, one is RichText ? shadeOf(style?.color) : tintOf(one), isInside ? fill : '', edge, '\${style?.fontWeight?.value ?? 0}', drawn, rest].join(';');
  }
`;

export function readLook(text, iconName, ownName) {
  if (!text) return undefined;
  const [card, path, ink, fill, edge, weight, drawn, rest] = text.split(';');
  const nameOf = (one) => (one.startsWith(':') ? iconName(one.slice(1)) && `icon "${iconName(one.slice(1))}"` : one && `"${one}"`) || 'another picture';
  return { card, path, ink, fill, edge, weight: Number(weight), drawn: drawn ? without(drawn.split('|').map(nameOf), [`"${ownName}"`, `icon "${ownName}"`]) : [], rest };
}

const shade = (hex) => NAMED[hex] ?? `#${hex.toUpperCase()}`;
const without = (some, others) => some.filter((one) => !others.includes(one));

function titles(items) {
  const cards = new Map();
  for (const item of items) {
    if (item.look && DRAWN.has(item.kind) && !cards.has(item.look.card)) cards.set(item.look.card, item);
  }
  return [...cards.values()];
}

function classesOf(items, parts) {
  const classes = new Map();
  for (const item of items) {
    const key = JSON.stringify(parts.map((part) => item.look[part]));
    classes.set(key, [...(classes.get(key) ?? []), item]);
  }
  return [...classes.values()].sort((one, other) => other.length - one.length);
}

function inColors({ ink, fill }, other) {
  const type = ink && `in ${shade(ink)}`;
  if (fill === other.fill) return type || 'in another color';
  return [type, fill ? `on ${shade(fill)}` : 'without a fill'].filter(Boolean).join(' ');
}

function inEdge(edge, other) {
  if (!edge) return 'without a border';
  const [color, width] = edge.split(' ');
  return color === other.split(' ')[0] ? `with a border ${Number(width)} wide` : `with a ${shade(color)} border`;
}

function describe(look, other, [part]) {
  if (part === 'ink') return inColors(look, other);
  if (part === 'edge') return inEdge(look.edge, other.edge);
  if (part === 'weight') return look.weight > other.weight ? 'in bolder type' : 'in lighter type';
  if (part === 'rest') return 'in another look';
  const [more, less] = [without(look.drawn, other.drawn), without(other.drawn, look.drawn)];
  return more.length > 0 ? `with ${more.join(' and ')}` : `without ${less.join(' and ')}`;
}

function note(item, text) {
  Object.defineProperty(item, 'note', { value: text, configurable: true });
}

function wordsOf(name = '') {
  const words = name.replace(/\.\w+"$/, '').replace(/(\p{Ll})(\p{Lu})/gu, '$1 $2').toLowerCase();
  return (words.match(/\p{L}+/gu) ?? []).filter((word) => !VAGUE.test(word));
}

function areVariants([one], [other]) {
  const [mine, others] = [wordsOf(one), wordsOf(other)];
  const differing = [...without(mine, others), ...without(others, mine)];
  return mine.some((word) => others.includes(word)) && differing.length > 0 && differing.every((word) => STATE.test(word));
}

function isTold(look, other, [part]) {
  if (part === 'rest') return false;
  if (part === 'weight') return look.weight > other.weight;
  return part !== 'drawn' || look.drawn.length > other.drawn.length || (look.drawn.length === other.drawn.length && areVariants(without(look.drawn, other.drawn), without(other.drawn, look.drawn)));
}

function noteOdd(group) {
  for (const parts of ASPECTS) {
    const [most, ...others] = classesOf(group, parts);
    const isPair = group.length === 2;
    if (others.length === 0 || (!isPair && most.length <= group.length / 2)) continue;
    const odd = isPair ? group.filter((item) => isTold(item.look, group.find((other) => other !== item).look, parts)) : others.flat();
    odd.forEach((item) => note(item, describe(item.look, group.find((other) => other !== item && (isPair || most.includes(other))).look, parts)));
    return;
  }
}

export function noted(items) {
  const groups = new Map();
  for (const item of titles(items)) {
    const key = `${item.look.path} ${item.marks}`;
    groups.set(key, [...(groups.get(key) ?? []), item]);
  }
  [...groups.values()].filter((group) => group.length > 1).forEach(noteOdd);
  return items;
}

function earlier(before) {
  const known = new Map();
  for (const item of before) {
    const key = `${item.kind} ${item.text} ${item.marks} ${item.value}`;
    known.set(key, [...(known.get(key) ?? []), item]);
  }
  return (item) => {
    const same = known.get(`${item.kind} ${item.text} ${item.marks} ${item.value}`) ?? [];
    return same.find(({ id }) => id === item.id) ?? (same.length === 1 ? same[0] : undefined);
  };
}

export function lookChanges(before, now, nameOf) {
  const old = earlier(titles(before.items));
  const pairs = titles(now.items).flatMap((item) => (old(item) ? [[item, old(item)]] : []));
  const changed = new Map();
  let recolored = 0;
  for (const [item, was] of pairs) {
    const isComparable = (part) => part !== 'rest' || item.look.path === was.look.path;
    const parts = ASPECTS.find((some) => some.some((part) => isComparable(part) && JSON.stringify(item.look[part]) !== JSON.stringify(was.look[part])));
    if (!parts) continue;
    recolored += parts === COLORS;
    const text = describe(item.look, was.look, parts);
    changed.set(text, [...(changed.get(text) ?? []), nameOf(item)]);
  }
  if (recolored > MOST_NAMES && recolored > pairs.length / 2) return ['most colors changed, as with another theme'];
  const lines = [...changed].map(([text, names]) => `${names.slice(0, MOST_NAMES).join(', ')}${names.length > MOST_NAMES ? ` and ${names.length - MOST_NAMES} more` : ''} now ${text}`);
  return lines.length > MOST_LOOKS ? [...lines.slice(0, MOST_LOOKS), `…and ${lines.length - MOST_LOOKS} more in another look`] : lines;
}

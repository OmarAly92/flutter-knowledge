import { execFile } from 'node:child_process';
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { basename, dirname, join, relative, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { Differences, isSame } from './app-designs.mjs';
import { ON_STAGE, quoted } from './app-screen.mjs';
import { dart } from './live-app.mjs';
import { WINDOWS, pathInside } from './project.mjs';
import { Refusal } from './refusal.mjs';

const SCRIPTS = resolve(dirname(fileURLToPath(import.meta.url)), '../skills/visual-verification/scripts');
const COMPARE = join(SCRIPTS, 'compare.py');
const CAPTURE = resolve(SCRIPTS, '../../html-to-widget/scripts/capture_html.py');
const BOXES = join(SCRIPTS, 'box_check.py');
const OUT = 'build/visual_diff';
const INSETS = { 375: [44, 34], 390: [47, 34], 393: [59, 34], 402: [62, 34], 428: [47, 34], 430: [59, 34], 440: [62, 34] };
const OFF = 0.8;
const FIX = 2;
const SAME_ROW = 4;
const MAX_LINES = 30;
const ALIKE = 0.5;
const NAMED = 40;
const ROUNDED = 'Part of that is Flutter making a line of text whole pixels high';
const REMEDY = 'Let a space beside them take the difference.';
const FOLLOWS = 'The other rows follow the one above them as in the design.';
const OUTSIDE = `This picture lies outside of the project and goes with its folder. Once the user agrees with the design, \`python3 "${CAPTURE}" <its page> --size <width>x<height> --name <screen>\`, run in the project, keeps its page, picture and layout in design/reference/.`;
const FEW = 3;
const MOST_OFF = 0.6;
const OF_THE_PHONE = /^(\p{Nd}{1,2}[:.]\p{Nd}{2}(\s?[AP]M)?|\p{Nd}{1,3}\s?[%٪]|[345]G\+?|LTE|Wi-?Fi)$/iu;
const PART = '\u001f';
const ITEM = '\u001e';

export const MATCH = /^match\s+(\S.*?\.png)(?:\s+(\d+)\/(\d+))?(\s+as it is)?$/i;

const BANNER = `() {
  final hidden = <void Function()>[];
  void visit(Element element) {
    final render = element is RenderObjectElement ? element.renderObject : null;
    if (render is RenderCustomPaint && render.foregroundPainter.runtimeType.toString() == 'BannerPainter' && (render.foregroundPainter as dynamic).message == 'DEBUG') {
      final painter = render.foregroundPainter;
      render.foregroundPainter = null;
      hidden.add(() => render.foregroundPainter = painter);
    }
    element.visitChildren(visit);
  }
  visit(WidgetsBinding.instance.rootElement!);
  final limit = Timer(const Duration(minutes: 1), () { for (final show in hidden) show(); });
  return () {
    limit.cancel();
    for (final show in hidden) show();
  };
}()`;

const DIMS = `(Element element) {
  final widget = element.widget;
  if (widget.runtimeType.toString() != 'ModalBarrier') return '';
  final color = ((widget as dynamic).color as Color?)?.toARGB32() ?? 0;
  return color >>> 24 == 0 ? '' : '#' + (color & 0xffffff).toRadixString(16).padLeft(6, '0') + (color >>> 24).toRadixString(16).padLeft(2, '0');
}`;

const FILLS = `(RenderObject render, Object widget) {
  final dynamic one = render, own = widget;
  int alphaOf(Object? color) => color is Color ? color.toARGB32() >>> 24 : 0;
  try {
    return switch (render.runtimeType.toString()) {
      'RenderPhysicalShape' || 'RenderPhysicalModel' => alphaOf(one.color) > 25,
      '_RenderColoredBox' => alphaOf(own.color) > 25,
      'RenderDecoratedBox' => alphaOf(one.decoration.color) > 25 || one.decoration.gradient != null || one.decoration.image != null,
      _ => false,
    };
  } catch (_) {
    return false;
  }
}`;

const measure = (texts, isFront) => `() {
  ${ON_STAGE}
  final paragraphs = <(RenderBox, InlineSpan, List<TextBox> Function(TextSelection))>[];
  final dims = ${DIMS};
  var barrier = '';
  void visit(Element element) {
    if (${isFront} && dims(element) != '') {
      final box = element.findRenderObject();
      final size = box is RenderBox && box.hasSize ? box.size : Size.zero;
      barrier = [dims(element), size.width, size.height].join('\\u{1f}');
      paragraphs.clear();
    }
    final render = element is RenderObjectElement ? element.renderObject : null;
    if (render is RenderBox && render.attached && render.hasSize && !render.debugNeedsLayout) {
      if (render is RenderParagraph) paragraphs.add((render, render.text, render.getBoxesForSelection));
      if (render is RenderEditable && render.text != null) paragraphs.add((render, render.text!, render.getBoxesForSelection));
    }
    onStage(element).forEach(visit);
  }
  visit(WidgetsBinding.instance.rootElement!);
  final letter = RegExp(r'[\\p{L}\\p{N}]', unicode: true);
  final word = RegExp(r'\\S+');
  List<int> lettersOf(String text) => [for (var at = 0; at < text.length; at++) if (letter.hasMatch(text[at])) at];
  final plains = [for (final (_, span, _) in paragraphs) span.toPlainText()];
  final places = [for (final plain in plains) lettersOf(plain)];
  final packed = [for (var one = 0; one < plains.length; one++) places[one].map((at) => plains[one][at]).join().toLowerCase()];
  TextStyle styleAt(InlineSpan root, int wanted) {
    var at = 0;
    TextStyle? found;
    void walk(InlineSpan span, TextStyle style) {
      if (found != null) return;
      final own = style.merge(span.style);
      if (span is! TextSpan) {
        at += 1;
        return;
      }
      at += span.text?.length ?? 0;
      if (at > wanted) {
        found = own;
        return;
      }
      for (final child in span.children ?? const <InlineSpan>[]) {
        walk(child, own);
      }
    }
    walk(root, const TextStyle());
    return found ?? const TextStyle();
  }
  double lineOf(RenderBox paragraph, int length) {
    if (paragraph is RenderEditable) return paragraph.preferredLineHeight;
    final middles = [for (final box in (paragraph as RenderParagraph).getBoxesForSelection(TextSelection(baseOffset: 0, extentOffset: length))) box.toRect().center.dy]..sort();
    var rows = 0;
    var last = double.negativeInfinity;
    for (final middle in middles) {
      if (middle > last + 8) rows += 1;
      last = middle;
    }
    return paragraph.getMaxIntrinsicHeight(paragraph.size.width) / (rows == 0 ? 1 : rows);
  }
  final lines = <String>[barrier];
  for (final (text, x, y, rank, count) in <(String, double, double, int, int)>[${texts}]) {
    final wanted = lettersOf(text).map((at) => text[at]).join().toLowerCase();
    final hits = <(bool, double, double, double, String)>[];
    for (var one = 0; one < packed.length; one++) {
      for (var at = packed[one].indexOf(wanted); at >= 0; at = packed[one].indexOf(wanted, at + 1)) {
        final (paragraph, span, boxesFor) = paragraphs[one];
        final start = places[one][at];
        final words = word.allMatches(plains[one].substring(start, places[one][at + wanted.length - 1] + 1));
        final boxes = [for (final part in words) ...boxesFor(TextSelection(baseOffset: start + part.start, extentOffset: start + part.end))];
        if (boxes.isEmpty) continue;
        final all = [for (final box in boxes) MatrixUtils.transformRect(paragraph.getTransformTo(null), box.toRect())];
        final top = all.first;
        if (!top.isFinite) continue;
        final row = all.where((box) => (box.center.dy - top.center.dy).abs() < top.height / 2).reduce((one, two) => one.expandToInclude(two));
        final rows = <int>{for (final box in all) ((box.center.dy - top.center.dy) / top.height).round()};
        final style = styleAt(span, start);
        final color = style.color?.toARGB32() ?? 0;
        final line = [row.left, row.top, row.right, row.bottom, rows.length, style.fontSize ?? 0, style.fontWeight?.value ?? 400, (color & 0xffffff).toRadixString(16).padLeft(6, '0') + (color >>> 24).toRadixString(16).padLeft(2, '0'), lineOf(paragraph, plains[one].length)].join('\\u{1f}');
        hits.add((packed[one] == wanted, row.center.dy, row.left, (row.left - x).abs() + (row.top - y).abs(), line));
      }
    }
    for (final all in [hits.where((hit) => hit.\$1).toList(), hits]) {
      if (all.length != count) continue;
      all.sort((one, two) => (one.\$2 - two.\$2).abs() > ${SAME_ROW} ? one.\$2.compareTo(two.\$2) : one.\$3.compareTo(two.\$3));
      hits..insert(0, all[rank])..removeRange(1, hits.length);
      break;
    }
    hits.sort((one, two) => one.\$4.compareTo(two.\$4));
    lines.add(hits.isEmpty ? '' : hits.first.\$5);
  }
  return lines.join('\\u{1e}');
}()`;

export const INSPECTOR = 'package:flutter/src/widgets/widget_inspector.dart';
const drawn = (root) => `(bool isFront) {
  ${ON_STAGE}
  final dims = ${DIMS};
  final fills = ${FILLS};
  final service = WidgetInspectorService.instance;
  final known = RegExp(r'Decorated|Physical|Picture|Image|CustomPaint|Colored|Ink|Paragraph');
  final found = <String>[];
  void visit(Element element, List<String> above) {
    if (isFront && dims(element) != '') return found.clear();
    final json = element.widget is RenderObjectWidget || element.widget is StatelessWidget || element.widget is StatefulWidget
        ? element.toDiagnosticsNode().toJsonMap(InspectorSerializationDelegate(service: service, subtreeDepth: 0)) : const <String, Object?>{};
    final place = switch (json['creationLocation']) {
      {'file': final String file, 'line': final int line} when file.startsWith(${dart(root)}) => file.substring(${root.length}) + ':' + line.toString(),
      _ => null,
    };
    final near = place == null ? above : [place, ...above.where((one) => one.split(':').first != place.split(':').first)].take(3).toList();
    final render = element is RenderObjectElement ? element.renderObject : null;
    if (render is RenderBox && render.attached && render.hasSize && known.hasMatch(render.runtimeType.toString())) {
      final box = Rect.fromPoints(render.localToGlobal(Offset.zero), render.localToGlobal(render.size.bottomRight(Offset.zero)));
      if (box.isFinite && !box.isEmpty) found.add([box.left, box.top, box.width, box.height, isFront && fills(render, element.widget) ? 1 : 0, ...near].join('\\u{1f}'));
    }
    final next = element.widget.runtimeType.toString() == 'Overlay' ? const <String>[] : near;
    for (final child in onStage(element)) visit(child, next);
  }
  visit(WidgetsBinding.instance.rootElement!, const []);
  return found.join('\\u{1e}');
}`;

const round = (value) => Math.round(value * 2) / 2;

function pictureSize(file) {
  const head = readFileSync(file).subarray(16, 24);
  return [head.readUInt32BE(0), head.readUInt32BE(4)];
}

function designOf(file) {
  const facts = file.replace(/\.png$/i, '.json');
  if (existsSync(facts)) {
    const { width, height, scale, texts, boxes, front, sheet, barrier } = JSON.parse(readFileSync(facts, 'utf8'));
    if (width && height && scale) return { width, height, scale, texts: texts ?? [], front, sheet, barrier, facts: boxes?.length > 0 ? facts : undefined, hasPhotos: boxes?.some(({ kind }) => kind === 'picture') };
  }
  const [width, height] = pictureSize(file);
  const scale = [3, 2, 1].find((ratio) => width / ratio >= 320 && width / ratio <= 480) ?? 2;
  return { width: width / scale, height: height / scale, scale, texts: [] };
}

function paired(design, [left, top, right, bottom, lines, size, weight, color, line]) {
  const middle = (design.y + design.bottom) / 2;
  return { design, left, right, lines, size, weight, color, middle, down: (top + bottom) / 2 - middle, taller: line && design.line ? line - design.line : 0 };
}

function rowsOf(pairs) {
  const rows = [];
  for (const pair of [...pairs].sort((one, two) => one.middle - two.middle)) {
    const row = rows.at(-1);
    if (row && pair.middle - row.middle <= SAME_ROW) row.pairs.push(pair);
    else rows.push({ middle: pair.middle, pairs: [pair] });
  }
  return rows.map(({ pairs: found }) => {
    const across = found.sort((one, two) => one.design.x - two.design.x);
    const alike = (wanted) => across.filter((pair) => round(pair.down) === round(wanted.down));
    const most = across.map(alike).reduce((one, two) => (two.length > one.length ? two : one));
    const down = most.reduce((sum, pair) => sum + pair.down, 0) / most.length;
    for (const pair of across) if (Math.abs(pair.down - down) > OFF) pair.beside = round(pair.down - down);
    return {
      pairs: across,
      down,
      left: Math.min(...across.map(({ design }) => design.x)),
      right: Math.max(...across.map(({ design }) => design.right)),
      tallest: across.reduce((one, two) => ((two.design.line ?? 0) > (one.design.line ?? 0) ? two : one)),
    };
  });
}

function spacesOf(rows) {
  const spaces = [];
  const heights = new Set();
  const rounded = new Map();
  rows.forEach((row, index) => {
    const above = rows.slice(0, index).findLast(({ left, right }) => left < row.right && right > row.left);
    const known = above?.known ?? 0;
    const change = row.down - known;
    const lines = [...(above?.lines ?? []), row.tallest];
    row.known = Math.abs(change) > OFF ? row.down : known;
    row.lines = row.known === known ? lines : [row.tallest];
    if (row.known === known) return;
    const taller = [above?.tallest, row.tallest].filter((pair) => pair && Math.abs(pair.taller) > OFF);
    const explained = (above ? above.tallest.taller * (above.tallest.design.lines - 0.5) : 0) + row.tallest.taller / 2;
    const helps = taller.length > 0 && explained * change > 0 && Math.abs(explained) <= Math.abs(change) + OFF;
    if (helps) taller.forEach((pair) => heights.add(pair));
    const left = helps ? change - explained : change;
    if (Math.abs(left) <= OFF) return;
    const rest = round(left);
    spaces.push({ text: row.pairs[0].design.text, off: `${Math.abs(rest)} px too ${rest > 0 ? 'much' : 'little'}` });
    if (Math.abs(rest) >= FIX) return;
    for (const { design, taller: extra } of lines) {
      if (extra * rest > 0 && Math.abs(extra) > 0.25 && Math.abs(extra) <= OFF) rounded.set(design.size, `${design.size} px text ${round(design.line + extra)} instead of ${design.line}`);
    }
  });
  return {
    spaces,
    heights: [...heights].map(({ design, taller }) => ({ text: design.text, off: `line height ${round(design.line + taller)} instead of ${design.line}` })),
    rounded: [...rounded.values()],
  };
}

function offsetOf({ design, left, right, lines, size, weight, color, down, beside }) {
  const found = [];
  const across = [round(left - design.x), round(right - design.right)];
  const side = Math.abs(left - design.x) <= Math.abs(right - design.right) ? across[0] : across[1];
  if (lines !== design.lines) found.push(`${lines} lines instead of ${design.lines}`);
  if (Math.abs(size - design.size) >= 0.2) found.push(`size ${size} instead of ${design.size}`);
  if (Math.abs(weight - design.weight) >= 50) found.push(`weight ${weight} instead of ${design.weight}`);
  if (design.color && color !== design.color.slice(1)) found.push(`color #${color.replace(/ff$/, '')} instead of ${design.color.replace(/ff$/, '')}`);
  if (beside) found.push(`${Math.abs(beside)} px too ${beside > 0 ? 'low' : 'high'} in its row`);
  if (Math.abs(side) > OFF) found.push(`${Math.abs(side)} px too far ${side > 0 ? 'right' : 'left'}`);
  else if (lines === design.lines && Math.abs(across[1] - across[0]) > 2) found.push(`${Math.abs(across[1] - across[0])} px too ${across[1] > across[0] ? 'wide' : 'narrow'}`);
  const wrong = /instead of/.test(found.join()) || Math.max(Math.abs(round(down)), Math.abs(side)) >= FIX;
  return { text: design.text, off: found.join(', '), wrong };
}

function verdictOf(status, texts, boxes) {
  if (status !== 'PASS') return 'does not match';
  const left = [texts > 0 && `${texts} text${texts === 1 ? '' : 's'}`, boxes > 0 && `${boxes} box${boxes === 1 ? '' : 'es'} or icon${boxes === 1 ? '' : 's'}`].filter(Boolean);
  return left.length === 0 ? 'matches' : `under the limit, but ${left.join(' and ')} ${texts + boxes === 1 ? 'is' : 'are'} still to fix`;
}

function alike(one, other) {
  const across = Math.min(one.x + one.w, other.x + other.w) - Math.max(one.x, other.x);
  const down = Math.min(one.y + one.h, other.y + other.h) - Math.max(one.y, other.y);
  const both = across > 0 && down > 0 ? across * down : 0;
  return both / (one.w * one.h + other.w * other.h - both);
}

function lineOf({ lines }) {
  const at = lines.find((line) => !line.startsWith('lib/core/')) ?? lines[0];
  return at ? ` (${at})` : '';
}

function boxesOff(boxes, places, pairs) {
  return boxes.flatMap((box) => {
    const [right, below] = box.stands ?? box.moved;
    const moved = { ...box, x: box.x + right, y: box.y + below };
    const best = places.map((place) => ({ place, share: Math.max(alike(box, place), alike(moved, place)) })).reduce((one, two) => (two.share > one.share ? two : one), { share: 0 });
    const at = best.share >= ALIKE ? lineOf(best.place) : '';
    const beside = pairs.reduce((one, pair) => (!one || Math.abs(pair.middle - box.y - box.h / 2) < Math.abs(one.middle - box.y - box.h / 2) ? pair : one), undefined);
    const [across, down] = box.moved;
    const off = [
      ...box.off,
      ...(down && !(beside && Math.abs(beside.down - down) < 1) ? [`${Math.abs(down)} px too ${down > 0 ? 'low' : 'high'}`] : []),
      ...(across ? [`${Math.abs(across)} px too far ${across > 0 ? 'right' : 'left'}`] : []),
    ];
    const near = box.near.length > NAMED ? `${box.near.slice(0, NAMED - 1)}…` : box.near;
    const name = box.kind === 'icon' ? `Icon ${box.name}` : near ? `Box around ${quoted(near)}` : `${box.kind === 'picture' ? 'Photo' : 'Box'} ${box.w}x${box.h}`;
    return off.length > 0 ? [{ off: off.join('; '), name: `${name} at ${Math.round(box.x)},${Math.round(box.y)}${at}`, near: box.near }] : [];
  });
}

function byWhatIsOff(lines) {
  const groups = new Map();
  for (const { off, name } of lines) groups.set(off, [...(groups.get(off) ?? []), name]);
  return [...groups].map(([off, names]) => `${names.slice(0, 3).join(', ')}${names.length > 3 ? ` and ${names.length - 3} more` : ''}: ${off}`);
}

function grouped(differences, before = '') {
  const groups = new Map();
  for (const { text, off } of differences) groups.set(off, [...(groups.get(off) ?? []), quoted(text)]);
  return [...groups].map(([off, texts]) => `${before}${texts.slice(0, 6).join(' ')}${texts.length > 6 ? ` and ${texts.length - 6} more` : ''}: ${off}`);
}

class Known {
  #known;
  all = [];
  hidden = 0;

  constructor(known) {
    this.#known = known;
  }

  isNew(kind, name, off) {
    const one = [kind, name, off];
    this.all.push(one);
    const isNew = !this.#known.some((other) => isSame(one, other));
    if (!isNew) this.hidden += 1;
    return isNew;
  }

  of(kind, list, separator = ', ') {
    return list.flatMap((one) => {
      const off = one.off.split(separator).filter((part) => part && this.isNew(kind, one.text ?? one.name, part)).join(separator);
      return off ? [{ ...one, off }] : [];
    });
  }
}

function answerOf(args, root) {
  return new Promise((done) => {
    execFile(WINDOWS ? 'python' : 'python3', args, { cwd: root, timeout: 60000 }, (error, stdout, stderr) => {
      try {
        done(JSON.parse(stdout));
      } catch {
        done({ error: (stderr || stdout || error?.message || 'no answer').trim().split('\n').at(-1) });
      }
    });
  });
}

const isWithin = ([left, top, right, bottom], other) => left >= other[0] && top >= other[1] && right <= other[2] && bottom <= other[3];

const boxOf = ([left, top, right, bottom]) => ({ x: left, y: top, w: right - left, h: bottom - top });

function filledIn({ width, height }, places) {
  const area = ({ edges: [left, top, right, bottom] }) => Math.max(0, right - left) * Math.max(0, bottom - top);
  const seen = places.filter(({ fills }) => fills)
    .map(({ x, y, w, h, lines }) => ({ edges: [Math.max(0, x), Math.max(0, y), Math.min(width, x + w), Math.min(height, y + h)], lines }))
    .filter((one) => area(one) > 0)
    .sort((one, two) => area(two) - area(one));
  return seen.filter((one, index) => !seen.some((other, at) => at < index && isWithin(one.edges, other.edges)));
}

function onlyIn({ front, scale }, filled) {
  const regions = [...front, ...filled.map(({ edges }) => edges).filter((one) => !front.some((other) => isWithin(one, other)))];
  return regions.map((edges) => edges.map((edge) => Math.round(edge * scale))).flatMap(([x, y, right, bottom]) => ['--only-region', `${x},${y},${right - x},${bottom - y}`]);
}

function sheetOff(sheet, filled, boxes) {
  if (!sheet || filled.length === 0) return [];
  const wanted = boxOf(sheet);
  const best = filled.reduce((one, two) => (alike(boxOf(two.edges), wanted) > alike(boxOf(one.edges), wanted) ? two : one));
  const own = boxOf(best.edges);
  if (Math.abs(own.w - wanted.w) < FIX && Math.abs(own.h - wanted.h) < FIX) return [];
  if (boxes.some(({ x, y, off }) => off.some((one) => /^(width|height) /.test(one)) && Math.abs(x - wanted.x) < 1 && Math.abs(y - wanted.y) < 1)) return [];
  const told = ({ x, y, w, h }) => `${round(w)}x${round(h)} at ${round(x)},${round(y)}`;
  return [`What lies over the page is ${told(own)}${lineOf(best)} instead of ${told(wanted)}`];
}

const isSameColor = (one, other) => [1, 3, 5, 7].every((at) => Math.abs(parseInt(one.slice(at, at + 2) || 'ff', 16) - parseInt(other.slice(at, at + 2) || 'ff', 16)) <= 1);

function shiftsOf(texts, measured) {
  return texts.flatMap(({ x, y, right, bottom }, index) => {
    if (!measured[index]) return [];
    const [left, top, end, under] = measured[index];
    const across = [left - x, end - right].sort((one, two) => Math.abs(one) - Math.abs(two))[0];
    return [{ x, y, right, bottom, across, down: (top + under - y - bottom) / 2 }];
  });
}

export async function placesIn(live, app, root, isFront = false) {
  const answer = await live.using(app, { parts: { from: INSPECTOR, source: drawn(`${pathToFileURL(root).href}/`) } }, `parts(${isFront})`);
  return answer.split(ITEM).filter(Boolean).map((line) => {
    const [x, y, w, h, fills, ...lines] = line.split(PART);
    return { x: Number(x), y: Number(y), w: Number(w), h: Number(h), fills: fills === '1', lines };
  });
}

export class AppMatch {
  #live;
  #app;
  #root;
  #undo;

  constructor(live, app, root) {
    this.#live = live;
    this.#app = app;
    this.#root = root;
  }

  phone(step) {
    const [, path, top, bottom, isMeant] = MATCH.exec(step) ?? [];
    if (!path) throw new Refusal('write it as `match design/reference/trips.png`, with the picture of the design, and `47/34` after it when its top and bottom insets differ from the phone it was drawn for.');
    const file = resolve(this.#root, path);
    if (!existsSync(file)) throw new Refusal(`there is no picture at ${path}.`);
    const design = designOf(file);
    const insets = top ? [Number(top), Number(bottom)] : (INSETS[design.width] ?? [44, 34]);
    return { ...design, path, file, name: basename(path, '.png'), text: 1, top: insets[0], bottom: insets[1], keyboard: 0, isMeant: Boolean(isMeant) };
  }

  async hideBanner() {
    const { id } = await this.#live.run(this.#app, BANNER);
    this.#undo = () => this.#live.evaluate(this.#app, `() { state(); return ''; }()`, { scope: { state: id } });
  }

  async stop() {
    const undo = this.#undo;
    this.#undo = undefined;
    await undo?.().catch(() => {});
  }

  async report(phone, isAlone = false) {
    const { file, name, scale, facts, front } = phone;
    const folder = join(this.#root, OUT);
    mkdirSync(folder, { recursive: true });
    const actual = join(folder, `${name}.png`);
    const output = join(folder, `${name}-diff.png`);
    writeFileSync(actual, Buffer.from(await this.#live.picture(this.#app, scale), 'base64'));
    const over = front && (await this.#measured(phone.texts.filter(({ behind }) => !behind), true));
    const isFront = Boolean(over?.barrier);
    const texts = isFront ? phone.texts.filter(({ behind }) => !behind) : phone.texts;
    const { barrier, measured } = isFront ? over : texts.length > 0 ? await this.#measured(texts) : { measured: [] };
    const places = facts ? await this.#places(isFront).catch(() => []) : [];
    const filled = isFront ? filledIn(phone, places) : [];
    const compared = Promise.all([
      isAlone ? {} : answerOf([COMPARE, '--actual', actual, '--expected', file, '--output', output, '--json', ...(isFront ? onlyIn(phone, filled) : [])], this.#root),
      facts ? answerOf([BOXES, '--design', facts, '--expected', file, '--actual', actual, '--shifts', JSON.stringify(shiftsOf(texts, measured)), ...(isFront ? ['--front'] : [])], this.#root) : [],
    ]);
    return { compared: compared.then(([found, boxes]) => this.#described({ ...phone, texts, isAlone }, { found, boxes: Array.isArray(boxes) ? boxes : [], unread: boxes.error, places, filled, measured, barrier, actual, output })) };
  }

  #described({ file, texts, width, height, scale, top, bottom, facts, hasPhotos, front, sheet, barrier: dims, isMeant, isAlone }, { found, boxes, unread, places, filled, measured, barrier, actual, output }) {
    const [shade, ...area] = barrier?.split(PART) ?? [];
    const own = pathInside(this.#root, file);
    const noted = own ? new Differences(this.#root, own) : undefined;
    const isFirst = isAlone && noted?.known === undefined;
    const known = new Known((isAlone ? noted?.known : !isMeant && noted?.meant) || []);
    const gone = texts.filter(({ text, bottom: end }, index) => !measured[index] && !(end <= top && OF_THE_PHONE.test(text))).map(({ text }) => text);
    const missing = isAlone ? [] : gone.filter((text) => known.isNew('text', text, 'not on the screen')).map(quoted);
    const pairs = texts.flatMap((design, index) => (measured[index] ? [paired(design, measured[index])] : []));
    const { spaces, heights, rounded } = spacesOf(rowsOf(pairs));
    const offsets = pairs.map(offsetOf);
    const isOtherSkin = isAlone && pairs.length >= FEW && offsets.filter(({ off }) => /(?:^|, )color /.test(off)).length / pairs.length > MOST_OFF;
    const differences = known.of('text', offsets).sort((one, two) => two.wrong - one.wrong);
    const moved = known.of('space', spaces);
    const down = [...grouped(known.of('height', heights)), ...grouped(moved, 'Space above ')];
    const wrong = (known.hidden > 0 ? differences.filter((one) => one.wrong).length + moved.length : offsets.filter((one) => one.wrong).length) + missing.length;
    const drawings = [
      ...byWhatIsOff(known.of('box', boxesOff(boxes, places, pairs).filter(({ near }) => !isAlone || !gone.includes(near)), '; ')),
      ...[
        ...sheetOff(sheet, filled, boxes),
        ...(shade && !isSameColor(shade, dims) ? [`The page behind is dimmed with ${shade} instead of ${dims}`] : []),
        ...(shade && (area[0] < width - 1 || area[1] < height - 1) ? [`Only ${area.map(Number).map(round).join('x')} of the page behind is dimmed, not all ${width}x${height}`] : []),
      ].filter((line) => known.isNew('page', '', line)),
    ];
    const lines = [
      ...down,
      ...(rounded.length > 0 ? [`${ROUNDED}: ${rounded.join(', ')}. ${REMEDY}`] : []),
      ...(down.length > 0 ? [FOLLOWS] : []),
      ...grouped(differences.filter(({ off }) => off)),
      ...drawings,
    ];
    if (isOtherSkin || found.error) known.all = undefined;
    else if (isAlone) noted?.note(known.all, gone);
    else noted?.keep(known.all, isMeant, gone);
    const stays = isAlone && !isFirst && known.all ? known.hidden - known.all.filter((one) => noted?.meant.some((other) => isSame(one, other))).length : 0;
    if (isAlone) return { isOtherSkin, isFirst, stays, count: known.all?.length ?? 0, lines: isOtherSkin || found.error ? [] : lines.filter((line) => !line.startsWith(ROUNDED) && line !== FOLLOWS) };
    const place = (path) => relative(this.#root, path);
    const percent = (share) => `${(share * 100).toFixed(2)} %`;
    const verdict = found.error
      ? `the pictures could not be compared: ${found.error}`
      : `${verdictOf(found.status, wrong, drawings.length)}, ${percent(found.overall_ratio)} of the pixels differ and ${percent(found.worst_region_ratio)} in the worst place, at ${found.worst_region_bounds.slice(0, 2).map((value) => Math.round(value / scale)).join(',')}. Insets ${top}/${bottom}. Pictures: ${place(actual)} and ${place(output)}`;
    return {
      verdict,
      lines: [
        ...(shade ? [`Only what lies over the page was compared, from ${front[0].slice(0, 2).map(Math.round).join(',')} to ${front[0].slice(2).map(Math.round).join(',')}${front.length > 1 ? ' and beside it' : ''}: the page behind has a design of its own.`] : []),
        ...lines.slice(0, MAX_LINES),
        ...(lines.length > MAX_LINES ? [`…and ${lines.length - MAX_LINES} more`] : []),
        ...(missing.length > 0 ? [`Not on the screen: ${missing.join(' ')}`] : []),
        ...(texts.length > 0 && lines.length + missing.length === 0 ? [`Every text is in its place, with its size, weight and color${facts && !unread ? `, and no box or icon is off${hasPhotos ? '. A photo is looked for, not compared' : ''}` : ''}.`] : []),
        ...(unread ? [`Its boxes and icons could not be checked: ${unread}`] : []),
        ...(isMeant && noted && known.all ? [`All of this is kept as meant, in .flutter-knowledge/design/matches/: \`match\` names it no more, until the picture of the design changes.`] : []),
        ...(isMeant && !noted ? ['Nothing of this was kept as meant, since the picture lies outside of the project.'] : []),
        ...(!isMeant && known.hidden > 0 ? [`${known.hidden} more ${known.hidden === 1 ? 'difference is' : 'differences are'} meant, as decided before.`] : []),
        ...(noted ? [] : [OUTSIDE]),
      ],
      picture: { type: 'image', data: found.error ? undefined : readFileSync(output).toString('base64'), mimeType: 'image/png' },
    };
  }

  #places(isFront) {
    return placesIn(this.#live, this.#app, this.#root, isFront);
  }

  async #measured(texts, isFront = false) {
    const given = texts.map((one) => {
      const same = texts.filter(({ text }) => text === one.text).sort((a, b) => (Math.abs(a.y - b.y) > SAME_ROW ? a.y - b.y : a.x - b.x));
      return `(${dart(one.text)}, ${one.x.toFixed(2)}, ${one.y.toFixed(2)}, ${same.indexOf(one)}, ${same.length})`;
    }).join(', ');
    const [barrier, ...lines] = (await this.#live.evaluate(this.#app, measure(given, isFront))).split(ITEM);
    return { barrier, measured: lines.map((line) => line && line.split(PART).map((value, index) => (index === 7 ? value : Number(value)))) };
  }
}

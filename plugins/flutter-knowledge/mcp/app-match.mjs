import { execFile } from 'node:child_process';
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { basename, dirname, join, relative, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { ON_STAGE, quoted } from './app-screen.mjs';
import { dart } from './live-app.mjs';
import { WINDOWS } from './project.mjs';
import { Refusal } from './refusal.mjs';

const COMPARE = resolve(dirname(fileURLToPath(import.meta.url)), '../skills/visual-verification/scripts/compare.py');
const OUT = 'build/visual_diff';
const INSETS = { 375: [44, 34], 390: [47, 34], 393: [59, 34], 402: [62, 34], 428: [47, 34], 430: [59, 34], 440: [62, 34] };
const OFF = 0.8;
const FIX = 2;
const SAME_ROW = 4;
const MAX_LINES = 30;
const ROUNDED = 'Part of that is Flutter making a line of text whole pixels high';
const REMEDY = 'Let a space beside them take the difference.';
const PART = '\u001f';
const ITEM = '\u001e';

export const MATCH = /^match\s+(\S+?\.png)(?:\s+(\d+)\/(\d+))?$/i;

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

const measure = (texts) => `() {
  ${ON_STAGE}
  final paragraphs = <(RenderBox, InlineSpan, List<TextBox> Function(TextSelection))>[];
  void visit(Element element) {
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
  final lines = <String>[];
  for (final (text, x, y) in <(String, double, double)>[${texts}]) {
    final wanted = lettersOf(text).map((at) => text[at]).join().toLowerCase();
    var best = double.infinity;
    var line = '';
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
        final far = (row.left - x).abs() + (row.top - y).abs();
        if (far >= best) continue;
        best = far;
        final style = styleAt(span, start);
        final color = style.color?.toARGB32() ?? 0;
        line = [row.left, row.top, row.right, row.bottom, rows.length, style.fontSize ?? 0, style.fontWeight?.value ?? 400, (color & 0xffffff).toRadixString(16).padLeft(6, '0') + (color >>> 24).toRadixString(16).padLeft(2, '0'), lineOf(paragraph, plains[one].length)].join('\\u{1f}');
      }
    }
    lines.add(line);
  }
  return lines.join('\\u{1e}');
}()`;

const round = (value) => Math.round(value * 2) / 2;

function pictureSize(file) {
  const head = readFileSync(file).subarray(16, 24);
  return [head.readUInt32BE(0), head.readUInt32BE(4)];
}

function designOf(file) {
  const facts = file.replace(/\.png$/i, '.json');
  if (existsSync(facts)) {
    const { width, height, scale, texts } = JSON.parse(readFileSync(facts, 'utf8'));
    if (width && height && scale) return { width, height, scale, texts: texts ?? [] };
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

function verdictOf(status, wrong) {
  if (status !== 'PASS') return 'does not match';
  return wrong === 0 ? 'matches' : `under the limit, but ${wrong === 1 ? '1 text is' : `${wrong} texts are`} still to fix`;
}

function grouped(differences, before = '') {
  const groups = new Map();
  for (const { text, off } of differences) groups.set(off, [...(groups.get(off) ?? []), quoted(text)]);
  return [...groups].map(([off, texts]) => `${before}${texts.slice(0, 6).join(' ')}${texts.length > 6 ? ` and ${texts.length - 6} more` : ''}: ${off}`);
}

function compare(actual, expected, output, root) {
  const args = [COMPARE, '--actual', actual, '--expected', expected, '--output', output, '--json'];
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
    const [, path, top, bottom] = MATCH.exec(step) ?? [];
    if (!path) throw new Refusal('write it as `match design/reference/trips.png`, with the picture of the design, and `47/34` after it when its top and bottom insets differ from the phone it was drawn for.');
    const file = resolve(this.#root, path);
    if (!existsSync(file)) throw new Refusal(`there is no picture at ${path}.`);
    const design = designOf(file);
    const insets = top ? [Number(top), Number(bottom)] : (INSETS[design.width] ?? [44, 34]);
    return { ...design, path, file, name: basename(path, '.png'), text: 1, top: insets[0], bottom: insets[1], keyboard: 0 };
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

  async report(phone) {
    const { file, name, texts, scale } = phone;
    const folder = join(this.#root, OUT);
    mkdirSync(folder, { recursive: true });
    const actual = join(folder, `${name}.png`);
    const output = join(folder, `${name}-diff.png`);
    writeFileSync(actual, Buffer.from(await this.#live.picture(this.#app, scale), 'base64'));
    const measured = texts.length > 0 ? await this.#measured(texts) : [];
    return { compared: compare(actual, file, output, this.#root).then((found) => this.#described(phone, { found, measured, actual, output })) };
  }

  #described({ texts, scale, top, bottom }, { found, measured, actual, output }) {
    const missing = texts.filter((_, index) => !measured[index]).map(({ text }) => quoted(text));
    const pairs = texts.flatMap((design, index) => (measured[index] ? [paired(design, measured[index])] : []));
    const { spaces, heights, rounded } = spacesOf(rowsOf(pairs));
    const differences = pairs.map(offsetOf).sort((one, two) => two.wrong - one.wrong);
    const wrong = differences.filter((difference) => difference.wrong).length;
    const down = [...grouped(heights), ...grouped(spaces, 'Space above ')];
    const lines = [
      ...down,
      ...(rounded.length > 0 ? [`${ROUNDED}: ${rounded.join(', ')}. ${REMEDY}`] : []),
      ...(down.length > 0 ? ['The other rows follow the one above them as in the design.'] : []),
      ...grouped(differences.filter(({ off }) => off)),
    ];
    const place = (path) => relative(this.#root, path);
    const percent = (share) => `${(share * 100).toFixed(2)} %`;
    const verdict = found.error
      ? `the pictures could not be compared: ${found.error}`
      : `${verdictOf(found.status, wrong)}, ${percent(found.overall_ratio)} of the pixels differ and ${percent(found.worst_region_ratio)} in the worst place, at ${found.worst_region_bounds.slice(0, 2).map((value) => Math.round(value / scale)).join(',')}. Insets ${top}/${bottom}. Pictures: ${place(actual)} and ${place(output)}`;
    return {
      verdict,
      lines: [
        ...lines.slice(0, MAX_LINES),
        ...(lines.length > MAX_LINES ? [`…and ${lines.length - MAX_LINES} more`] : []),
        ...(missing.length > 0 ? [`Not on the screen: ${missing.join(' ')}`] : []),
        ...(texts.length > 0 && lines.length + missing.length === 0 ? ['Every text is in its place, with its size, weight and color.'] : []),
      ],
      picture: { type: 'image', data: found.error ? undefined : readFileSync(output).toString('base64'), mimeType: 'image/png' },
    };
  }

  async #measured(texts) {
    const given = texts.map(({ text, x, y }) => `(${dart(text)}, ${x.toFixed(2)}, ${y.toFixed(2)})`).join(', ');
    const answer = await this.#live.evaluate(this.#app, measure(given));
    return answer.split(ITEM).map((line) => line && line.split(PART).map((value, index) => (index === 7 ? value : Number(value))));
  }
}

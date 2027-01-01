const [LEAD, FIRST_LEAD, PRESS, REST, LAST_REST] = [0.5, 1, 0.3, 0.6, 1.6];
const [LONGEST_WAIT, SEEN_BEFORE, SEEN_AFTER, WAITS_FOR] = [1.6, 0.6, 0.4, 0.7];
const [JUST_BEFORE, NEARLY] = [0.01, 0.3];
const [PHONE, TABLET, SLIM, MOST_WIDE] = [1312, 1400, 1.7, 3840];
const [EDGE, GAP, LINE, TITLE] = [20, 24, 64, 56];
const LOOK = { ground: '#eceef2', line: '#c9ccd4', ink: '#1c1d22', mark: '#ff2d55', rate: 30, 'caption size': 26 };

const even = (value) => 2 * Math.round(value / 2);
const hundredths = (value) => Math.round(value * 100) / 100;

function played(from, to, waitsFrom) {
  const ends = to - SEEN_AFTER;
  if (ends - waitsFrom <= LONGEST_WAIT) return [[from, to, to - from]];
  return [[from, waitsFrom, waitsFrom - from], [waitsFrom, ends, WAITS_FOR], [ends, to, SEEN_AFTER]];
}

function piecesOf(steps, over) {
  const pressed = steps.map(({ touches }) => touches.find(({ isPull }) => !isPull)?.at);
  const acts = steps.map(({ at }, index) => (pressed[index] ?? at) / 1000);
  const before = acts.map((act, index) => Math.max(act - JUST_BEFORE, acts[index - 1] ?? 0));
  return steps.map(({ text, touches, until = Infinity }, index) => {
    const [act, isLast] = [acts[index], index === steps.length - 1];
    const end = Math.max(act, Math.min(isLast ? over / 1000 : before[index + 1], until / 1000));
    const touched = (touches.at(-1)?.at ?? 0) / 1000;
    const parts = [
      [before[index], before[index], index === 0 ? FIRST_LEAD : LEAD],
      [before[index], act, act - before[index]],
      [act, act, pressed[index] ? PRESS : 0],
      ...played(act, end, Math.max(act, touched) + SEEN_BEFORE),
      [end, end, isLast ? LAST_REST : REST],
    ].filter(([, , lasts]) => lasts > 0);
    return { text, parts, lasts: parts.reduce((sum, [, , lasts]) => sum + lasts, 0) };
  });
}

function mapped(pieces, starts, began, shownFrom) {
  const first = shownFrom - began;
  return pieces.flatMap(({ parts }, index) => {
    let at = starts[index];
    const spans = parts.map(([from, to, long]) => [at, (at += long), from - began, to - began]);
    return spans.filter(([, , , to]) => to > first - NEARLY).map(([from, to, ...source]) => [from, to, ...source.map((time) => Math.max(first, time))]);
  });
}

function touchesAt(spans, touches, began) {
  return touches.flatMap(({ at, x, y, isPull }) => {
    const source = at / 1000 - began;
    const span = spans.find(([, , from, to]) => source >= from - 0.001 && source <= to + 0.001);
    const share = span && span[3] > span[2] ? (source - span[2]) / (span[3] - span[2]) : 0;
    return span ? [[hundredths(span[0] + share * (span[1] - span[0])), x, y, isPull ? 1 : 0]] : [];
  });
}

function scenesOf(scenes) {
  const cut = scenes.map(({ steps, over }) => piecesOf(steps, over));
  const count = Math.max(...cut.map(({ length }) => length));
  const starts = [];
  let at = 0;
  for (let index = 0; index < count; index += 1) {
    starts.push(at);
    at += Math.max(...cut.map((pieces) => pieces[index]?.lasts ?? 0));
  }
  return { cut, starts, length: at };
}

export function sizeOf(film) {
  for (let at = film.indexOf('tkhd', Math.max(0, film.lastIndexOf('moov'))); at >= 0; at = film.indexOf('tkhd', at + 4)) {
    const facts = at + (film[at + 4] === 1 ? 12 : 0);
    const [turn, wide, high] = [film.readInt32BE(facts + 48), film.readUInt32BE(facts + 80) / 65536, film.readUInt32BE(facts + 84) / 65536];
    if (wide > 0 && high > 0) return turn === 0 ? [wide, high] : [high, wide];
  }
  throw new Error('the phone recorded no picture');
}

function rowOf(takes) {
  const sizes = takes.map(({ size }) => {
    const [short, long] = [Math.min(...size), Math.max(...size)];
    return size.map((side) => (side * (long / short > SLIM ? PHONE : TABLET)) / long);
  });
  const gaps = 2 * EDGE + GAP * (takes.length - 1);
  const share = Math.min(1, (MOST_WIDE - gaps) / sizes.reduce((sum, [wide]) => sum + wide, 0));
  const top = EDGE + (takes.some(({ title }) => title) ? TITLE : 0);
  let across = EDGE;
  return sizes.map((size) => {
    const frame = [across, top, ...size.map((side) => even(side * share))];
    across += frame[2] + GAP;
    return frame;
  });
}

function captionsOf({ cut, starts }, sides, top) {
  const said = starts.map((start, index) => cut.map((pieces) => pieces[index]?.text));
  const isOne = said.every((texts) => texts.every((text) => text && text === texts[0]));
  const wide = isOne ? [[sides[0][0], sides.at(-1)[1]]] : sides;
  return wide.map(([from, to], side) => ({
    place: [from, top, to - from, LINE],
    texts: starts.map((start, index) => [hundredths(start), said[index][side] ?? '']),
  }));
}

export function filmPlan(scenes, out) {
  const scene = scenesOf(scenes);
  const { cut, starts, length } = scene;
  const takes = scenes.flatMap(({ takes: all }, side) => all.map((take) => ({ ...take, side, pieces: cut[side] })));
  const frames = rowOf(takes);
  const panes = takes.map(({ file, crop, began, shownFrom, touches, pieces }, index) => {
    const spans = mapped(pieces, starts, began / 1000, shownFrom / 1000);
    const [, , wide, high] = frames[index];
    return { file, crop, frame: frames[index], radius: Math.round(Math.min(wide, high) * 0.09), spans: spans.map((span) => span.map((value) => Math.round(value * 1000) / 1000)), touches: touchesAt(spans, touches, began / 1000) };
  });
  const sides = scenes.map((_, side) => frames.filter((frame, index) => takes[index].side === side)).map((own) => [own[0][0], own.at(-1)[0] + own.at(-1)[2]]);
  const bottom = Math.max(...frames.map(([, top, , high]) => top + high));
  return {
    ...LOOK,
    out,
    size: [sides.at(-1)[1] + EDGE, bottom + LINE + EDGE],
    length: hundredths(length),
    captions: captionsOf(scene, sides, bottom + EDGE / 2),
    titles: takes.flatMap(({ title }, index) => (title ? [{ text: title, size: 30, place: [frames[index][0], EDGE / 2, frames[index][2], TITLE] }] : [])),
    panes,
  };
}

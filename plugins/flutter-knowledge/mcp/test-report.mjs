import { relative, sep } from 'node:path';

const MOST_FAILURES = 10;
const MOST_ALIKE = 3;
const MOST_CHANGES = 4;
const MOST_CAUSES = 6;
const MOST_LINES = 8;
const MOST_NAMED = 6;
const MOST_PLAIN = 60;
const MOST_SAID = 200;
const CHANGED_TEXT = /^(\S+\.txt) reads differently\.( .*)$/;
const FRAME = /(?:package:([\w-]+)\/|org-dartlang-root:\/\/\/)(\S+?\.dart)[: ](\d+)/g;
export const NOT_COMPILED = 'The tests do not compile, so none ran:';
const ROOT = 'org-dartlang-root:///';
const MOVED = /^(?:\d+ things|"[^"]*"|\w+(?: \w+)?) moved /;
const WIDGET = /^The relevant error-causing widget was/;
const ABOUT_PICTURE = /^\s*(?:Which: )?(?:Golden "|Could not be compared against non-existent file)/;
const LOGGED = /See exception logs above/;
const BLOCK = /^══╡ /;

const plural = (count, word) => `${count.toLocaleString('en')} ${word}${count === 1 ? '' : 's'}`;
const seconds = (value) => `${value < 10 ? value.toFixed(1) : Math.round(value)} s`;
const slashed = (path) => path.split(sep).join('/');
const cut = (lines, most) => (lines.length > most ? [...lines.slice(0, most), `… ${lines.length - most} more`] : lines);

function placeIn(stack, name) {
  for (const [, owner, file, line] of stack.matchAll(FRAME)) if (!owner || owner === name) return `${owner ? 'lib/' : ''}${file}:${line}`;
  return '';
}

function blocksIn(prints) {
  const blocks = [];
  for (const line of prints) {
    if (BLOCK.test(line) || blocks.length === 0) blocks.push([]);
    blocks.at(-1).push(line);
  }
  return blocks;
}

const isAboutPicture = (lines) => lines.some((line) => ABOUT_PICTURE.test(line));

function besidesPictures({ errors = [], prints = [] }) {
  const blocks = blocksIn(prints).filter((lines) => lines.some((line) => /^The following/.test(line)));
  const others = blocks.filter((lines) => !isAboutPicture(lines));
  const own = errors.filter(({ error }) => !LOGGED.test(error) && !isAboutPicture(error.split('\n')));
  return own.length === 0 && (others.length === 0 || blocks.length === others.length) ? undefined : { errors: own.length > 0 ? own : errors, prints: own.length > 0 ? [] : others.flat() };
}

function failure({ errors = [], prints = [], isLate }, name) {
  const [first = { error: 'It failed without a word.', stack: '' }] = errors;
  const shown = LOGGED.test(first.error) ? prints : [];
  const start = shown.findIndex((line) => /^The following/.test(line));
  const end = shown.findIndex((line, index) => index > start && /^When the exception was thrown/.test(line));
  const said = start < 0 ? first.error.split('\n') : shown.slice(start + 1, end < 0 ? undefined : end);
  const place = placeIn(start < 0 ? first.stack : shown.join('\n'), name);
  const widget = said.findIndex((line) => WIDGET.test(line));
  const whole = said.slice(0, widget < 0 ? undefined : widget + 2).map((line) => line.trimEnd().replaceAll(ROOT, '')).filter((line) => line.trim());
  const lines = cut(whole.length > 2 && /^\s*Expected: true$/.test(whole[0]) && /^\s*Actual: <false>$/.test(whole[1]) ? whole.slice(2) : whole, MOST_LINES);
  return `${place ? ` at ${place}` : ''}${isLate ? ', after its end, so something in it is not awaited' : ''}:\n${lines.map((line) => `  ${line}`).join('\n')}`;
}

function failures(failed, name) {
  const alike = new Map();
  for (const one of failed) {
    const key = `${one.file}\n${failure(one, name)}`;
    alike.set(key, [...(alike.get(key) ?? []), one]);
  }
  const groups = [...alike].map(([key, all]) => {
    const names = all.map(({ test }) => `"${test}"`);
    const more = names.length > MOST_ALIKE ? ` and ${names.length - MOST_ALIKE} more` : '';
    return { count: all.length, text: `- \`${all[0].file}\` ${names.length > 1 ? `${names.length} tests alike, ` : ''}${names.slice(0, MOST_ALIKE).join(', ')}${more}${key.slice(all[0].file.length + 1)}` };
  });
  const left = groups.slice(MOST_FAILURES).reduce((sum, { count }) => sum + count, 0);
  return [...groups.slice(0, MOST_FAILURES).map(({ text }) => text), ...(left > 0 ? [`… and ${left} more, in ${[...new Set([...alike.values()].slice(MOST_FAILURES).map(([{ file }]) => file))].slice(0, MOST_NAMED).join(', ')}.`] : [])];
}

function placeOf(places, changed) {
  return places.find((place) => changed.has(place.split(':')[0])) ?? places.find((place) => !place.startsWith('lib/core/')) ?? places[0] ?? '';
}

function told(one, changed) {
  const said = one.changes?.length > 0 ? one.changes : one.places.map(({ x, y, w, h, at }) => ({ said: `it differs in ${w}x${h} at ${x},${y}`, at }));
  return said.map((change) => ({ said: change.said, at: placeOf(change.at, changed) }));
}

function causes(differs, changed) {
  const pictures = differs.map((one) => ({ one, said: told(one, changed) }));
  const places = new Map();
  for (const picture of pictures) for (const at of new Set(picture.said.length > 0 ? picture.said.map((change) => change.at) : [''])) places.set(at, [...(places.get(at) ?? []), picture]);
  const rows = [];
  const open = new Set(pictures);
  while (places.size > 0 && rows.length < MOST_CAUSES) {
    const share = ([at, mine]) => [mine.filter((picture) => open.has(picture)).length, at === '' ? 0 : 1, mine.length];
    const [[at, mine]] = [...places].sort((one, other) => share(other).map((count, index) => count - share(one)[index]).find(Boolean) ?? 0);
    places.delete(at);
    const own = mine[0].said.filter((change) => change.at === at).map(({ said }) => said);
    if (!mine.some((picture) => open.has(picture)) && own.every((said) => MOVED.test(said))) continue;
    mine.forEach((picture) => open.delete(picture));
    const times = (said) => own.filter((other) => other === said).length;
    const lines = [...new Set(own)].map((said) => (times(said) > 1 ? `${said} (${times(said)} times)` : said));
    rows.push({ at, said: lines.length > 0 ? cut(lines, MOST_CHANGES) : ['only pixels, such as an image, a shadow or a gradient'], all: mine.map(({ one }) => one) });
  }
  return rows;
}

function pictureLines(root, results, takes, changed) {
  const latest = new Map();
  for (const { all } of results) for (const one of all) if (one.picture) latest.set(one.picture, one);
  const pictures = [...latest.values()];
  const of = (state) => pictures.filter((one) => one.state === state);
  const label = ({ picture }) => picture.split('/').at(-1).replace(/\.png$/, '');
  const names = (some) => `${some.map(label).sort().slice(0, MOST_NAMED).join(', ')}${some.length > MOST_NAMED ? ` and ${some.length - MOST_NAMED} more` : ''}`;
  const [differs, missing, fresh] = [of('differs'), of('missing'), of('new')];
  const lines = [];
  if (differs.length > 0) {
    lines.push(`${plural(differs.length, 'picture')} of ${pictures.length} ${takes ? `${differs.length === 1 ? 'is' : 'are'} taken anew` : `${differs.length === 1 ? 'differs' : 'differ'} from the approved one`}. What changed, by the widget:`);
    for (const { at, said, all } of causes(differs, changed)) lines.push(`- ${at ? `${at}, in ` : ''}${all.length === 1 ? label(all[0]) : `${all.length} pictures such as ${label(all[0])}`}: ${said.join('; ')}`);
    lines.push(`Changed: ${names(differs)}. Before and after stand side by side in \`${slashed(relative(root, differs[0].beside ?? root)).replace(/[^/]+$/, '')}\`, with the places marked.${takes ? '' : ' If the change is meant, look at a few and approve them with `"pictures": "take"`.'}`);
  }
  if (missing.length > 0) lines.push(`${plural(missing.length, 'picture')} ${missing.length === 1 ? 'has' : 'have'} no approved one yet: ${names(missing)}. \`"pictures": "take"\` makes ${missing.length === 1 ? 'it' : 'them'}.`);
  if (fresh.length > 0) lines.push(`${plural(fresh.length, 'new picture')}: ${names(fresh)}. Look at ${fresh.length === 1 ? 'it' : 'each'} once.`);
  return { lines, count: pictures.length, explained: new Set([...differs, ...missing].map((one) => one.picture)) };
}

function isExplained({ errors = [], prints = [] }, explained) {
  const said = [...prints, ...errors.flatMap(({ error }) => error.split('\n'))];
  return explained.size > 0 && isAboutPicture(said);
}

function noneNamed(wanted, count) {
  return { isGood: false, text: `No test of ${count === 1 ? 'this file' : `these ${count} files`} has "${wanted}" in its name, so none ran. A name is found as it stands, not as a pattern.` };
}

function withoutRepeats(lines) {
  const blocks = [];
  for (const line of lines) {
    if (/^\s/.test(line) && blocks.length > 0) blocks.at(-1).body.push(line);
    else blocks.push({ head: line, body: [] });
  }
  const alike = new Map();
  for (const block of blocks) {
    const [, place, question] = CHANGED_TEXT.exec(block.head) ?? [];
    const key = place ? block.body.join('\n') : block;
    alike.set(key, { ...block, question, places: [...(alike.get(key)?.places ?? []), place] });
  }
  return [...alike.values()].flatMap(({ head, body, places, question }) => {
    const names = `${places.slice(0, MOST_ALIKE).join(', ')}${places.length > MOST_ALIKE ? ` and ${places.length - MOST_ALIKE} more` : ''}`;
    return [places.length > 1 ? `${names} read differently in the same way.${question}` : head, ...body];
  });
}

function sayings(results) {
  const saying = results.map(({ file, all }) => ({ file, said: all.filter(({ said }) => said !== undefined).map(({ said }) => said.trimEnd()) })).filter(({ said }) => said.some(Boolean));
  return cut(saying.flatMap(({ file, said }) => [...(saying.length > 1 ? [`\`${file}\` says:`] : []), ...withoutRepeats(said)]), MOST_SAID);
}

export function plainReport({ isGood, isNone, name: wanted, count, output, seconds: took, about, isTelling }) {
  if (isNone) return noneNamed(wanted, count);
  const said = output.split('\n').map((line) => line.trimEnd()).filter((line) => line.trim());
  const head = `${isGood ? 'All tests passed' : 'Some tests failed'} in ${seconds(took)}.${about} This was \`flutter test\`, since the faster way does not work here.`;
  return { isGood, text: [head, ...(!isGood || isTelling ? cut(said.filter((line) => line !== 'All tests passed!'), MOST_PLAIN) : [])].join('\n') };
}

export function testReport({ root, package: name, name: wanted, results, theirs, errors, lines: compiler = [], seconds: took, takes, changed = new Set(), about = '' }) {
  if (errors > 0) {
    const said = [...new Set(compiler.filter((line) => line.trim()).map((line) => line.replaceAll(ROOT, '')))];
    return { isGood: false, text: [NOT_COMPILED, ...cut(said, 14)].join('\n') };
  }
  const tests = results.flatMap(({ file, all }) => all.filter((one) => one.test).map((one) => ({ ...one, file })));
  const failed = tests.filter((one) => one.errors);
  const skipped = results.reduce((sum, { all }) => sum + all.reduce((some, one) => some + (one.skipped ?? 0), 0), 0);
  const broken = results.filter(({ all, ended, faults }) => faults || ended || all.some((one) => one.broken));
  const pictures = pictureLines(root, results, takes, changed);
  const others = failed.flatMap((one) => {
    if (!isExplained(one, pictures.explained)) return [one];
    const besides = besidesPictures(one);
    return besides ? [{ ...one, ...besides }] : [];
  });
  const count = `${plural(tests.length, 'test')} of ${plural(results.length, 'file')}`;
  if (wanted && tests.length === 0 && skipped === 0 && broken.length === 0 && (!theirs || theirs.isNone)) return noneNamed(wanted, results.length + (theirs?.files.length ?? 0));
  const theyPass = !theirs || theirs.isGood || theirs.isNone;
  const isGood = failed.length === 0 && broken.length === 0 && theyPass;
  const second = results.filter(({ isSecond }) => isSecond).map(({ file }) => `\`${file}\``);
  const unread = `${plural(broken.length, 'file')} did not run`;
  const passed = isGood ? `${tests.length === 1 ? 'The' : 'All'} ${count} passed in ${seconds(took)}.` : tests.length === 0 && broken.length > 0 ? `${unread}, in ${seconds(took)}.` : `${count} passed in ${seconds(took)}, and ${broken.length > 0 ? unread : 'others did not'}.`;
  const head = failed.length === 0 ? passed : `${failed.length} of ${count} failed, in ${seconds(took)}${others.length === 0 && broken.length === 0 ? ', each by its picture' : ''}.`;
  const text = [
    `${head}${about}${skipped > 0 ? ` ${plural(skipped, 'test')} ${skipped === 1 ? 'is' : 'are'} marked to be skipped.` : ''}`,
    ...pictures.lines,
    ...failures(others, name),
    ...sayings(results),
    ...(second.length > 0 ? [`Failed at first and passed at a second try alone: ${second.slice(0, MOST_NAMED).join(', ')}${second.length > MOST_NAMED ? ` and ${second.length - MOST_NAMED} more` : ''}. Such a test depends on the time, on chance or on the load.`] : []),
    ...(theirs ? [`${plural(theirs.files.length, 'file')} with settings of ${theirs.files.length === 1 ? 'its' : 'their'} own, such as \`${theirs.files[0]}\`, ran with \`flutter test\`: ${theirs.isNone ? `none has a test with "${wanted}" in its name.` : theirs.isGood ? 'all passed.' : 'some tests failed.'}`, ...(theyPass ? [] : cut(theirs.output.split('\n').map((line) => line.trimEnd()).filter((line) => line.trim()), MOST_PLAIN))] : []),
    ...broken.map(({ file, all, ended, faults }) => `- \`${file}\` did not run: ${faults ? `it does not compile. ${faults}` : ended ? 'its process ended or said nothing for two minutes.' : cut(all.find((one) => one.broken).broken.split('\n'), 4).join(' ')}`),
  ];
  return { isGood, text: text.join('\n') };
}

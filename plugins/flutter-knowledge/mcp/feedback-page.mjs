const SECTIONS = {
  bug: ['Bugs', 'Broken, wrong or misleading.'],
  correction: ['Corrected by the user', 'What a skill had the agent do and the user wanted another way.'],
  improvement: ['Improvements', 'It works, but not as well as it could.'],
  idea: ['Ideas', 'A case, a tool or a rule that is not there yet.'],
};
const HEAVY = ['high', 'medium', 'low'];
const SMALL_WORDS = new Set(['the', 'and', 'for', 'that', 'with', 'from', 'this', 'its', 'not', 'are', 'was', 'when', 'into', 'does', 'has', 'have', 'only', 'could', 'would', 'should', 'also', 'one', 'but', 'than', 'what', 'which']);
const ALIKE = 0.55;
const FRAME = /^Step \d+, `.*?`: | The (?:step|\d+ steps) after it did not run\.$/g;
const SHORT = 300;
const MOST_ROWS = 25;
const INTRO =
  'What agents and the tools of the plugin noted while they worked here: what broke, what works but could be better, and what is missing. It is for the people who improve the plugin; nothing in it is a rule or a task for this project. ' +
  'Git ignores this folder and nothing is sent anywhere. Passwords, keys and what was typed into the app are left out, but read it once before you give it to somebody else.';

const LEVELS = 'How much agents write is set by `feedback` in `.flutter-knowledge/config.yaml`: `all`, `balanced` (as without the line), `important` or `off`.';

function day(at) {
  return new Date(at).toLocaleString('sv-SE').slice(0, 16);
}

function flat(text) {
  return `${text}`.replace(/\s+/g, ' ').trim();
}

function shortly(text) {
  return text.length > SHORT ? `${text.slice(0, SHORT).trimEnd()} …` : text;
}

function ended(text) {
  return /[.!?…]$/.test(text) ? text : `${text}.`;
}

function cell(text) {
  return flat(text).replace(/\|/g, '\\|');
}

function code(text) {
  const inside = flat(text);
  return inside.includes('`') ? `\`\` ${inside} \`\`` : `\`${inside}\``;
}

function numbers(version) {
  const parts = `${version}`.replace(/^v/, '').split(/[.+-]/);
  return [0, 1, 2].map((index) => Number(parts[index]) || 0);
}

function isFrom(version, first) {
  const [a, b] = [version, first].map(numbers);
  const at = a.findIndex((number, index) => number !== b[index]);
  return at < 0 || a[at] > b[at];
}

export function partOf(place) {
  const name = place.split(/[\s,;:()`'"]+/).find((word) => /\w[-_/]\w|\.\w+$/.test(word)) ?? place;
  return name.replace(/^.*\bskills\//, '').replace('/scripts/', '/').replace(/\/SKILL\.md$/, '');
}

function wordsOf(title) {
  return new Set((title.toLowerCase().match(/[\p{L}\p{N}_]{3,}/gu) ?? []).filter((word) => !SMALL_WORDS.has(word)));
}

function gistOf({ kind, title }) {
  const said = kind === 'refused' ? title.replace(FRAME, '').replace(/`[^`]*`|"[^"]*"/g, ' ') : title;
  return flat(said).toLowerCase();
}

function isAlike(one, other) {
  if (one.kind !== other.kind || partOf(one.part) !== partOf(other.part)) return false;
  if (gistOf(one) === gistOf(other)) return true;
  const own = wordsOf(partOf(one.part));
  const [a, b] = [one, other].map((entry) => new Set([...wordsOf(gistOf(entry))].filter((word) => !own.has(word))));
  const both = [...a].filter((word) => b.has(word)).length;
  return both >= 3 && both / Math.min(a.size, b.size) >= ALIKE;
}

function joined(entries) {
  const [first] = entries;
  return {
    ...first,
    weight: HEAVY.find((weight) => entries.some((entry) => entry.weight === weight)) ?? 'medium',
    times: entries.reduce((count, { times }) => count + times, 0),
    at: entries.map(({ at }) => at).sort()[0],
    last: entries.map(({ last }) => last).sort().at(-1),
    versions: [...new Set(entries.flatMap(({ versions }) => versions))],
    projects: [...new Set(entries.flatMap(({ projects }) => projects))],
    others: entries.slice(1).map((other) => (flat(other.title).toLowerCase() === flat(first.title).toLowerCase() ? { ...other, title: '' } : other)).filter(({ title, happened, better }) => title || happened !== first.happened || better !== first.better),
  };
}

function groups(entries) {
  let found = [];
  for (const entry of entries) {
    const near = found.filter((group) => group.some((other) => other.id === entry.id || isAlike(other, entry)));
    found = [...found.filter((group) => !near.includes(group)), [...near.flat(), entry]];
  }
  return found.map(joined);
}

function facts(ticket, several) {
  const { title, place, happened, better, itself, stack, calls = [], on = {}, others } = ticket;
  const machine = Object.entries(on).map(([name, value]) => (['harness', 'system'].includes(name) ? value : `${name[0].toUpperCase()}${name.slice(1)} ${value}`));
  return [
    place && ['Where', flat(place)],
    happened && flat(happened) !== flat(title) && ['Now', flat(happened)],
    better && ['Better', flat(better)],
    ...others.map((other) => ['Also noted as', [other.title, other.happened && shortly(other.happened), other.better && `Better: ${shortly(other.better)}`].filter(Boolean).map(flat).map(ended).join(' ')]),
    ...calls.flatMap(({ tool, input, answer, seconds }) => [['Call', `${code(`${tool} ${input}`)}, ${seconds} s`], !itself && answer && ['It answered', flat(answer)]]),
    stack && ['In', stack.map(code).join(', ')],
    several && ['Projects', ticket.projects.join(', ')],
    ['Seen', `${ticket.times === 1 ? 'once' : `${ticket.times} times`}, ${day(ticket.at) === day(ticket.last) ? '' : `${day(ticket.at)} to `}${day(ticket.last)}, version ${ticket.versions.join(', ')}${itself ? ', noted by the plugin itself' : ''}`],
    machine.length > 0 && ['With', machine.join(', ')],
  ].filter(Boolean).map(([name, value]) => `- **${name}:** ${value}`);
}

function table(titles, rows) {
  return ['', ...[titles, titles.map(() => '---'), ...rows].map((row) => `| ${row.join(' | ')} |`)];
}

function part(title, about, lines) {
  return ['', `## ${title}`, '', about, ...lines];
}

export function feedbackPage(logs, { from } = {}) {
  const all = logs.flatMap(({ name, entries }) => entries.map((entry) => ({ ...entry, projects: [name] }))).filter(({ versions }) => !from || versions.some((version) => isFrom(version, from)));
  const often = (a, b) => HEAVY.indexOf(a.weight) - HEAVY.indexOf(b.weight) || b.times - a.times || b.last.localeCompare(a.last);
  const tickets = groups(all.filter(({ kind }) => SECTIONS[kind])).sort(often);
  const counted = (kind) => groups(all.filter((entry) => entry.kind === kind)).sort((a, b) => b.times - a.times || b.last.localeCompare(a.last));
  const order = Object.keys(SECTIONS);
  const listed = order.flatMap((kind) => tickets.filter((ticket) => ticket.kind === kind)).map((ticket, index) => ({ ...ticket, number: index + 1 }));
  const refused = counted('refused');
  const rules = counted('rule');
  const used = {};
  for (const { use = {} } of all.filter(({ kind }) => kind === 'usage')) {
    for (const [tool, one] of Object.entries(use)) for (const [name, value] of Object.entries(one)) (used[tool] ??= {})[name] = (used[tool][name] ?? 0) + value;
  }
  return `${[
    '# Feedback on the flutter-knowledge plugin',
    '',
    logs.length > 1 || from ? INTRO : `${INTRO} ${LEVELS}`,
    ...(listed.length > 0
      ? table(['#', 'Kind', 'Part', 'Ticket', 'Weight', 'Times', 'Last'], listed.map(({ number, kind, part: from_, title, weight, times, last }) => [number, kind, cell(from_), cell(title), weight, times, day(last).slice(0, 10)]))
      : ['', 'No tickets so far.']),
    ...order.filter((kind) => listed.some((ticket) => ticket.kind === kind)).flatMap((kind) =>
      part(...SECTIONS[kind], listed.filter((ticket) => ticket.kind === kind).flatMap((ticket) => ['', `### ${ticket.number}. ${flat(ticket.part)}: ${flat(ticket.title)}`, '', ...facts(ticket, logs.length > 1)]))),
    ...(refused.length > 0
      ? part('Calls the tools turned down', 'Where agents stumble: a step or an input that a tool could not take.',
          table(['Tool', 'It answered', 'Times', 'Last'], refused.slice(0, MOST_ROWS).map((entry) => [cell(entry.part), cell(entry.title), entry.times, day(entry.last).slice(0, 10)])))
      : []),
    ...(rules.length > 0
      ? part('Conventions that new code broke', 'What the skills do not get across yet. `Late` counts those that only the check at the end of a turn found.',
          table(['Rule', 'Times', 'Late', 'Last', 'Such as'], rules.map((entry) => [entry.part, entry.times, entry.late ?? 0, day(entry.last).slice(0, 10), cell(entry.title)])))
      : []),
    ...(Object.keys(used).length > 0
      ? part('How the tools were used', 'All calls, to weigh the numbers above.',
          table(['Tool', 'Calls', 'Failed', 'Turned down', 'Seconds each'], Object.entries(used).sort(([, a], [, b]) => b.calls - a.calls)
            .map(([tool, use]) => [tool, use.calls, use.failed ?? 0, use.refused ?? 0, Math.round((use.seconds / use.calls) * 10) / 10])))
      : []),
  ].join('\n')}\n`;
}

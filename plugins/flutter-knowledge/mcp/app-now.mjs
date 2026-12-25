import { AppRequests } from './app-requests.mjs';
import { quoted, screenOf } from './app-screen.mjs';
import { errorLines } from './live-app.mjs';

const CORE = 'lib/core/';
const MAX_FILES = 14;
const MAX_TEXTS = 6;
const MAX_FAILED = 3;
const MAX_TEXT = 40;

function shown(text) {
  const line = text.replace(/\s+/g, ' ').trim();
  return quoted(line.length > MAX_TEXT ? `${line.slice(0, MAX_TEXT)}…` : line);
}

function filesOf(widgets) {
  const files = new Map();
  const own = widgets.filter(({ path }) => !path.startsWith(CORE));
  own.forEach(({ path, line, text, depth }, index) => {
    const texts = files.get(path) ?? new Map();
    const next = own[index + 1];
    const repeated = next && next.text === text && next.depth > depth && next.path === path;
    if (text && !repeated) texts.set(line, [...(texts.get(line) ?? []), text]);
    files.set(path, texts);
  });
  return files;
}

function screenLine(widgets) {
  const files = [...filesOf(widgets)];
  if (files.length === 0) return '';
  const folder = files[0][0].slice(0, files[0][0].lastIndexOf('/') + 1);
  const described = files.slice(0, MAX_FILES).map(([path, texts]) => {
    const lines = [...texts].slice(0, MAX_TEXTS).map(([line, [first, ...others]]) => `${shown(first)} :${line}${others.length > 0 ? ` and ${others.length} more` : ''}`);
    return `${path.startsWith(folder) ? path.slice(folder.length) : path}${lines.length > 0 ? ` (${lines.join(', ')})` : ''}`;
  });
  const more = files.length > MAX_FILES ? [`…and ${files.length - MAX_FILES} more files`] : [];
  return `On the screen, from ${folder}: ${[...described, ...more].join(', ')}`;
}

export async function appNow(live, app, since = 0) {
  const requests = new AppRequests(live, app);
  const [{ widgets, selected }, errors, logged, failed] = await Promise.all([screenOf(live, app), live.errors(app), live.loggedErrors(app), requests.failed(since, MAX_FAILED)]);
  return {
    screen: screenLine(widgets),
    selected: selected && `Selected in the inspector: ${selected.name}${selected.text ? ` ${shown(selected.text)}` : ''} ${selected.path}:${selected.line}`,
    news: [...errorLines(errors).map((line) => `Runtime error: ${line}`), ...logged.map((line) => `Logged: ${line}`), ...failed.map((line) => `Failed request: ${line}`)],
  };
}

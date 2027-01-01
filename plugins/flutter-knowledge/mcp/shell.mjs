import { execFile, spawnSync } from 'node:child_process';
import { availableParallelism, loadavg } from 'node:os';
import { setTimeout as sleep } from 'node:timers/promises';
import { eachLine } from './project.mjs';

const LIMIT = 20000;
const MOST_BYTES = 64 * 1024 * 1024;
const TOO_BUSY = 5;
const LISTS_WITHIN = 3000;
const FILMS_WITHIN = 20000;
const WRONG = [/\berror\b|reason:/i, /\b(?:unable|invalid|failed|cannot|denied)\b/i];
const ENDED = 'flutter-knowledge: the recording has ended';

export function done(command, args, { started, ...options } = {}) {
  return new Promise((ready, refuse) => {
    const child = execFile(command, args, { timeout: LIMIT, maxBuffer: MOST_BYTES, ...options }, (error, stdout, stderr) => (error ? refuse(Object.assign(error, { stdout, stderr })) : ready(stdout)));
    started?.(child);
  });
}

const [STOP, KEPT, LOST] = ['stop', 'kept', 'lost'];
const OURS = 'ours() { [ "$(ps -o ppid= -p $film | tr -dc 0-9)" = $$ ]; }';
const STOPS = 'kill -INT $film; count=0; while [ $count -lt 20 ] && ours; do sleep 1; count=$((count + 1)); done; ours && kill -9 $film';

export function recorder(command, file) {
  const reader = `{ read -r word <&3; case "$word" in ${KEPT}|${LOST}) ;; *) if [ "$word" = ${STOP} ] || ours; then ${STOPS}; fi;; esac 2>/dev/null; [ "$word" = ${KEPT} ] || [ "$word" = ${STOP} ]; } & reader=$!`;
  return `trap "" HUP PIPE; ${OURS}; exec 3<&0; ${command} 3<&- & film=$!; ${reader}; wait $film; echo ${ENDED}; wait $reader || rm -f ${file}`;
}

export async function filmed(child, isStart) {
  const said = [];
  let endedAt;
  child.stdin.on('error', () => {});
  const gone = new Promise((ready) => child.on('error', ready).on('close', ready));
  const [began, ended] = [later(), later()];
  const hear = (line) => {
    if (line === ENDED) ended.resolve((endedAt = Date.now()));
    else if (isStart(line)) began.resolve({ at: Date.now(), line });
    else if (line.trim()) said.push(line.trim());
  };
  eachLine(child.stdout, hear);
  eachLine(child.stderr, hear);
  gone.then(() => ended.resolve());
  const within = (wait) => sleep(wait, undefined, { ref: false });
  const start = await Promise.race([began.promise, ended.promise, within(FILMS_WITHIN)]);
  const stop = async (word) => {
    const early = endedAt;
    child.stdin.end(early ? `${word}\n` : word === KEPT ? `${STOP}\n` : '');
    if (!(await Promise.race([ended.promise.then(() => true), within(FILMS_WITHIN)]))) endWithAll(child);
    return { ended: early, reason: reasonIn(said) };
  };
  if (start?.at) return { ...start, stop: () => stop(KEPT) };
  await stop(LOST);
  await Promise.race([gone, within(LISTS_WITHIN)]);
  throw new Error(['the phone did not begin to record', reasonIn(said)].filter(Boolean).join(': '));
}

export function reasonIn(lines) {
  const at = WRONG.map((form) => lines.findIndex((line) => form.test(line))).find((place) => place >= 0) ?? -1;
  const [line = '', next = ''] = at < 0 ? lines.slice(-1) : lines.slice(at, at + 2);
  return (line.endsWith(':') ? `${line} ${next}` : line).trim().replace(/\.$/, '');
}

export function reasonOf({ killed, stderr, message }) {
  return killed ? 'it took too long' : reasonIn((stderr?.trim() || message).split('\n').map((line) => line.trim()).filter(Boolean));
}

function later() {
  const made = {};
  made.promise = new Promise((resolve) => (made.resolve = resolve));
  return made;
}

export function endWithAll(child) {
  if (!child?.pid || child.exitCode !== null || child.signalCode !== null) return;
  const { stdout } = spawnSync('ps', ['-Ao', 'pid=,ppid='], { encoding: 'utf8', timeout: LISTS_WITHIN, killSignal: 'SIGKILL' });
  const all = [...(stdout ?? '').matchAll(/^ *(\d+) +(\d+) *$/gm)].map(([, ...ids]) => ids.map(Number));
  const below = (id) => all.filter(([, parent]) => parent === id).flatMap(([pid]) => [pid, ...below(pid)]);
  const started = below(child.pid);
  child.kill();
  for (const pid of started) {
    try {
      process.kill(pid);
    } catch {}
  }
}

export function overload() {
  const [load, cores] = [Math.round(loadavg()[0]), availableParallelism()];
  return load > TOO_BUSY * cores ? ` This computer is overloaded (a load of ${load} on ${cores} cores), which slows all of it down.` : '';
}

const HEREDOC = /<<-?[ \t]*(["']?)(\w+)\1([^\n]*)\n[\s\S]*?(?:\n[ \t]*\2[ \t]*(?=\n|$)|$)/g;

export function commandsIn(text) {
  const plain = text.replace(HEREDOC, (_, quote, word, rest) => rest);
  const commands = [''];
  let quote = '';
  for (let at = 0; at < plain.length; at += 1) {
    const letter = plain[at];
    if (letter === '\\' && quote !== "'") commands[commands.length - 1] += plain.slice(at, (at += 1) + 1);
    else if (quote || !/[;&|()\n]/.test(letter)) {
      if (quote ? letter === quote : /["']/.test(letter)) quote = quote ? '' : letter;
      commands[commands.length - 1] += letter;
    } else if (letter === '&' && (plain[at - 1] === '>' || plain[at + 1] === '>')) commands[commands.length - 1] += letter;
    else commands.push('');
  }
  return commands.map((command) => command.trim()).filter(Boolean);
}

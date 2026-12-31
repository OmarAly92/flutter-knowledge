import { execFile, spawnSync } from 'node:child_process';
import { availableParallelism, loadavg } from 'node:os';

const LIMIT = 20000;
const MOST_BYTES = 64 * 1024 * 1024;
const TOO_BUSY = 5;
const LISTS_WITHIN = 3000;

export function done(command, args, { started, ...options } = {}) {
  return new Promise((ready, refuse) => {
    const child = execFile(command, args, { timeout: LIMIT, maxBuffer: MOST_BYTES, ...options }, (error, stdout, stderr) => (error ? refuse(Object.assign(error, { stdout, stderr })) : ready(stdout)));
    started?.(child);
  });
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

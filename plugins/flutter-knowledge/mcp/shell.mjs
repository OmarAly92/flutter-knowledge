import { execFile } from 'node:child_process';
import { availableParallelism, loadavg } from 'node:os';

const LIMIT = 20000;
const MOST_BYTES = 64 * 1024 * 1024;
const TOO_BUSY = 5;

export function done(command, args, options = {}) {
  return new Promise((ready, refuse) => {
    execFile(command, args, { timeout: LIMIT, maxBuffer: MOST_BYTES, ...options }, (error, stdout) => (error ? refuse(error) : ready(stdout)));
  });
}

export function overload() {
  const [load, cores] = [Math.round(loadavg()[0]), availableParallelism()];
  return load > TOO_BUSY * cores ? ` This computer is overloaded (a load of ${load} on ${cores} cores), which slows all of it down.` : '';
}

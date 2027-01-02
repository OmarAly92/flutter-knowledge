import { execFile, spawn } from 'node:child_process';
import { randomUUID } from 'node:crypto';
import { existsSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { eachLine } from './project.mjs';

export const SCHEME = 'org-dartlang-root';
const SERVER = 'dart-sdk/bin/snapshots/frontend_server_aot.dart.snapshot';
const WINDOWS = process.platform === 'win32' ? '.exe' : '';

function versionsOf(cache) {
  try {
    const { frameworkVersion, channel, repositoryUrl, frameworkRevision, engineRevision, dartSdkVersion } = JSON.parse(readFileSync(join(cache, 'flutter.version.json'), 'utf8'));
    const facts = { VERSION: frameworkVersion, CHANNEL: channel, GIT_URL: repositoryUrl, FRAMEWORK_REVISION: frameworkRevision?.slice(0, 10), ENGINE_REVISION: engineRevision?.slice(0, 10), DART_VERSION: dartSdkVersion?.split(' ')[0] };
    return Object.entries(facts).filter(([, value]) => value).map(([key, value]) => `-DFLUTTER_${key}=${value}`);
  } catch {
    return [];
  }
}

export function canCompile(cache) {
  return existsSync(join(cache, SERVER));
}

const compilerOf = (cache) => [join(cache, `dart-sdk/bin/dartaotruntime${WINDOWS}`), join(cache, SERVER), '--sdk-root', join(cache, 'artifacts/engine/common/flutter_patched_sdk/')];

export function compileAlone(cache, source, output) {
  const [runtime, ...server] = compilerOf(cache);
  return new Promise((done) => {
    execFile(runtime, [...server, '--target=flutter', '--no-link-platform', '--no-print-incremental-dependencies', '--output-dill', output, source], { timeout: 60000 }, (error) => done(!error && existsSync(output)));
  });
}

export class TestCompiler {
  #child;
  #waiting;
  #boundary;
  #lines = [];
  #isFirst = true;
  #failed = false;
  gone;
  hasCompiled = false;

  constructor({ cache, roots, packages, output, start }) {
    const [runtime, ...server] = compilerOf(cache);
    this.#child = spawn(
      runtime,
      [
        ...server, '--incremental', '--no-print-incremental-dependencies', '--target=flutter', '--experimental-emit-debug-metadata',
        ...versionsOf(cache), ...roots.flatMap((folder) => ['--filesystem-root', folder]), '--filesystem-scheme', SCHEME, '--output-dill', output, '--packages', packages, '-Ddart.vm.profile=false', '-Ddart.vm.product=false', '--enable-asserts', '--track-widget-creation',
        ...(start ? ['--initialize-from-dill', start] : []), '--verbosity=error',
      ],
      { cwd: roots[0], stdio: ['pipe', 'pipe', 'pipe'] },
    );
    this.gone = new Promise((done) => {
      const end = () => {
        this.isGone = true;
        this.#waiting?.({ errors: 1, isBroken: true, lines: this.#lines.slice(-20) });
        done();
      };
      this.#child.on('error', end).on('exit', end);
    });
    this.#child.stdin.on('error', () => {});
    eachLine(this.#child.stdout, (line) => this.#hear(line));
    eachLine(this.#child.stderr, (line) => this.#lines.push(line));
  }

  compile(entry, changed) {
    const told = new Promise((done) => (this.#waiting = done));
    this.#lines = [];
    if (this.isGone) return Promise.resolve({ errors: 1, isBroken: true, lines: [] });
    if (this.#isFirst) {
      this.#isFirst = false;
      this.#say([`compile ${entry}`]);
      return told;
    }
    const key = randomUUID();
    this.#say([this.#failed ? 'reject' : 'accept', 'reset', `recompile ${entry} ${key}`, ...changed, key]);
    return told;
  }

  close() {
    this.#child.kill();
  }

  #say(lines) {
    this.#child.stdin.write(`${lines.join('\n')}\n`);
  }

  #hear(line) {
    if (line.startsWith('result ')) {
      this.#boundary = line.slice(7);
    } else if (this.#boundary && line.startsWith(`${this.#boundary} `)) {
      const [, file, errors] = /^(.*) (\d+)$/.exec(line.slice(this.#boundary.length + 1)) ?? [];
      this.#boundary = undefined;
      this.#failed = Number(errors ?? 1) > 0;
      this.hasCompiled ||= !this.#failed;
      this.#waiting?.({ file, errors: Number(errors ?? 1), lines: this.#lines });
    } else if (line !== this.#boundary) {
      this.#lines.push(line);
    }
  }
}

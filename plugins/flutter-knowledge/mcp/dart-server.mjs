import { spawn } from 'node:child_process';
import { createInterface } from 'node:readline';
import { pathToFileURL } from 'node:url';
import { WINDOWS, dartCommand } from './project.mjs';

export class DartServer {
  #child;
  #ready;
  #pending = new Map();
  #count = 0;
  #root;
  closed = false;

  constructor(root) {
    const dart = dartCommand(root);
    this.#root = root;
    this.#child = spawn(dart, ['mcp-server'], {
      cwd: root,
      stdio: ['pipe', 'pipe', 'ignore'],
      shell: WINDOWS && dart === 'dart',
    });
    this.#child.on('error', () => this.#stopped('Dart could not be started'));
    this.#child.on('exit', () => this.#stopped('the Dart MCP server stopped'));
    this.#child.stdin.on('error', () => {});
    createInterface({ input: this.#child.stdout }).on('line', (line) => this.#receive(line));
    this.#ready = this.#request('initialize', {
      protocolVersion: '2025-06-18',
      capabilities: { roots: {} },
      clientInfo: { name: 'flutter-knowledge', version: '1' },
    }).then(() => this.#send({ method: 'notifications/initialized' }));
    this.#ready.catch(() => {});
  }

  async call(name, args = {}) {
    await this.#ready;
    const result = await this.#request('tools/call', { name, arguments: args });
    return result.content.filter((part) => part.type === 'text').map((part) => part.text);
  }

  close() {
    this.closed = true;
    this.#child.stdin.end();
    this.#child.kill();
  }

  #send(message) {
    this.#child.stdin.write(`${JSON.stringify({ jsonrpc: '2.0', ...message })}\n`);
  }

  #request(method, params, limit = 45000) {
    if (this.closed) return Promise.reject(new Error('the Dart MCP server stopped'));
    const id = ++this.#count;
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        this.#pending.delete(id);
        reject(new Error(`the Dart MCP server did not answer in ${limit / 1000} seconds`));
      }, limit);
      const settle = (finish) => (value) => {
        clearTimeout(timer);
        finish(value);
      };
      this.#pending.set(id, { resolve: settle(resolve), reject: settle(reject) });
      this.#send({ id, method, params });
    });
  }

  #receive(line) {
    let message;
    try {
      message = JSON.parse(line);
    } catch {
      return;
    }
    if (message.method === 'roots/list') {
      this.#send({ id: message.id, result: { roots: [{ uri: pathToFileURL(this.#root).href }] } });
    } else if (message.method && message.id !== undefined) {
      this.#send({ id: message.id, result: {} });
    } else if (this.#pending.has(message.id)) {
      const { resolve, reject } = this.#pending.get(message.id);
      this.#pending.delete(message.id);
      if (message.error) reject(new Error(message.error.message));
      else resolve(message.result);
    }
  }

  #stopped(reason) {
    this.closed = true;
    for (const { reject } of this.#pending.values()) reject(new Error(reason));
    this.#pending.clear();
  }
}

import { AppLaunch } from './app-launch.mjs';
import { DartServer } from './dart-server.mjs';
import { Journal } from './feedback.mjs';
import { LiveApp } from './live-app.mjs';
import { LAUNCHES, recordServer } from './project.mjs';
import { Refusal } from './refusal.mjs';
import { TestRuns } from './run-tests.mjs';
import { SourceCheck } from './source-check.mjs';

function isTypo(one, other) {
  const longest = Math.max(one.length, other.length);
  if (one === other || Math.min(one.length, other.length) < 5 || longest > Math.min(one.length, other.length) + 1 || /\d/.test(one + other)) return false;
  let start = 0;
  while (one[start] === other[start]) start += 1;
  let end = 0;
  while (one.at(-1 - end) === other.at(-1 - end) && end < longest - start - 1) end += 1;
  const differs = longest - start - end;
  const isSwapped = differs === 2 && one[start] === other[start + 1] && one[start + 1] === other[start];
  return start > 0 && end > 0 && (differs === 1 || isSwapped);
}

class OtherPhone {
  #main;

  constructor(main, record) {
    const { root, name, source, journal, tests } = main;
    this.#main = main;
    Object.assign(this, { root, name, source, journal, tests });
    this.launch = new AppLaunch(root, name, (uri) => this.live.follow(uri), record);
    this.live = new LiveApp(root, { uncaught: (app) => this.launch.uncaught(app), own: () => this.launch.own, isAside: true });
  }

  get dart() {
    return this.#main.dart;
  }

  get phones() {
    return this.#main.phones;
  }

  as(person) {
    return this.#main.as(person);
  }

  isTaken(app) {
    return this.#main.isTaken(app, this);
  }

  close() {
    this.live.close();
    this.launch.close();
  }
}

export class OpenProject {
  #dart;
  #people = new Map();

  constructor(root, name, harness) {
    this.root = root;
    this.name = name;
    this.launch = new AppLaunch(root, name, (uri) => this.live.follow(uri));
    this.live = new LiveApp(root, { uncaught: (app) => this.launch.uncaught(app), own: () => this.launch.own });
    this.source = new SourceCheck(root);
    this.journal = new Journal(root, harness);
    this.tests = new TestRuns(root, process.env.CLAUDE_CODE_SESSION_ID);
    this.phones = [this];
    recordServer(root, true);
  }

  get dart() {
    if (!this.#dart || this.#dart.closed) this.#dart = new DartServer(this.root);
    return this.#dart;
  }

  as(person) {
    const who = person.toLowerCase();
    if (!this.#people.has(who)) {
      const known = [...this.#people.keys()].find((one) => isTypo(one, who));
      if (known) throw new Refusal(`there is no \`${person}\` here, only \`${known}\`.`);
      const isFirst = this.#people.size === 0;
      if (!isFirst && this.phones.length === LAUNCHES.length) throw new Refusal(`${LAUNCHES.length} phones at once are the most, and ${[...this.#people.keys()].join(', ')} have one each.`);
      if (!isFirst) this.phones.push(new OtherPhone(this, LAUNCHES[this.phones.length]));
      this.#people.set(who, isFirst ? this : this.phones.at(-1));
    }
    return this.#people.get(who);
  }

  isTaken(app, by = this) {
    return this.phones.some((phone) => phone !== by && (phone.uses === app.uri || phone.launch.owns(app)));
  }

  close() {
    for (const phone of this.phones.slice(1)) phone.close();
    this.live.close();
    this.launch.close();
    this.source.close();
    this.tests.close();
    this.journal.close();
    this.#dart?.close();
    recordServer(this.root, false);
  }
}

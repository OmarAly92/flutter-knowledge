import { existsSync, readdirSync } from 'node:fs';
import { join, posix, sep } from 'node:path';
import { dart } from './live-app.mjs';
import { packageName, readText } from './project.mjs';
import { Refusal } from './refusal.mjs';
import { wordsOf } from './step-target.mjs';

export const ROUTE = /^open\s+(\/?[\w-]\S*)(?:\s+(\S.*))?$/is;
const ROUTER = /rout/i;
const MAKES_ROUTES = /\bonGenerateRoute\b/;
const TAKES_ARGUMENTS = /\barguments\b/;
const NAME = /(['"])(\/?[\w-][\w/-]*)\1/g;
const COMMON = /^(?:screen|page|view|route|the)$/;
const MOST_NAMES = 8;
const LOST = /Could not find a generator for route RouteSettings\("([^"]+)"/;
const MISSING = /type 'Null' is not a subtype of type '([^']+)'/;
const SAMPLES = { int: '7', num: '7', double: '7.5', bool: 'true', String: "'abc'" };
const OWNER = /(?:Cubit|Bloc|Controller|Notifier)$/;
const LOCATED = /\b(\w+)<\w*(?:Cubit|Bloc|Controller|Notifier)\w*>\(\)/;
const RAW = String.raw`(?<!\w)r(?:'''.*?'''|""".*?"""|'[^']*'|"[^"]*")`;
const PLAIN = String.raw`'''(?:\\.|[^\\])*?'''|"""(?:\\.|[^\\])*?"""|'(?:\\.|[^'\\])*'|"(?:\\.|[^"\\])*"`;
const STRING = new RegExp(`${RAW}|${PLAIN}`, 'gs');
const NAMES = /(?<![\w.])[A-Z]\w*/g;
const INNERMOST = /(?:\b([A-Z]\w*)(?:<[^()]*>)?(?:\.\w+)?)?\([^()]*\)/;
const HOLDS = '\u0001';
const HELD = /\u0001(\d+)\u0001/g;
const PART_OF = /^part of\s+(['"])([^'"]+)\1/m;

const PUSH = {
  from: 'package:flutter/src/widgets/navigator.dart',
  source: `(String name, Object? given) {
  NavigatorState? navigator;
  void visit(Element element) {
    if (navigator == null && element is StatefulElement && element.state is NavigatorState) navigator = element.state as NavigatorState;
    if (navigator == null) element.visitChildren(visit);
  }
  visit(WidgetsBinding.instance.rootElement!);
  final first = navigator?._history.where((entry) => entry.isPresent).firstOrNull?.route;
  if (given == null && first?.settings.name == name) {
    Timer.run(() => navigator!.popUntil((route) => route.isFirst));
    return 'first';
  }
  try {
    final route = navigator?.widget.onGenerateRoute?.call(RouteSettings(name: name, arguments: given));
    if (route == null) return 'none';
    Timer.run(() => navigator!.push(route));
    return '';
  } catch (error) {
    return '\$error';
  }
}`,
};

const reasonOf = (message) => message.split('Error: ').at(-1);

const escaped = (text) => text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

const namesIn = (routers) => [...new Set(routers.flatMap(({ source }) => [...source.matchAll(NAME)].map(([, , name]) => name)))];

export class AppRoutes {
  #live;
  #app;
  #root;

  constructor(live, app, root) {
    this.#live = live;
    this.#app = app;
    this.#root = root;
  }

  async open(asked, argument) {
    const routers = this.#routers();
    const name = this.#nameOf(asked, routers);
    const given = argument && (await this.#made(argument, routers));
    const push = await this.#live.keep(this.#app, PUSH.source, { from: PUSH.from });
    const answer = await this.#live.evaluate(this.#app, `push(${dart(name)}, ${given ? 'given' : 'null'})`, { scope: { push, ...(given && { given }) } });
    if (answer === 'first') return `\`${name}\` is the first screen and was open already, so this closed what lay over it. \`reopen\` opens it anew.`;
    if (answer === 'none') throw new Refusal(`the app makes no screen for \`${name}\` in \`onGenerateRoute\` or \`routes\`. With a router, open its path, as in \`open /trips/7\`.`);
    if (answer) throw new Refusal(this.note(`open ${name}${argument ? ` ${argument}` : ''}`, [answer]) || `the app could not make that screen: ${answer.split('\n')[0].replace(/\.$/, '')}.`);
    return '';
  }

  lost(errors) {
    const name = errors.map(({ line }) => LOST.exec(line)?.[1]).find(Boolean);
    const near = name && this.#near(name, this.#routers());
    return near && `The app has no route \`${name}\`.${near}`;
  }

  note(step, texts) {
    const [, name, argument] = ROUTE.exec(step) ?? [];
    const [, type] = texts.map((text) => MISSING.exec(text)).find(Boolean) ?? [];
    if (!name || argument || !type) return '';
    return `\`${name}\` seems to need ${/^[aeiou]/i.test(type) ? 'an' : 'a'} \`${type}\` as its argument. Write it behind the name in Dart: \`open ${name} ${this.#sample(type)}\`.`;
  }

  #sample(type) {
    if (SAMPLES[type]) return SAMPLES[type];
    if (type.startsWith('Map<')) return "{'key': value}";
    if (!/^\w+$/.test(type)) return '<argument>';
    const locator = OWNER.test(type) && this.#routers().map(({ source }) => LOCATED.exec(source)?.[1]).find(Boolean);
    return locator ? `${locator}<${type}>()` : `${type}(…)`;
  }

  #sources() {
    const lib = join(this.#root, 'lib');
    const files = existsSync(lib) ? readdirSync(lib, { recursive: true }).filter((file) => file.endsWith('.dart')) : [];
    return files.map((file) => ({ file: file.split(sep).join('/'), source: readText(lib, file) }));
  }

  #routers() {
    return this.#sources().filter(({ file, source }) => ROUTER.test(file) || MAKES_ROUTES.test(source));
  }

  #librariesOf(files) {
    const own = packageName(this.#root);
    const uris = files.map(({ file, source }) => `package:${own}/${posix.join(posix.dirname(file), PART_OF.exec(source)?.[2] ?? posix.basename(file))}`);
    return uris.map((uri) => this.#app.libraries.find((library) => library.uri === uri)?.id).filter(Boolean);
  }

  #nameOf(name, routers) {
    const text = escaped(name);
    const constant = `\\b${escaped(name.split('.').at(-1))}\\s*=\\s*(['"])([^'"]+)\\1`;
    const forms = [`(['"])(${text})\\1`, constant, `()(?<![\\w-])(${text})(?![\\w-])`].map((form) => new RegExp(form));
    const written = forms.flatMap((form) => routers.map(({ source }) => form.exec(source)?.[2])).find(Boolean);
    if (written) return written;
    throw new Refusal(`the app has no route \`${name}\`.${this.#near(name, routers)} What is on the screen opens with \`tap <text>\`.`);
  }

  #near(name, routers) {
    const names = [routers.filter(({ file }) => ROUTER.test(file)), routers].map(namesIn).find(({ length }) => length > 0) ?? [];
    const words = wordsOf(name).trim().split(' ').filter((word) => !COMMON.test(word));
    const likeness = (other) => words.filter((word) => other.toLowerCase().includes(word)).length;
    const near = names.filter(likeness).sort((one, other) => likeness(other) - likeness(one)).slice(0, MOST_NAMES);
    return near.length > 0 ? ` Close to it: ${near.map((other) => `\`${other}\``).join(', ')}.` : '';
  }

  async #made(argument, routers) {
    const makers = this.#librariesOf([...routers].sort((one, other) => TAKES_ARGUMENTS.test(other.source) - TAKES_ARGUMENTS.test(one.source)));
    return this.#run(argument, [...makers, this.#app.library]).catch((error) => this.#madeElsewhere(argument, makers, error));
  }

  async #madeElsewhere(argument, makers, { message }) {
    const sources = this.#sources();
    const declaring = (name) => this.#librariesOf(sources.filter(({ source }) => new RegExp(`\\b(?:class|enum|type)\\s+${name}\\b`).test(source)));
    const names = [...argument.replace(STRING, '').matchAll(NAMES)].map(([name]) => name);
    const others = [...new Set(names.flatMap(declaring))].filter((library) => !makers.includes(library));
    const whole = others.length > 0 && (await this.#run(argument, others).catch(() => undefined));
    if (whole) return whole;
    if (others.length === 0 || argument.includes(HOLDS)) throw new Refusal(`\`${argument}\` can't be made: ${reasonOf(message)}`);
    return this.#madeInParts(argument, makers, declaring);
  }

  async #madeInParts(argument, makers, declaring) {
    const parts = [];
    const hold = (text, id) => `${HOLDS}${parts.push({ text, id }) - 1}${HOLDS}`;
    const written = (text, isMade) => text.replace(HELD, (_, at) => (isMade && parts[at].id ? `part${at}` : written(parts[at].text, isMade)));
    const run = async (text, own = []) => {
      const scope = Object.fromEntries(parts.flatMap(({ id }, at) => (id ? [[`part${at}`, id]] : [])));
      try {
        return await this.#run(written(text, true), [...own, ...makers, this.#app.library], scope);
      } catch (error) {
        throw new Refusal(`\`${written(text)}\` can't be made: ${reasonOf(error.message)}`);
      }
    };
    let rest = argument.replace(STRING, (text) => hold(text)).replace(/\b(?:const|new)\s+/g, '');
    for (let call; (call = INNERMOST.exec(rest)); ) {
      const [text, name] = call;
      const own = name ? declaring(name) : [];
      const id = own.length > 0 ? await run(text, own) : undefined;
      if (id && text === rest.trim()) return id;
      rest = `${rest.slice(0, call.index)}${hold(text, id)}${rest.slice(call.index + text.length)}`;
    }
    return run(rest);
  }

  async #run(text, libraries, scope) {
    let failed;
    for (const library of libraries) {
      try {
        return (await this.#live.run(this.#app, text, { library, scope })).id;
      } catch (error) {
        failed ??= error;
      }
    }
    throw failed;
  }
}

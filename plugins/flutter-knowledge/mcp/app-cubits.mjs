import { ON_STAGE } from './app-screen.mjs';
import { Refusal } from './refusal.mjs';

export const EMIT = /^emit(?:\s+(?:(\w+)\s*:\s*)?(\S.*?)(?:\s+with\s+(\w+\s*=(?![=>]).*))?)?$/is;
const NEXT_FIELD = /,\s*(?=\w+\s*=(?![=>]))/;
const STATE = /^[A-Z]\w*State$/;
const OWNER = /(?:Cubit|Bloc)$/;
const LOADING = /LoadingState$/;
const MOST_CUBITS = 2;
const MOST_STATES = 8;
const COMMON = /^(?:const|get|load|loading|success|failure|initial|empty|state)$/;
const UNKNOWN = /not found|isn't defined|Undefined/;
const HOLDS = new Set(['PlainInstance', 'List', 'Map', 'Set', 'Record']);

const CUBITS = {
  cubits: {
    source: `() {
  ${ON_STAGE}
  final own = <Object>[];
  final shared = <Object>[];
  bool isOpen(dynamic owner) {
    try {
      return owner.isClosed == false && owner.emit is Function && owner.state is Object?;
    } catch (_) {
      return false;
    }
  }
  void visit(Element element, bool isInside) {
    final dynamic scope = element;
    final isProvider = '\${element.runtimeType}'.startsWith('_InheritedProviderScopeElement');
    if (isProvider && scope.hasValue == true && isOpen(scope.value) && ![...own, ...shared].any((one) => identical(one, scope.value))) (isInside ? own : shared).add(scope.value);
    final isNavigator = element is StatefulElement && '\${element.state.runtimeType}' == 'NavigatorState';
    onStage(element).forEach((child) => visit(child, isInside || isNavigator));
  }
  visit(WidgetsBinding.instance.rootElement!, false);
  return [for (final one in own.reversed) ...['own', one, (one as dynamic).state], for (final one in shared.reversed) ...['shared', one, (one as dynamic).state]];
}`,
  },
};

const SHOW = `(dynamic cubit, dynamic state, bool isChanged) {
  void renew(Element element) {
    element.markNeedsBuild();
    try {
      element.debugVisitOnstageChildren(renew);
    } catch (_) {
      element.visitChildren(renew);
    }
  }
  try {
    final isSame = cubit.state == state;
    if (isSame && !isChanged) return 'same';
    cubit.emit(state);
    Timer.run(() {
      if (isSame) renew(WidgetsBinding.instance.rootElement!);
    });
    return '';
  } catch (error) {
    return '\$error';
  }
}`;

function inCode(names) {
  const more = names.length - MOST_STATES;
  return `${names.slice(0, MOST_STATES).map((name) => `\`${name}\``).join(', ')}${more > 0 ? ` and ${more} more` : ''}`;
}

const wordsIn = (name) => name.split(/\s+|(?=[A-Z])/).map((word) => word.toLowerCase()).filter((word) => word && !COMMON.test(word));

const nameIn = (state) => /[A-Z]\w*/.exec(state)?.[0];

function signatureOf(name, code) {
  const [, body = ''] = new RegExp(`class ${name}\\b[^{]*\\{([\\s\\S]*?)\\n\\}`).exec(code) ?? [];
  const [, given = ''] = new RegExp(`\\b${name}\\(([^)]*)\\)`).exec(body) ?? [];
  const typeOf = (field) => new RegExp(`final\\s+([^;=]+?)\\s+${field};`).exec(body)?.[1];
  const typed = given.replace(/\b(?:this|super)\.(\w+)/g, (_, field) => [typeOf(field), field].filter(Boolean).join(' '));
  return `${name}(${typed.replace(/\s+/g, ' ').replace(/([[{]) /g, '$1').replace(/,? ?([\]}])/g, '$1').replace(/^ |,? $/g, '')})`;
}

const reasonOf = ({ message }) => message.split('Error: ').at(-1).split(/\n| Receiver: /)[0].replace(/\.?$/, '.');

export class AppCubits {
  #live;
  #app;
  #last;

  constructor(live, app) {
    this.#live = live;
    this.#app = app;
  }

  async emit(name, state, fields) {
    const all = await this.#onScreen();
    if (all.length === 0) throw new Refusal('no `Cubit` or `Bloc` of a provider is on the screen, and only their states can be shown this way.');
    const cubits = all.filter((cubit) => !name || cubit.name === name);
    if (cubits.length === 0) throw new Refusal(`no \`${name}\` is on the screen. ${await this.#listed(all)}`);
    if (!state) throw new Refusal(`write the state behind it in Dart, as in \`emit GetTripsLoadingState()\`. ${await this.#listed(cubits)}`);
    let failed;
    let isMade = false;
    for (const { id, name: owner, libraries } of cubits) {
      const made = await this.#made(state, libraries).catch((error) => {
        failed ??= reasonOf(error);
      });
      if (!made) continue;
      isMade = true;
      if (fields) await this.#set(owner, fields, { library: libraries[0], scope: { cubit: id } });
      const show = await this.#live.keep(this.#app, SHOW);
      const answer = await this.#live.evaluate(this.#app, `show(cubit, state, ${Boolean(fields)})`, { scope: { show, cubit: id, state: made.id } });
      if (answer === 'same') return `\`${owner}\` was in that state already, so this changed nothing.`;
      this.#last = { id, name: owner, state };
      if (!answer) return '';
      failed = reasonOf({ message: answer });
    }
    const known = isMade ? undefined : await this.#signatureOf(state, cubits);
    if (known) throw new Refusal(`\`${state}\` does not compile: ${failed} It is made with \`${known}\`.`);
    throw new Refusal(`\`${state}\` is no state that a cubit on the screen takes: ${failed} ${await this.#listed(cubits)}`);
  }

  async unseen() {
    const { id, name, state } = this.#last;
    const { fields = [] } = await this.#live.object(this.#app, id);
    const held = fields.filter(({ decl, value }) => !decl.final && !decl.static && !decl.name.startsWith('_') && HOLDS.has(value?.kind)).map(({ decl }) => decl.name);
    if (held.length === 0) return `The screen stayed the same after \`emit ${state}\`.`;
    const words = wordsIn(state.split('(')[0]);
    const data = held.find((field) => words.some((word) => field.toLowerCase().includes(word))) ?? held[0];
    return `The screen stayed the same after \`emit ${state}\`, so it may go by what \`${name}\` holds: ${inCode(held)}. Set that first, as in \`emit ${state} with ${data} = null\`.`;
  }

  async hint() {
    const listed = await this.#listed(await this.#onScreen(), ({ states }) => states.some((state) => LOADING.test(state.split('(')[0])));
    return listed && ` \`emit <state>\` shows a state without a request. ${listed}`;
  }

  async #made(state, libraries) {
    const errors = [];
    for (const library of libraries) {
      const made = await this.#live.run(this.#app, state, { library }).catch((error) => {
        errors.push(error);
      });
      if (made) return made;
    }
    const lacks = ({ message }) => (!UNKNOWN.test(message) ? 0 : message.includes(`'${nameIn(state)}'`) ? 2 : 1);
    throw errors.sort((one, other) => lacks(one) - lacks(other))[0];
  }

  async #set(owner, fields, place) {
    const changes = fields.split(NEXT_FIELD).map((field) => `cubit.${field.trim()}`);
    await this.#live.run(this.#app, `[${changes.join(', ')}]`, place).catch((error) => {
      throw new Refusal(`\`${fields}\` can't be set on \`${owner}\`: ${reasonOf(error)}`);
    });
  }

  async #onScreen() {
    const { elements = [] } = await this.#live.given(this.#app, CUBITS, 'cubits()');
    return elements.flatMap((one, index) => {
      if (index % 3 > 0) return [];
      const [cubit, state] = elements.slice(index + 1);
      return [{ id: cubit.id, isOwn: one.valueAsString === 'own', name: cubit.class.name, libraries: [...new Set([cubit, state].map((part) => part.class.library.id))] }];
    });
  }

  async #signatureOf(state, cubits) {
    const known = await Promise.all(cubits.map((cubit) => this.#statesOf(cubit)));
    return known.flatMap(({ states }) => states).find((one) => one.startsWith(`${nameIn(state)}(`));
  }

  async #statesOf({ name, libraries }) {
    const read = (ids) => Promise.all([...new Set(ids)].map((id) => this.#live.object(this.#app, id)));
    const classes = (await read(libraries)).flatMap((library) => library.classes);
    const bases = [name, ...classes.map((one) => one.name)].filter((one) => OWNER.test(one)).map((one) => one.replace(OWNER, 'State'));
    const states = classes.filter((one) => STATE.test(one.name) && !bases.includes(one.name));
    const code = (await read(states.map(({ location }) => location.script.id))).map(({ source }) => source).join('\n');
    return { name, states: states.map((one) => signatureOf(one.name, code)).sort() };
  }

  async #listed(cubits, isWanted = ({ states }) => states.length > 0) {
    const near = cubits.some(({ isOwn }) => isOwn) ? cubits.filter(({ isOwn }) => isOwn) : cubits;
    const known = await Promise.all(near.map((cubit) => this.#statesOf(cubit)));
    return known.filter(isWanted).slice(0, MOST_CUBITS).map(({ name, states }) => `\`${name}\` has ${inCode(states)}.`).join(' ');
  }
}

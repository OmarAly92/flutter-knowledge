(() => {
  const { boards, name, props } = BOARD;
  const HOLE = /\{\{([\s\S]+?)\}\}/;
  const ONE_HOLE = /^\s*\{\{((?:(?!\}\})[\s\S])+)\}\}\s*$/;
  const NOT_PASSED = /^(?:name|component|style|hint-size|data-dc)$/;
  const PLACING = /^(?:position|left|right|top|bottom|inset|width|height|z-index|transform)$/;
  const WORDED = /^(?:aria-|data-)|^(?:contenteditable|draggable|spellcheck)$/;
  const SWITCH = /^(?:allowfullscreen|async|autofocus|autoplay|checked|controls|default|defer|disabled|formnovalidate|hidden|inert|itemscope|loop|multiple|muted|nomodule|novalidate|open|playsinline|readonly|required|reversed|selected)$/;
  const WORDS_ONLY = /^(?:option|script|style|textarea|title)$/;
  const instances = new Map();
  const templates = new Map();
  const extras = new Map();
  const stale = new Set();
  const failures = (window.boardFailures = new Set());
  let waiting = [];
  let reached = new Map();
  let refs = [];
  let isPlanned = false;
  let shown = [];

  class DCLogic {
    constructor(given) {
      this.props = given ?? {};
      this.state = {};
    }

    setState(next, then) {
      this.state = { ...this.state, ...(typeof next === 'function' ? next(this.state) : next) };
      this.forceUpdate(then);
    }

    forceUpdate(then) {
      if (then) waiting.push(then);
      stale.add(this);
      if (!isPlanned) queueMicrotask(() => attempt(name, draw));
      isPlanned = true;
    }

    componentDidMount() {}

    componentDidUpdate() {}

    componentWillUnmount() {}

    renderVals() {
      return {};
    }
  }

  const attempt = (what, act) => {
    try {
      return act();
    } catch (error) {
      failures.add(`${what}: ${error?.message ?? error}`);
      return undefined;
    }
  };
  const quietly = (act) => {
    try {
      act();
    } catch (error) {
      console.error(error);
    }
  };
  const camel = (word) => word.replace(/-([a-z])/g, (_, letter) => letter.toUpperCase());
  const kebab = (word) => (word.startsWith('--') ? word : word.replace(/[A-Z]/g, (letter) => `-${letter.toLowerCase()}`));
  const isNothing = (value) => value === null || value === undefined;
  const ONLY_ITS_OWN = { has: () => true, get: (scope, word) => (word === Symbol.unscopables ? undefined : scope[word]) };
  const valueOf = (expression, scope) => {
    try {
      return new Function('scope', `with (scope) { return (${expression}); }`)(new Proxy(scope, ONLY_ITS_OWN));
    } catch {
      return undefined;
    }
  };
  const given = (text, scope) => {
    const [, expression] = ONE_HOLE.exec(text) ?? [];
    return expression === undefined ? text.split(HOLE).map((part, at) => (at % 2 ? valueOf(part, scope) ?? '' : part)).join('') : valueOf(expression, scope);
  };
  const parsed = (html) => {
    const template = document.createElement('template');
    template.innerHTML = html;
    return template.content;
  };
  const inside = (node) => [...(node.localName === 'template' ? node.content ?? node : node).childNodes];
  const styleText = (value) => {
    if (isNothing(value) || typeof value !== 'object') return `${value ?? ''}`.replace(/\s*!\s*important/g, '').replace(/(^|;)(\s*)([a-z]+[A-Z][A-Za-z]*)(?=\s*:)/g, (_, before, space, word) => before + space + kebab(word));
    return Object.entries(value).filter(([, one]) => !isNothing(one) && typeof one !== 'boolean').map(([word, one]) => `${kebab(word)}:${typeof one === 'number' && !word.startsWith('--') && !CSS.supports(kebab(word), `${one}`) ? `${one}px` : one}`).join(';');
  };
  const classFor = (pseudo, css) => {
    const key = `${pseudo}|${css}`;
    if (!extras.has(key)) {
      extras.set(key, `scp${extras.size}`);
      const sheet = document.createElement('style');
      const isMade = /^(?:before|after)$/.test(pseudo);
      sheet.textContent = `.${extras.get(key)}${isMade ? '::' : ':'}${pseudo}{${isMade ? css : css.split(';').filter((rule) => rule.trim()).map((rule) => `${rule.replace(/!\s*important/, '')}!important`).join(';')}}`;
      document.head.append(sheet);
    }
    return extras.get(key);
  };

  function templateOf(board) {
    if (!templates.has(board)) {
      const { template, head } = boards[board];
      templates.set(board, inside(parsed(template)));
      for (const node of inside(parsed(head))) {
        if (node.localName === 'script') {
          const script = document.createElement('script');
          for (const { name: attribute, value } of node.attributes) script.setAttribute(attribute, value);
          script.textContent = node.textContent;
          document.head.append(script);
        } else document.head.append(node);
      }
    }
    return templates.get(board);
  }

  function instanceOf(board, passed) {
    const { script } = boards[board];
    const Component = script && attempt(board, () => {
      const Own = new Function('DCLogic', 'StreamableLogic', 'React', `${script}\nreturn typeof Component === 'undefined' ? undefined : Component;`)(DCLogic, DCLogic);
      if (typeof Own !== 'function') throw new Error('it has no class Component');
      return Own;
    });
    return (Component && attempt(board, () => new Component(passed))) ?? new DCLogic(passed);
  }

  function component(board, passed, key, trail, { style = '', size = '' } = {}) {
    const host = { key, tag: 'div', attributes: { class: 'sc-host', 'data-sc-name': board, ...(style ? { style } : {}) }, kids: [] };
    if (!boards[board] || trail.includes(board)) {
      failures.add(boards[board] ? `${board} holds itself` : `${board}.dc.html is not here, so its place is empty`);
      const [width, height = 'auto'] = (size || '100%,60px').split(',');
      return { ...host, kids: [{ key: `${key}/none`, tag: 'div', attributes: { style: `width:${width};height:${height}` }, kids: [] }] };
    }
    const place = `${key}:${board}`;
    if (!instances.has(place)) instances.set(place, instanceOf(board, passed));
    const instance = instances.get(place);
    const before = instance.props;
    instance.props = passed;
    const values = attempt(`${board}.renderVals()`, () => instance.renderVals());
    host.kids = rendered(templateOf(board), { ...passed, ...values }, place, [...trail, board]);
    reached.set(place, { instance, before });
    return host;
  }

  function written(text, scope, key, isPlain) {
    if (!text.includes('{{')) return text.trim() || text.includes(' ') ? [{ key, text }] : [];
    if (isPlain) return [{ key, text: `${given(text, scope) ?? ''}` }];
    return text.split(HOLE).flatMap((part, at) => {
      const here = `${key}.${at}`;
      if (at % 2 === 0) return part ? [{ key: here, text: part }] : [];
      const value = valueOf(part, scope);
      if (Array.isArray(value)) return value.map((one, index) => (one?.key ? { ...one, key: `${here}.${index}${one.key}` } : { key: `${here}.${index}`, text: `${one ?? ''}` }));
      return isNothing(value) || typeof value === 'boolean' ? [] : [{ key: here, tag: 'span', attributes: { class: 'sc-interp' }, kids: [{ key: `${here}t`, text: `${value}` }] }];
    });
  }

  function rendered(nodes, scope, key, trail, isPlain = false) {
    return nodes.flatMap((node, index) => {
      const here = `${key}/${index}`;
      if (node.nodeType === 3) return written(node.data, scope, here, isPlain);
      if (node.nodeType !== 1) return [];
      const attribute = (word) => node.getAttribute(word) ?? '';
      const kind = node.localName === 'template' ? node.dataset.dc : '';
      if (kind === 'if') return given(attribute('value'), scope) ? rendered(inside(node), scope, here, trail) : [];
      if (kind === 'for') {
        const list = given(attribute('list'), scope);
        return (Array.isArray(list) ? list : []).flatMap((item, at) => rendered(inside(node), { ...scope, [attribute('as') || 'item']: item, $index: at }, `${here}.${at}`, trail));
      }
      if (kind === 'import') {
        const passed = Object.fromEntries([...node.attributes].filter(({ name: word }) => !NOT_PASSED.test(word)).map(({ name: word, value }) => [camel(word), given(value, scope)]));
        const kids = rendered(inside(node), scope, `${here}c`, trail);
        const { dcProps, ...own } = { ...passed, ...(kids.length ? { children: kids } : {}) };
        const style = styleText(given(attribute('style'), scope)).split(';').filter((rule) => PLACING.test(rule.split(':')[0].trim())).join(';');
        return [component(`${given(attribute('name') || attribute('component'), scope)}`, { ...own, ...dcProps }, here, trail, { style, size: attribute('hint-size') })];
      }
      return [element(node, scope, here, trail)];
    });
  }

  function element(node, scope, key, trail) {
    const attributes = {};
    const heard = {};
    const classes = [];
    let ref;
    for (const { name: word, value } of node.attributes) {
      if (word.startsWith('style-')) classes.push(classFor(word.slice(6), value));
      if (!value.includes('{{')) {
        if (word === 'style' && /[a-z][A-Z]|!/.test(value)) attributes.style = styleText(value);
        continue;
      }
      const now = given(value, scope);
      if (word === 'ref') ref = now;
      else if (word.startsWith('on')) heard[word === 'ondoubleclick' ? 'dblclick' : word.slice(2)] = now;
      else if (word === 'style') attributes.style = styleText(now);
      else if (isNothing(now)) attributes[word] = undefined;
      else if (WORDED.test(word)) attributes[word] = `${now}`;
      else if (SWITCH.test(word)) attributes[word] = now ? '' : undefined;
      else attributes[word] = typeof now === 'boolean' ? undefined : `${now}`;
    }
    if (classes.length) attributes.class = [attributes.class ?? node.getAttribute('class') ?? '', ...classes].join(' ').trim();
    if (node.localName === 'template') return { key, node, attributes, heard, ref, kids: [] };
    return { key, node, attributes, heard, ref, kids: rendered(inside(node), scope, key, trail, WORDS_ONLY.test(node.localName)) };
  }

  function dress(made, attributes, before) {
    for (const [word, value] of Object.entries(attributes)) {
      if (value === before[word] && word in before) continue;
      if (value === undefined) made.removeAttribute(word);
      else made.setAttribute(word, value);
      if (word === 'value' && 'value' in made) made.value = value ?? '';
      if (word === 'checked') made.checked = value !== undefined;
    }
    for (const word of Object.keys(before)) if (!(word in attributes)) made.removeAttribute(word);
  }

  function hear(made, heard) {
    made.heard ??= {};
    for (const [type, act] of Object.entries(heard)) {
      for (const event of type === 'change' && /^(?:input|textarea)$/.test(made.localName) ? ['input', 'change'] : [type]) {
        if (!(event in made.heard)) made.addEventListener(event, (happened) => made.heard[event]?.(happened));
        made.heard[event] = typeof act === 'function' ? act : undefined;
      }
    }
  }

  function put(parent, kids, before) {
    const old = new Map(before.map((kid) => [kid.key, kid]));
    let last = null;
    for (const kid of kids) {
      const was = old.get(kid.key);
      old.delete(kid.key);
      kid.made = was?.made ?? (kid.text === undefined ? kid.node?.cloneNode(false) ?? document.createElement(kid.tag) : document.createTextNode(kid.text));
      if (kid.text !== undefined) {
        if (was && was.text !== kid.text) kid.made.data = kid.text;
      } else {
        dress(kid.made, kid.attributes, was?.attributes ?? {});
        hear(kid.made, kid.heard ?? {});
        put(kid.made, kid.kids, was?.kids ?? []);
        if (kid.made.localName === 'select' && kid.attributes.value !== undefined) kid.made.value = kid.attributes.value;
        if (kid.ref && !was) refs.push([kid.ref, kid.made]);
      }
      if (!was) parent.insertBefore(kid.made, last ? last.nextSibling : parent.firstChild);
      last = kid.made;
    }
    for (const { made } of old.values()) made.remove();
  }

  function draw() {
    isPlanned = false;
    if (window.boardIsRead) return;
    const changed = [...instances].filter(([, instance]) => stale.has(instance)).map(([place]) => place);
    const then = waiting;
    stale.clear();
    [waiting, reached, refs] = [[], new Map(), []];
    const known = new Set(instances.keys());
    const next = [component(name, props, '', [])];
    put(document.getElementById('dc-root'), next, shown);
    shown = next;
    for (const place of known) {
      if (reached.has(place)) continue;
      quietly(() => instances.get(place).componentWillUnmount());
      instances.delete(place);
    }
    for (const [ref, made] of refs) typeof ref === 'function' ? quietly(() => ref(made)) : (ref.current = made);
    for (const [place, { instance, before }] of reached) {
      if (!known.has(place)) quietly(() => instance.componentDidMount());
      else if (changed.some((one) => place.startsWith(one))) quietly(() => instance.componentDidUpdate(before));
    }
    then.forEach((act) => quietly(act));
  }

  attempt(name, draw);
})();

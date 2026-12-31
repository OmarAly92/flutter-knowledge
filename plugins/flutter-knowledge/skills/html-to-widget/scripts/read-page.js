async function readPage(page, run, blank) {
  const { document } = page;
  const splash = await readied(page, run);
  const round = (value) => Math.round(value * 10) / 10;
  const styleOf = (element, pseudo) => page.getComputedStyle(element, pseudo);
  const pen = Object.assign(document.createElement('canvas'), { width: 1, height: 1 }).getContext('2d', { willReadFrequently: true });
  const painted = (color) => {
    if (!color || !page.CSS.supports('color', color)) return [];
    const [, alpha = '1'] = /\/\s*([\d.]+)\)$/.exec(color) ?? [];
    pen.clearRect(0, 0, 1, 1);
    pen.fillStyle = color.replace(/\s*\/\s*[\d.]+\)$/, ')');
    pen.fillRect(0, 0, 1, 1);
    return [undefined, ...[...pen.getImageData(0, 0, 1, 1).data].slice(0, 3), alpha];
  };
  const hex = (color) => {
    const [, red, green, blue, alpha = '1'] = /rgba?\((\d+), (\d+), (\d+)(?:, ([\d.]+))?/.exec(color) ?? painted(color);
    return red === undefined ? '' : '#' + [red, green, blue, Math.round(alpha * 255)].map((part) => Number(part).toString(16).padStart(2, '0')).join('');
  };
  const short = (color) => hex(color).replace(/ff$/, '');
  const clean = (text) => text.replace(/\s+/g, ' ');

  const PAINTS = { fill: '#000000', stroke: 'none', 'stroke-width': '1', 'stroke-linecap': 'butt', 'stroke-linejoin': 'miter', 'stroke-dasharray': 'none', 'fill-rule': 'nonzero', 'clip-rule': 'nonzero' };
  const OWN = { opacity: '1', 'fill-opacity': '1', 'stroke-opacity': '1', 'stop-color': '#000000', 'stop-opacity': '1' };
  const WRITING = { 'font-family': '', 'font-size': '', 'font-weight': '400', 'text-anchor': 'start', 'dominant-baseline': 'auto', 'letter-spacing': 'normal' };
  const paint = (value) => {
    if (/^rgba\(\d+, \d+, \d+, 0\)$/.test(value)) return 'none';
    return hex(value).slice(0, 7) || value.replace(/^([\d.]+)px$/, '$1').replace(/url\("#([^"]+)"\)/, 'url(#$1)');
  };
  const icons = [];
  const drawn = (svg) => {
    for (const use of svg.querySelectorAll('use')) {
      const target = document.querySelector(use.getAttribute('href') || use.getAttribute('xlink:href') || 'none');
      if (!target) continue;
      const symbol = target.tagName === 'symbol';
      const from = symbol && target.viewBox.baseVal;
      if (from?.width && !svg.getAttribute('viewBox')) svg.setAttribute('viewBox', target.getAttribute('viewBox'));
      const [wide, high] = ['width', 'height'].map((side) => use[side].baseVal.value || svg.viewBox.baseVal[side]);
      const scale = from?.width && wide ? Math.min(wide / from.width, high / from.height) : 1;
      const at = [[use.x, wide, 'x', 'width'], [use.y, high, 'y', 'height']].map(([start, space, edge, side]) => start.baseVal.value + (from?.width ? (space - from[side] * scale) / 2 - from[edge] * scale : 0));
      const group = document.createElementNS('http://www.w3.org/2000/svg', 'g');
      for (const { name, value } of [...use.attributes]) if (!/^(id|x|y|width|height|href|xlink:href)$/.test(name)) group.setAttribute(name, value);
      const move = [at.some((value) => Math.abs(value) > 0.01) && `translate(${at.map(round).join(' ')})`, Math.abs(scale - 1) > 0.001 && `scale(${Number(scale.toFixed(4))})`].filter(Boolean);
      if (move.length > 0) group.setAttribute('transform', [use.getAttribute('transform'), ...move].filter(Boolean).join(' '));
      group.append(...(symbol ? [...target.children] : [target]).map((child) => child.cloneNode(true)));
      use.replaceWith(group);
    }
  };
  const MOST_DASHES = 2000;
  const LEAST = 0.05;
  const strokesOf = (shape, from, to) => {
    const at = (part) => shape.getPointAtLength(from + (to - from) * part);
    const [first, last] = [at(0), at(1)];
    const bent = [0.25, 0.5, 0.75].some((part) => Math.hypot(at(part).x - first.x - (last.x - first.x) * part, at(part).y - first.y - (last.y - first.y) * part) > 0.02);
    if (!bent) return [[first, last]];
    if (to - from < LEAST) return [[first], [last]];
    const middle = (from + to) / 2;
    const [before, after] = [strokesOf(shape, from, middle), strokesOf(shape, middle, to)];
    return [...before.slice(0, -1), [...before.at(-1), ...after[0].slice(1)], ...after.slice(1)];
  };
  const dashesOf = (shape, style) => {
    const length = shape.getTotalLength();
    const scale = shape.pathLength.baseVal > 0 ? length / shape.pathLength.baseVal : 1;
    const once = style.strokeDasharray.split(/[\s,]+/).map((part) => parseFloat(part) * scale);
    const pattern = once.length % 2 ? [...once, ...once] : once;
    const period = pattern.reduce((sum, part) => sum + part, 0);
    const offset = (parseFloat(style.strokeDashoffset) * scale) % period;
    if (!(period > 0) || style.strokeDasharray.includes('%') || length / period > MOST_DASHES || (offset === 0 && pattern[0] >= length)) return '';
    const parts = [];
    for (let at = -offset - period; at < length; at += period) {
      let start = at;
      pattern.forEach((part, index) => {
        const [from, to] = [Math.max(start, 0), Math.min(start + Math.max(part, 0.01), length)];
        if (index % 2 === 0 && to > from) parts.push(...strokesOf(shape, from, to).filter((line) => line.length > 1).map((line) => `M${line.map(({ x, y }) => `${Number(x.toFixed(2))} ${Number(y.toFixed(2))}`).join('L')}`));
        start += part;
      });
    }
    return parts.join('');
  };
  const cutIntoDashes = (shape, copy, style, filled) => {
    const dashes = dashesOf(shape, style);
    if (!dashes) return false;
    const path = document.createElementNS('http://www.w3.org/2000/svg', 'path');
    for (const { name, value } of [...copy.attributes]) if (/^(stroke|opacity|transform)/.test(name)) path.setAttribute(name, value);
    path.setAttribute('d', dashes);
    path.setAttribute('fill', 'none');
    path.setAttribute('stroke-dasharray', 'none');
    copy.after(path);
    copy.setAttribute('stroke', 'none');
    if (!filled) copy.remove();
    return true;
  };
  const icon = (svg) => {
    drawn(svg);
    const copy = svg.cloneNode(true);
    const colors = new Set();
    const dashed = [];
    const walk = (from, to, above) => {
      const style = styleOf(from);
      const here = {};
      for (const name of ['class', 'style', 'role', 'focusable', 'tabindex']) to.removeAttribute(name);
      for (const { name } of [...to.attributes]) if (/^(aria-|data-|on)/.test(name)) to.removeAttribute(name);
      for (const [name, usual] of Object.entries(PAINTS)) {
        here[name] = paint(style.getPropertyValue(name)) || usual;
        if (here[name] !== above[name]) to.setAttribute(name, here[name]);
        else to.removeAttribute(name);
      }
      for (const [name, usual] of Object.entries(OWN)) {
        const value = paint(style.getPropertyValue(name)) || usual;
        if (value !== usual) to.setAttribute(name, value);
        else to.removeAttribute(name);
      }
      if (/^(text|tspan)$/i.test(from.tagName)) {
        for (const [name, usual] of Object.entries(WRITING)) {
          const value = style.getPropertyValue(name).split(',')[0].replace(/"/g, '').replace(/^([\d.-]+)px$/, '$1');
          if (value !== usual) to.setAttribute(name, value);
        }
      }
      if (from instanceof SVGGeometryElement && here.stroke !== 'none' && here['stroke-dasharray'] !== 'none') dashed.push([from, to, style, here.fill !== 'none']);
      if (/^(path|circle|rect|line|polyline|polygon|ellipse|text)$/i.test(from.tagName)) for (const name of ['fill', 'stroke']) if (here[name] !== 'none') colors.add(here[name]);
      [...from.children].forEach((child, index) => walk(child, to.children[index], here));
    };
    walk(svg, copy, PAINTS);
    if (dashed.map((shape) => cutIntoDashes(...shape)).every(Boolean)) {
      for (const element of [copy, ...copy.querySelectorAll('*')]) for (const name of ['stroke-dasharray', 'stroke-dashoffset']) element.removeAttribute(name);
    }
    const { width, height } = svg.getBoundingClientRect();
    if (!copy.getAttribute('viewBox')) copy.setAttribute('viewBox', `0 0 ${round(width)} ${round(height)}`);
    copy.setAttribute('width', round(width));
    copy.setAttribute('height', round(height));
    copy.setAttribute('xmlns', 'http://www.w3.org/2000/svg');
    copy.querySelectorAll('title, desc').forEach((element) => element.remove());
    const name = svg.getAttribute('aria-label') || svg.querySelector('title')?.textContent || svg.id || svg.closest('a, button, [role=button]')?.getAttribute('aria-label') || '';
    const code = copy.outerHTML.replace(/\s*\n\s*/g, '').replace(/><\/(path|circle|rect|line|polyline|polygon|ellipse|stop)>/g, '/>');
    icons.push({ code, name, width: round(width), color: colors.size === 1 ? [...colors][0] : '' });
    return icons.length - 1;
  };

  const inline = (element) => [...element.childNodes].every((child) => child.nodeType !== 1 || child.tagName === 'BR' || (styleOf(child).display === 'inline' && !/^(svg|img|input)$/i.test(child.tagName) && inline(child)));
  const face = (style) => ({
    family: style.fontFamily.split(',')[0].replace(/["']/g, '').trim(),
    size: round(parseFloat(style.fontSize)), weight: Number(style.fontWeight), color: short(style.color),
    ...(style.letterSpacing !== 'normal' && parseFloat(style.letterSpacing) !== 0 && { spacing: Math.round(parseFloat(style.letterSpacing) * 100) / 100 }),
    ...(style.lineHeight !== 'normal' && { height: round(parseFloat(style.lineHeight)) }),
    ...(style.textTransform !== 'none' && { transform: style.textTransform }),
    ...(style.fontStyle !== 'normal' && { italic: true }),
    ...(style.textDecorationLine !== 'none' && { decoration: style.textDecorationLine }),
  });
  const runsOf = (element, found = []) => {
    for (const child of element.childNodes) {
      if (child.nodeType === 3 && child.data.trim()) found.push({ text: clean(child.data), ...face(styleOf(element)) });
      else if (child.nodeType === 3 && child.data && found.length > 0) found.at(-1).text += ' ';
      else if (child.tagName === 'BR' && found.length > 0) found.at(-1).text = `${found.at(-1).text.trimEnd()}\n`;
      else if (child.nodeType === 1) runsOf(child, found);
    }
    return found;
  };
  const normal = new Map();
  const ownHeight = (style) => {
    const key = `${style.fontStyle} ${style.fontWeight} ${style.fontSize} ${style.fontFamily}`;
    if (!normal.has(key)) {
      const probe = document.createElement('div');
      probe.textContent = 'Hx';
      probe.style.cssText = `all: initial; position: absolute; visibility: hidden; white-space: nowrap; font: ${key}`;
      document.body.append(probe);
      normal.set(key, probe.getBoundingClientRect().height);
      probe.remove();
    }
    return normal.get(key);
  };
  const linesOf = (nodes) => {
    const rects = nodes.flatMap((node) => {
      const range = document.createRange();
      range.selectNodeContents(node);
      return [...range.getClientRects()].filter(({ width, height }) => width > 0 && height > 0);
    });
    const middles = rects.map(({ top, bottom }) => (top + bottom) / 2).sort((one, two) => one - two);
    return middles.filter((middle, index) => index === 0 || middle > middles[index - 1] + 3);
  };
  const lineOf = (style, { size, weight, height }) => height ?? ownHeight({ fontStyle: style.fontStyle, fontFamily: style.fontFamily, fontSize: `${size}px`, fontWeight: weight });
  const note = (element, node) => {
    if (node.tag === 'svg' && node.w > 0 && node.h > 0) node.icon = icon(element);
    const label = element.getAttribute('aria-label') || element.getAttribute('alt');
    if (label) node.label = label;
    if (/^(input|textarea|select)$/.test(node.tag)) {
      node.hint = { ...face(styleOf(element)), color: short(styleOf(element, '::placeholder').color) };
      return;
    }
    if (node.tag === 'svg' || !element.textContent.trim()) return;
    const style = styleOf(element);
    const whole = inline(element);
    const texts = [...element.childNodes].filter((child) => child.nodeType === 3 && child.data.trim());
    if (!whole && texts.length === 0) return;
    node.runs = whole ? runsOf(element) : texts.map((text) => ({ text: clean(text.data).trim(), ...face(style) }));
    node.runs[0].text = node.runs[0].text.trimStart();
    node.runs.at(-1).text = node.runs.at(-1).text.trimEnd();
    if (!whole) node.textAt = [...element.children].filter((child) => child.compareDocumentPosition(texts[0]) & 4).length;
    const middles = linesOf(whole ? [element] : texts);
    node.lines = middles.length;
    const heights = node.runs.map((run) => lineOf(style, run));
    const pitch = middles.length > 1 ? (middles.at(-1) - middles[0]) / (middles.length - 1) : lineOf(style, face(style));
    if (pitch - (middles.length > 1 ? Math.min(...heights) : Math.max(...heights)) > 0.9) node.pitch = round(pitch);
  };
  const tree = page.layoutTree('body', { note, maxText: 400 });

  const loaded = new Set([...document.fonts].filter(({ status }) => status === 'loaded').map(({ family }) => family.replace(/["']/g, '').toLowerCase()));
  const empty = new page.FontFace('fk blank', `url(data:font/ttf;base64,${blank})`);
  document.fonts.add(await empty.load());
  const canvas = document.createElement('canvas');
  canvas.width = canvas.height = 400;
  const ink = canvas.getContext('2d', { willReadFrequently: true });
  const symbols = new Map();
  const metrics = {};
  const symbolsIn = (text, style, element) => {
    const family = style.fontFamily.split(',')[0].replace(/["']/g, '').trim();
    if (!loaded.has(family.toLowerCase())) return;
    for (const [char] of text.matchAll(/[\u2010-\u2bff]/gu)) {
      ink.font = `${style.fontWeight} 100px "${family}", "fk blank"`;
      if (Math.abs(ink.measureText(char).width - 300) > 0.01) continue;
      const key = `${char} ${style.fontWeight}`;
      const size = parseFloat(style.fontSize);
      const known = symbols.get(key);
      if (known) {
        known.times += 1;
        continue;
      }
      const font = (pixels) => `${style.fontStyle} ${style.fontWeight} ${pixels}px ${style.fontFamily}`;
      ink.font = font(size);
      const advance = ink.measureText(char).width / size;
      ink.font = font(1000);
      const box = ink.measureText(char);
      const shift = (advance - box.width / 1000) / 2;
      ink.font = font(240);
      ink.clearRect(0, 0, 400, 400);
      ink.fillText(char, 80, 300);
      const { data } = ink.getImageData(0, 0, 400, 400);
      let area = 0;
      let colored = false;
      for (let at = 0; at < data.length; at += 4) {
        area += data[at + 3] / 255;
        colored ||= data[at + 3] > 200 && Math.max(data[at], data[at + 1], data[at + 2]) > 60;
      }
      symbols.set(key, { char, weight: Number(style.fontWeight), times: 1, colored, near: clean(element.textContent).trim().slice(0, 40), advance,
        box: [shift - box.actualBoundingBoxLeft / 1000, -box.actualBoundingBoxDescent / 1000, shift + box.actualBoundingBoxRight / 1000, box.actualBoundingBoxAscent / 1000], ink: area / 240 ** 2 });
      ink.font = `400 1000px "${family}"`;
      const own = ink.measureText('H');
      Object.assign(metrics, { family, ascent: own.fontBoundingBoxAscent / 1000, descent: own.fontBoundingBoxDescent / 1000 });
    }
  };

  const heightOf = (text, style, size) => {
    const probe = document.createElement('div');
    probe.textContent = text;
    probe.style.cssText = `all: initial; position: absolute; visibility: hidden; white-space: nowrap; font: ${style.fontStyle} ${style.fontWeight} ${size}px ${style.fontFamily}`;
    document.body.append(probe);
    const { height } = probe.getBoundingClientRect();
    probe.remove();
    return height;
  };
  const lower = new Set();
  const taller = new Set();
  const texts = [];
  const nodes = [];
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) nodes.push(walker.currentNode);
  const clear = new Map();
  const isClear = (element) => {
    if (!element) return false;
    if (!clear.has(element)) clear.set(element, Number(styleOf(element).opacity) === 0 || isClear(element.parentElement));
    return clear.get(element);
  };
  const { right: wide, bottom: high } = document.body.getBoundingClientRect();
  const coversAll = ({ left, top, right, bottom }) => left <= 1 && top <= 1 && right >= Math.min(page.innerWidth, wide) - 1 && bottom >= Math.min(page.innerHeight, high) - 1;
  const opacityOf = (element) => (element ? Number(styleOf(element).opacity) * opacityOf(element.parentElement) : 1);
  const dims = (element) => {
    const color = hex(styleOf(element).backgroundColor);
    const share = color ? (parseInt(color.slice(7), 16) / 255) * opacityOf(element) : 0;
    return share > 0.1 && share < 0.95;
  };
  const barriers = [...document.body.querySelectorAll('*')].filter((element) => coversAll(element.getBoundingClientRect()) && dims(element));
  const touches = document.createElement('style');
  touches.textContent = '* { pointer-events: auto !important; }';
  if (barriers.length > 0) document.head.append(touches);
  const isBehind = (element, { left, top, width, height }) => {
    if (barriers.length === 0) return false;
    const inset = Math.min(4, width / 2);
    const layers = [left + width / 2, left + inset, left + width - inset].map((across) => document.elementsFromPoint(across, top + height / 2)).find((all) => all.includes(element));
    const above = layers?.findIndex((one) => barriers.includes(one));
    return !layers || (above >= 0 && above < layers.indexOf(element) && !layers[above].contains(element));
  };
  for (const node of nodes) {
    if (!node.data.trim() || node.parentElement.closest('script, style, noscript, svg')) continue;
    const style = styleOf(node.parentElement);
    if (style.visibility === 'hidden' || isClear(node.parentElement) || node.parentElement.getClientRects().length === 0) continue;
    symbolsIn(node.data, style, node.parentElement);
    const letters = [...node.data.matchAll(/[\p{L}\p{N}]/gu)];
    if (letters.length === 0) continue;
    const range = document.createRange();
    range.setStart(node, letters[0].index);
    range.setEnd(node, letters.at(-1).index + letters.at(-1)[0].length);
    const rects = [...range.getClientRects()].filter(({ width, height }) => width > 0 && height > 0);
    if (rects.length === 0) continue;
    const size = parseFloat(style.fontSize);
    const line = parseFloat(style.lineHeight) || heightOf(node.data, style, size);
    const own = parseFloat(style.lineHeight) || (heightOf(node.data, style, 1000) * size) / 1000;
    const gain = Math.round(own) - line;
    if (Math.abs(gain) > 0.25) (gain > 0 ? taller : lower).add(`${size} px text ${Number(line.toFixed(2))}`);
    let block = node.parentElement;
    while (styleOf(block).display === 'inline') block = block.parentElement;
    const around = styleOf(block);
    const strut = parseFloat(around.lineHeight) || heightOf('Hx', around, parseFloat(around.fontSize));
    const tops = rects.filter(({ top }, index) => index === 0 || top > rects[index - 1].top + 2);
    texts.push({
      text: clean(node.data).trim(),
      x: rects[0].left, y: rects[0].top, right: rects[0].right, bottom: rects[0].bottom, lines: tops.length,
      size, weight: Number(style.fontWeight), color: hex(style.color), line: Math.round(Math.max(line, strut) * 100) / 100,
      ...(isBehind(node.parentElement, rects[0]) && { behind: true }),
    });
  }
  touches.remove();

  const hidden = [...document.body.querySelectorAll('*')].filter((element) => !/^(script|style|template|noscript|br)$/i.test(element.tagName) && styleOf(element).display === 'none' && styleOf(element.parentElement).display !== 'none' && !element.closest('svg'));
  const named = (element) => `${element.tagName.toLowerCase()}${element.id ? `#${element.id}` : [...element.classList].slice(0, 2).map((name) => `.${name}`).join('')}`;
  const boxes = new Set();
  for (const element of document.body.querySelectorAll('*')) {
    const style = styleOf(element);
    if (style.boxSizing !== 'content-box' || style.display === 'inline' || element.getClientRects().length === 0) continue;
    for (const [side, ...edges] of [['width', 'Left', 'Right'], ['height', 'Top', 'Bottom']]) {
      const { value, unit } = element.computedStyleMap().get(side);
      const more = edges.reduce((sum, edge) => sum + parseFloat(style[`border${edge}Width`]) + parseFloat(style[`padding${edge}`]), 0);
      if (unit === 'px' && more > 0) boxes.add(`${side} ${value} is ${value + more}`);
    }
  }
  const { left, top } = document.body.getBoundingClientRect();
  return { texts, tree, splash, failures: [...(page.boardFailures ?? [])], at: [round(left), round(top)], icons, metrics, symbols: [...symbols.values()], hidden: hidden.map((element) => `${named(element)} "${clean(element.textContent).trim().slice(0, 40)}"`), boxes: [...boxes], lower: [...lower], taller: [...taller] };
}

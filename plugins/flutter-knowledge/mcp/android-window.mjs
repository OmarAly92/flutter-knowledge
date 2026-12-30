const NODE = /<node ([^>]*?)(\/?)>|<\/node>/g;
const ATTRIBUTE = /([\w-]+)="([^"]*)"/g;
const ENTITY = /&(?:#(x?)([\da-f]+)|(amp|lt|gt|quot|apos));/gi;
const NAMED = { amp: '&', lt: '<', gt: '>', quot: '"', apos: "'" };
const FIELD = /EditText$/;
const TOGGLE = /(Switch|CheckBox|RadioButton|ToggleButton)$/;
const TOGGLES = { Switch: 'switch', ToggleButton: 'switch', CheckBox: 'checkbox', RadioButton: 'radio' };
const ROLE = /:id\/(?:permission_(allow(?!_selected)|deny)|aerr_(wait))/;
const PLACE = /^\[(-?\d+),(-?\d+)\]\[(-?\d+),(-?\d+)\]$/;

function plain(text = '') {
  return text.replace(ENTITY, (_, hex, code, name) => (name ? NAMED[name.toLowerCase()] : String.fromCodePoint(Number.parseInt(code, hex ? 16 : 10))));
}

function treeOf(xml) {
  const top = { children: [] };
  const open = [top];
  for (const [tag, attributes, closed] of xml.matchAll(NODE)) {
    if (tag === '</node>') {
      open.pop();
      continue;
    }
    const node = { ...Object.fromEntries([...attributes.matchAll(ATTRIBUTE)].map(([, name, value]) => [name, value])), children: [] };
    open.at(-1).children.push(node);
    if (!closed) open.push(node);
  }
  return top;
}

const nameOf = (node) => plain(node.text) || plain(node['content-desc']);

function namesIn(node) {
  const own = nameOf(node);
  return own ? [own] : node.children.filter(({ clickable }) => clickable !== 'true').flatMap(namesIn);
}

function itemOf(node, name) {
  const { class: type = '', checked, enabled, hint } = node;
  const [, toggle] = TOGGLE.exec(type) ?? [];
  const marks = [toggle && (checked === 'true' ? 'on' : 'off'), !toggle && node.clickable === 'true' && !FIELD.test(type) && 'button', enabled === 'false' && 'disabled'].filter(Boolean);
  if (FIELD.test(type)) {
    const typed = plain(hint) === name ? '' : plain(node.text);
    const isHidden = node.password === 'true';
    return { kind: 'field', text: plain(hint) || plain(node['content-desc']), marks: isHidden ? [...marks, 'obscured'] : marks, value: isHidden ? `${[...typed].length}` : typed };
  }
  const role = ROLE.exec(node['resource-id'])?.slice(1).find(Boolean);
  return { kind: toggle ? TOGGLES[toggle] : 'text', text: name, marks, value: '', role };
}

function areaOf({ bounds = '' }, scale) {
  const [left, top, right, bottom] = (PLACE.exec(bounds) ?? []).slice(1).map((place) => Number(place) / scale);
  return right > left && bottom > top ? { left, top, right, bottom, size: (right - left) * (bottom - top) } : null;
}

const middleOf = (area) => area && { x: Math.round((area.left + area.right) / 2), y: Math.round((area.top + area.bottom) / 2) };

export function windowOf(xml, width) {
  const tree = treeOf(xml);
  const [, , , right] = PLACE.exec(tree.children[0]?.bounds) ?? [];
  const scale = right / width || 1;
  const items = [];
  let area;
  const visit = (node, isInside) => {
    const isField = FIELD.test(node.class ?? '');
    const isTouched = isField || node.checkable === 'true' || (node.clickable === 'true' && node.focusable === 'true');
    const name = (isTouched ? namesIn(node) : [nameOf(node)]).filter(Boolean).join(' ');
    const own = areaOf(node, scale);
    const middle = middleOf(own);
    if (node.scrollable === 'true' && own?.size > (area?.size ?? 0)) area = own;
    if (middle && !isInside && (name || isField)) items.push({ ...itemOf(node, name), ...middle, place: '', index: items.length });
    for (const child of node.children) visit(child, (isInside || isTouched) && child.clickable !== 'true');
  };
  visit(tree, false);
  items.filter(({ kind }) => kind === 'field').forEach((field, order) => Object.assign(field, { order }));
  return { items, scale, area, grants: items.find(({ role }) => role === 'allow'), refuses: items.find(({ role }) => role === 'deny') };
}

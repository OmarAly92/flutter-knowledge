const CONTAINER = /^AX(?:Application|Window|Group|ScrollArea|Toolbar|TabGroup|List|Table|Outline|LayoutArea|WebArea|Unknown)?$/;
const FIELD = /^AX(?:TextField|TextArea|ComboBox|SearchField)$/;
const TOGGLE = /^AX(?:CheckBox|Switch|Toggle)$/;
const PRESSED = /^AX(?:Button|Link|RadioButton|PopUpButton|MenuButton|MenuItem|Cell|Row)$/;
const PAGE = /WebKit|Safari/;
const WEB = /WebKit/;
const PHONE = 'SpringBoard';
const FILE = /^(.+), (?!Container$)([a-z0-9]{1,9})$/i;
const OUTSIDE = 'PopoverDismissRegion';
const PILL = 'spotlight-pill';
const ALLOWS = [/while using|أثناء استخدام/i, /^(?:allow|share)\b.*\b(?:full|all)\b/i, /^(?:allow(?! once)|ok\b|continue|open|yes\b|السماح(?! مرة)|موافق|حسن|متابعة|فتح)/i, /^(?:allow|السماح)/i];
const DENIES = /^(?:don['’]?t|do not|not now|cancel|deny|later|ask app not|no\b|عدم|إلغاء|ليس|لاحق)/i;
const FORBIDS = /^(?:don['’]?t allow|ask app not|عدم)/i;
const SIGNS_IN = /to sign in\b|تسجيل الدخول/i;
const CLOSES = /^(?:close|cancel|done|stop|إغلاق|إلغاء|تم|إيقاف)$|closeButton/i;
const DISMISSES = /^(?:ok|okay|got it|dismiss|understood|موافق|حسن[\p{L}\p{M}]*|فهمت)$/iu;
const RELOADS = 'ReloadButton';
const BROWSE = /^(?:browse|تصفح|استعراض)$/i;
const BACK = /^DOC\.navBarButton\.backInHistory$/;
const OPENS = /^(?:open|فتح)$/i;
const OWN_FILES = /^(?:on my i|على الـ? ?i)/i;
const SAME_ROW = 10;
const LINE = 24;
const APART = 134;
const NARROWEST = 30;
const CENTRAL = 0.3;
const BESIDE = 12;
const TALLEST_LINE = 40;
const TALLEST_BAR = 140;
const [WIDTH_IN_BAR, HEIGHT_IN_BAR] = [36, 50];
const KEY_ROWS = 3.4;
const ABOVE_KEYS = 50;
const BESIDE_ALERT = 0.1;

const TURNS = [
  ([x, y]) => [x, y],
  ([x, y], [wide]) => [y, wide - x],
  ([x, y], [wide, high]) => [wide - x, high - y],
  ([x, y], [, high]) => [high - y, x],
];
const RETURNS = [TURNS[0], ([x, y], [wide]) => [wide - y, x], TURNS[2], ([x, y], [, high]) => [y, high - x]];
const LIKELY = [0, 1, 3, 2];

export const isLeaf = ({ role, children }) => children === 0 && !CONTAINER.test(role);
export const isPage = ({ process }) => PAGE.test(process);
const isWeb = ({ process }) => WEB.test(process);
export const isPhones = ({ process }) => process === PHONE;
export const isPressed = ({ role }) => PRESSED.test(role);
export const isOutside = ({ name }) => name === OUTSIDE;
export const isPageBar = ({ name }) => name === 'BottomBrowserToolbar';
export const extentOf = ([wide, high], quarter) => (quarter % 2 === 0 ? [wide, high] : [high, wide]);
export const toScreen = (place, screen, quarter) => RETURNS[quarter](place, screen);
export const toUpright = (place, screen, quarter) => TURNS[quarter](place, screen);

export function gridOf([wide, high], columns, rows) {
  return Array.from({ length: columns * rows }, (_, index) => [(wide * ((index % columns) + 0.5)) / columns, (high * (Math.floor(index / columns) + 0.5)) / rows]);
}

export function kindOf({ elements }) {
  const isIcon = ({ role, name, label }) => role === 'AXButton' && name !== '' && name === label;
  if (elements.some(({ name }) => name === PILL) || elements.filter(isIcon).length > 1) return 'home';
  return elements.some(({ role, name }) => PRESSED.test(role) && name !== 'breadcrumb') ? 'question' : 'bar';
}

export function isUncovered({ count, elements }) {
  return count > 0 && !(elements.length === 1 && isOutside(elements[0]));
}

const holds = ({ at, frame: [x, y, wide, high] }, [across, down]) => at[0] - across >= x - 1 && at[0] - across <= x + wide + 1 && at[1] - down >= y - 1 && at[1] - down <= y + high + 1;

function rangeOf(axis, inside, outside, size) {
  const [own, other] = [axis, 1 - axis].map((side) => inside.map((place) => place[side]));
  const [least, most] = [Math.min(...own), Math.max(...own)];
  const beside = outside.filter((place) => place[1 - axis] >= Math.min(...other) && place[1 - axis] <= Math.max(...other)).map((place) => place[axis]);
  return [Math.max(most - size, ...beside.filter((place) => place < least)), Math.min(least, ...beside.filter((place) => place > most).map((place) => place - size))];
}

const countOf = (pairs, shift) => pairs.filter((pair) => holds(pair, shift)).length;

function shiftOf(pairs, inside, outside, extent, size) {
  const middles = [0, 1].map((axis) => (extent[axis] - size[axis]) / 2);
  if (inside.length === 0 || middles.every((middle) => middle < 1)) return { shift: [0, 0], count: countOf(pairs, [0, 0]) };
  const shift = [0, 1].map((axis) => {
    const middle = middles[axis];
    if (middle < 1) return 0;
    const [from, to] = rangeOf(axis, inside, outside, size[axis]);
    return [middle, 2 * middle - middles[1 - axis], 2 * middle, 0].find((place) => place >= from - 1 && place <= to + 1) ?? (from + to) / 2;
  });
  return { shift, count: countOf(pairs, shift) };
}

function pairsOf(elements, hits, turned) {
  const known = new Map(elements.filter(isLeaf).map((element) => [element.key, element]));
  return hits.filter(({ key }) => known.has(key)).map(({ point, key }) => ({ at: turned(point), frame: known.get(key).frame }));
}

function quartersOf(size, screen) {
  const fitting = LIKELY.filter((quarter) => extentOf(screen, quarter).every((side, axis) => Math.abs(side - size[axis]) <= 1));
  return fitting.length > 0 ? fitting : LIKELY;
}

export function placed(elements, hits, screen, { top = 0, size = [] } = {}) {
  const pids = [...new Set(elements.map(({ pid }) => pid))];
  const parts = pids.map((pid) => {
    const own = elements.filter((element) => element.pid === pid);
    const [, , ...size] = own.find(({ role }) => role === 'AXApplication')?.frame ?? [];
    return { own, isWeb: isWeb(own[0]), sizeIn: (extent) => (size[0] > 0 ? size : extent) };
  });
  parts.sort((one, other) => one.isWeb - other.isWeb);
  const tried = quartersOf(size, screen).map((quarter) => {
    const extent = extentOf(screen, quarter);
    const turned = (point) => toUpright(point, screen, quarter);
    const shifts = [];
    for (const { own, isWeb: isInside, sizeIn } of parts) {
      const keys = new Set(own.map(({ key }) => key));
      const [inside, outside] = [true, false].map((isIn) => hits.filter(({ key }) => keys.has(key) === isIn).map(({ point }) => turned(point)));
      const pairs = pairsOf(own, hits, turned);
      const host = isInside && shifts.length > 0 ? [shifts[0].shift, [0, 0]] : undefined;
      shifts.push(host ? host.map((shift) => ({ shift, count: countOf(pairs, shift) })).reduce((best, one) => (one.count > best.count ? one : best)) : shiftOf(pairs, inside, outside, extent, sizeIn(extent)));
    }
    return { quarter, extent, shifts, count: shifts.reduce((sum, { count }) => sum + count, 0) };
  });
  const { quarter, extent, shifts } = tried.reduce((best, one) => (one.count > best.count ? one : best));
  const moved = ({ frame: [x, y, wide, high], point, ...rest }, [across, down]) => {
    const [px, py] = point[0] === 0 && point[1] === 0 ? [x + wide / 2, y + high / 2] : point;
    const box = { left: x + across, top: y + down, right: x + across + wide, bottom: y + down + high };
    return { ...rest, box, x: Math.round(px + across), y: Math.round(py + down) };
  };
  const isSeen = ({ x, y, role, box }) => CONTAINER.test(role) || (box.right > box.left && box.bottom > box.top && x >= 0 && y >= top && x <= extent[0] && y <= extent[1]);
  return { quarter, extent, shift: shifts[0]?.shift ?? [0, 0], elements: parts.flatMap(({ own }, index) => own.map((element) => moved(element, shifts[index].shift))).filter(isSeen) };
}

export function isLoading(elements) {
  const reload = elements.find(({ name }) => name === RELOADS);
  return elements.some(isPage) && (/^stop$/i.test(reload?.label) || !elements.some((element) => isWeb(element) && isLeaf(element)));
}

export function insidesOf(elements) {
  const bars = elements.filter((element) => element.children === 0 && CONTAINER.test(element.role) && !isOutside(element) && element.box.bottom - element.box.top <= TALLEST_BAR);
  return bars.flatMap(({ box: { left, right, top, bottom } }) => {
    const [columns, rows] = [(right - left) / WIDTH_IN_BAR, (bottom - top) / HEIGHT_IN_BAR].map((count) => Math.max(1, Math.round(count)));
    return gridOf([right - left, bottom - top], columns, rows).map(([x, y]) => [left + x, top + y]);
  });
}

export function besides(elements) {
  return elements.filter((element) => element.role === 'AXStaticText' && isWeb(element)).flatMap(({ box: { left, right, top, bottom } }) => [left, right + 2 * BESIDE].map((x) => [x - BESIDE, (top + bottom) / 2]));
}

export function regionOf({ elements, extent: [wide, high] }) {
  const boxes = elements.filter(({ role, box }) => role === 'AXApplication' && box.right > box.left).map(({ box }) => box);
  const most = (side, end) => Math.min(end, Math.max(...boxes.map((box) => box[side])));
  const least = (side) => Math.max(0, Math.min(...boxes.map((box) => box[side])));
  return boxes.length > 0 ? { left: least('left'), right: most('right', wide), top: least('top'), bottom: most('bottom', high) } : { left: 0, right: wide, top: 0, bottom: high };
}

export function gapsOf(elements, { left, right, top, bottom }, tested) {
  const covers = elements.filter((element) => isLeaf(element) && !(element.role === 'AXStaticText' && element.box.bottom - element.box.top > TALLEST_LINE)).map(({ box }) => box);
  const points = [];
  for (let y = (Math.floor(top / LINE) + 0.5) * LINE; y < bottom; y += LINE) {
    const row = covers.filter((box) => box.top <= y && y <= box.bottom).sort((one, other) => one.left - other.left);
    const known = tested.filter((point) => point[1] === y);
    let from = left;
    for (const box of [...row, { left: right, right }]) {
      const [start, width] = [from, box.left - from];
      from = Math.max(from, box.right);
      if (width < NARROWEST || known.some(([x]) => Math.abs(x - start - width / 2) <= width * CENTRAL)) continue;
      const count = Math.max(1, Math.round(width / APART));
      points.push(...Array.from({ length: count }, (_, index) => [start + (width * (index + 0.5)) / count, y]));
    }
  }
  return points;
}

function keysOf(elements) {
  const space = elements.find(({ role, name }) => role === 'AXButton' && name === 'space');
  if (!space) return undefined;
  const high = space.box.bottom - space.box.top;
  const rows = elements.filter(({ role, box }) => role === 'AXButton' && Math.abs(box.bottom - box.top - high) < 4 && box.top > space.box.top - KEY_ROWS * high);
  return { top: Math.min(...rows.map(({ box }) => box.top)) - ABOVE_KEYS };
}

export function isAlert(elements, [wide]) {
  const boxed = elements.map(({ frame: [left, top, across, down], ...rest }) => ({ ...rest, box: { left, top, right: left + across, bottom: top + down } }));
  const keys = keysOf(boxed);
  const parts = boxed.filter((element) => isLeaf(element) && !(keys && element.box.bottom > keys.top));
  const isNarrow = ({ box }) => box.left >= BESIDE_ALERT * wide && box.right <= (1 - BESIDE_ALERT) * wide;
  return parts.some(isPressed) && parts.some(({ role }) => role === 'AXStaticText') && parts.every(isNarrow);
}

function textOf({ label, value, name, role }) {
  const [, base, kind] = FILE.exec(name) ?? [];
  if (base && label.startsWith(`${base}, `)) return `${base}.${kind}${label.slice(base.length)}`;
  const isState = role === 'AXRadioButton' || /^[01]$/.test(value);
  return [...new Set([label, isState ? '' : value].map((text) => text.replace(/[\u200e\u200f]/g, '').trim()).filter(Boolean))].join(', ');
}

function itemOf(element) {
  const { role, subrole, label, value, hint, name, enabled, selected, focused, key, x, y } = element;
  const place = { x, y, key, name, place: '' };
  const state = enabled ? [] : ['disabled'];
  if (FIELD.test(role)) {
    const isHidden = subrole === 'AXSecureTextField';
    const typed = value === hint ? '' : value;
    return { ...place, kind: 'field', text: label || hint, marks: isHidden ? [...state, 'obscured'] : state, value: isHidden ? `${[...typed].length}` : typed, isFocused: Boolean(focused) && !isWeb(element) };
  }
  if (TOGGLE.test(role) || TOGGLE.test(subrole)) return { ...place, kind: 'switch', text: label, marks: [value === '1' ? 'on' : 'off', ...state], value: '' };
  const isChosen = selected || (role === 'AXRadioButton' && value === '1');
  const marks = [...(PRESSED.test(role) ? [role === 'AXLink' ? 'link' : 'button', ...state] : []), ...(isChosen ? ['selected'] : [])];
  return { ...place, kind: 'text', text: textOf(element), marks, value: '', isTitle: role === 'AXHeading' };
}

function inRows(items) {
  const rows = [];
  for (const item of [...items].sort((one, other) => one.y - other.y)) {
    if (rows.length > 0 && item.y - rows.at(-1)[0].y <= SAME_ROW) rows.at(-1).push(item);
    else rows.push([item]);
  }
  return rows.flatMap((row) => row.sort((one, other) => one.x - other.x));
}

function withRoles(items) {
  const buttons = items.filter(({ marks }) => marks.includes('button'));
  const denied = buttons.find(({ text }) => DENIES.test(text));
  if (!denied) return items;
  const allowed = ALLOWS.map((form) => buttons.find((item) => item !== denied && !DENIES.test(item.text) && form.test(item.text))).find(Boolean);
  return items.map((item) => (item === allowed ? { ...item, role: 'allow' } : item === denied ? { ...item, role: 'deny' } : item));
}

export function windowOf(elements, extent, isQuestion = false) {
  const keys = keysOf(elements);
  const shown = elements.filter((element) => isLeaf(element) && !isOutside(element) && !(keys && element.y > keys.top));
  const items = shown.map(itemOf).filter(({ kind, text }) => kind !== 'text' || text);
  const isPlain = ({ kind, marks }) => kind === 'text' && marks.length === 0;
  const touched = new Set(items.filter((item) => !isPlain(item)).map(({ text }) => text));
  const kept = items.filter((item) => item.isTitle || !(isPlain(item) && touched.has(item.text)));
  const listed = (isQuestion ? withRoles(kept) : inRows(kept)).map((item, index) => ({ ...item, index }));
  listed.filter(({ kind }) => kind === 'field').forEach((field, order) => Object.assign(field, { order }));
  const isLeave = listed.some(({ text, role }) => role === 'deny' && FORBIDS.test(text)) || SIGNS_IN.test(listed[0]?.text);
  const [grants, refuses] = ['allow', 'deny'].map((wanted) => (isQuestion && isLeave ? listed.find(({ role }) => role === wanted) : undefined));
  return { items: listed, grants, refuses, area: isQuestion ? undefined : areaOf(elements, extent, keys) };
}

function areaOf(elements, extent, keys) {
  const region = regionOf({ elements, extent });
  return { ...region, bottom: Math.min(region.bottom, keys?.top ?? region.bottom) };
}

export function towardsFiles(items) {
  const [browse, back] = [BROWSE, BACK].map((form) => items.find(({ text, name, marks }) => marks.includes('button') && (form.test(text) || form.test(name))));
  if (browse && !browse.marks.includes('selected')) return `tap ${browse.text}`;
  const place = items.find(({ text }) => OWN_FILES.test(text));
  if (place) return place.isTitle ? 'scroll down' : `tap ${place.text}`;
  return back && !back.marks.includes('disabled') ? `tap ${back.text}` : undefined;
}

export function opensChosen(items) {
  return items.find(({ text, marks }) => OPENS.test(text) && marks.includes('button') && !marks.includes('disabled'));
}

export function closerOf(items, isQuestion) {
  const buttons = items.filter(({ marks, name }) => marks.includes('button') && name !== RELOADS);
  const denied = buttons.find(({ role }) => role === 'deny');
  const closing = buttons.filter(({ text, name }) => CLOSES.test(text) || CLOSES.test(name)).sort((one, other) => one.y - other.y);
  return denied ?? closing[0] ?? (buttons.length === 1 && (isQuestion || DISMISSES.test(buttons[0].text)) ? buttons[0] : undefined);
}

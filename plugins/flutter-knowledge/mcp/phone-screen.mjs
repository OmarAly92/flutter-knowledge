import { setTimeout as sleep } from 'node:timers/promises';

const COLUMNS = 40;
const WIDEST = 11;
const FINE = 5;
const DIFFERENT = 16;
const COVERED = 0.02;
const GLIMPSE = 24;
const TOP = 0.08;
const MOVES = 4;
const ENOUGH = 0.25;
const STILL_WITHIN = 8000;
const [SURE, MOST_TURNS] = [2, 2];
const SHOWN_WITHIN = 6000;
const BETWEEN = 300;
const SMALL = 0.25;
const APART = 0.1;
const MOST_PLACES = 12;
const FEW = 0.1;

const columnsOf = (width) => Math.max(COLUMNS, Math.round(width / WIDEST));

function cellsOf({ width, height, at }) {
  const light = ([red, green, blue]) => 0.2126 * red + 0.7152 * green + 0.0722 * blue;
  const average = (column, row) => {
    let sum = 0;
    for (let place = 0; place < FINE * FINE; place += 1) {
      const color = at(column * FINE + (place % FINE), row * FINE + Math.floor(place / FINE));
      if (!color) return undefined;
      sum += light(color);
    }
    return sum / (FINE * FINE);
  };
  return Array.from({ length: Math.floor(height / FINE) }, (_, row) => Array.from({ length: Math.floor(width / FINE) }, (__, column) => average(column, row)));
}

function placesOf(cells, { width, height, top, keyboard = 0, natives = [] }) {
  const isOurs = (x, y) => y > top && y < height - keyboard && !natives.some(([left, above, wide, high]) => x >= left && x <= left + wide && y >= above && y <= above + high);
  return cells.flatMap((line, row) => line.flatMap((_, column) => (isOurs(((column + 0.5) * width) / line.length, ((row + 0.5) * height) / cells.length) ? [[row, column]] : [])));
}

function changed(one, other, places, most) {
  return places.filter(([row, column]) => Math.abs(one[row][column] - (other[row]?.[column] ?? one[row][column])) > most);
}

function unchanged(one, other, places) {
  const moving = new Set(changed(one, other, places, MOVES));
  return places.filter((place) => !moving.has(place));
}

function rangeAt(cells, row, column) {
  const near = [-1, 0, 1].flatMap((down) => [-1, 0, 1].map((across) => cells[row + down]?.[column + across])).filter((light) => light !== undefined);
  return { least: Math.min(...near) - DIFFERENT, most: Math.max(...near) + DIFFERENT };
}

function foreign(own, phone, places) {
  const fits = (light, { least, most }) => light >= least && light <= most;
  return places.filter(([row, column]) => phone[row]?.[column] !== undefined && !(fits(own[row][column], rangeAt(phone, row, column)) && fits(phone[row][column], rangeAt(own, row, column))));
}

function isBlank(cells) {
  const lights = cells.slice(Math.ceil(cells.length * TOP)).flat().filter((light) => light !== undefined);
  return Math.max(...lights) - Math.min(...lights) < DIFFERENT;
}

function isCovered(own, phone, places, isBrief) {
  return foreign(own, phone, places).length > (isBrief ? GLIMPSE : COVERED * places.length);
}

function isSmall(over, height) {
  const rows = [...new Set(over.map(([row]) => row))];
  let first = rows[0];
  return rows.every((row, index) => {
    if (index > 0 && row - rows[index - 1] > APART * height) first = row;
    return row - first < SMALL * height;
  });
}

function found(shot, own, places) {
  const over = foreign(own, shot.cells, places);
  return { ...shot, over, isSmall: isSmall(over, own.length) };
}

function placesIn({ over, cells }, { width, height }) {
  const some = over.filter((_, index) => index % Math.ceil(over.length / MOST_PLACES) === 0);
  return some.map(([row, column]) => [((column + 0.5) * width) / cells[row].length, ((row + 0.5) * height) / cells.length]);
}

export class PhoneScreen {
  #live;
  #app;

  constructor(live, app) {
    this.#live = live;
    this.#app = app;
  }

  async picture({ width }) {
    const phone = await this.#live.phone(this.#app);
    return phone && this.#shot(phone, width).then(({ picture }) => picture, () => undefined);
  }

  async settled({ width }) {
    const phone = await this.#live.phone(this.#app);
    let shot = await this.#shot(phone, width);
    for (const start = Date.now(); Date.now() - start < SHOWN_WITHIN; ) {
      await sleep(BETWEEN);
      const next = await this.#shot(phone, width);
      const isStill = shot.cells.every((line, row) => line.every((one, column) => !(Math.abs(one - next.cells[row][column]) > MOVES)));
      shot = next;
      if (isStill && !isBlank(shot.cells)) break;
    }
    return shot;
  }

  async window(screen, { isBrief = false, isEarly = false, isStart = false } = {}) {
    const phone = await this.#live.phone(this.#app);
    if (!phone) return undefined;
    try {
      const isIos = phone.system === 'iOS';
      const known = await phone.cover?.({ hurry: isStart });
      if (known && !(isStart && phone.isOwn && !(await this.#isShown(phone, screen, 1)))) return { id: known };
      if (known) phone.forget();
      const items = screen.items ?? [];
      if (known === '' && !isBrief && isIos && (await phone.showsOthers(items)) && (await this.#isShown(phone, screen, SURE))) return { id: phone.keepOwn() };
      if ((isStart ? !isIos : isEarly) && known !== undefined) return null;
      const over = await this.#compare(phone, screen, isBrief);
      const id = over && !isBrief ? await phone.cover?.({ isCovered: true }) : known;
      if (id) return { id };
      const own = over && !isBrief && id === '' && isIos && (await phone.liesOver(items, placesIn(over, screen)));
      return own ? { id: own } : over && { ...over, hasFocus: id === '' && !isIos };
    } catch {
      return undefined;
    }
  }

  async #isShown(phone, screen, enough) {
    const over = await this.#compare(phone, screen, false, { isQuick: true, enough });
    return over === undefined ? phone.hasAlert() : Boolean(over);
  }

  async #compare(phone, screen, isBrief, { isQuick = false, enough = SURE } = {}) {
    const photograph = () => this.#shot(phone, screen.width);
    const draw = () => this.#own(screen.width);
    const early = isBrief && (await draw());
    let [shot, own] = isBrief ? [await photograph(), await draw()] : await Promise.all([photograph(), draw()]);
    if (Math.abs(own.length - shot.cells.length) > 1) return undefined;
    const ours = placesOf(own, screen);
    const none = isQuick && ours.length < FEW * own.flat().length ? undefined : null;
    let still = early ? unchanged(early, own, ours) : ours;
    let [seen, turns] = [0, 0];
    for (const start = Date.now(); isCovered(own, shot.cells, still, isBrief); ) {
      const [nextShot, nextOwn] = [await photograph(), await draw()];
      const rest = unchanged(own, nextOwn, still);
      if (isBrief) return isCovered(nextOwn, nextShot.cells, rest, isBrief) ? found(nextShot, nextOwn, rest) : found(shot, own, still);
      const isAtRest = changed(shot.cells, nextShot.cells, rest, MOVES).length <= COVERED * rest.length;
      [shot, own, still] = [nextShot, nextOwn, rest];
      if (still.length < ENOUGH * ours.length) {
        if (!isQuick || turns === MOST_TURNS) return undefined;
        [still, seen, turns] = [ours, 0, turns + 1];
        continue;
      }
      seen += isAtRest ? 1 : 0;
      if ((seen >= enough || Date.now() - start > STILL_WITHIN) && isCovered(own, shot.cells, still, isBrief)) return found(shot, own, still);
    }
    return none;
  }

  isSame({ cells }, shown, { width, height, top }) {
    return shown !== undefined && changed(cells, shown, placesOf(cells, { width, height, top }), MOVES).length === 0;
  }

  isStillThere({ cells, over }, last) {
    return last !== undefined && changed(cells, last, over, MOVES).length === 0;
  }

  async #own(width) {
    const columns = columnsOf(width);
    const lights = Buffer.from(await this.#live.lights(this.#app, columns), 'base64');
    return Array.from({ length: lights.length / columns }, (_, row) => [...lights.subarray(row * columns, (row + 1) * columns)]);
  }

  async #shot(phone, width) {
    const { picture, pixels } = await phone.shot(width, columnsOf(width) * FINE);
    return { picture, cells: cellsOf(pixels) };
  }
}

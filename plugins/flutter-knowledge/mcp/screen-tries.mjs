import { designsFor } from './app-designs.mjs';
import { AppErrors } from './app-errors.mjs';
import { AppTries, isLoading } from './app-tries.mjs';

const ALONE = { sizes: /^(?:fit|explore)\b/i, designs: /^match\b/i, states: /^(?:states|fake|explore)\b/i };
const PASSES_WITHIN = 6000;
const LOSES_PAGES = 'loses pages';

const isPassing = ({ due = [] }) => due.some((rest) => rest < PASSES_WITHIN);

function askedFor({ aside, compared, state, lines }) {
  if (!aside && state === undefined) return undefined;
  if (compared) return 'designs';
  return state === undefined ? (lines ? undefined : 'sizes') : 'states';
}

export class ScreenTries {
  #driver;
  #live;
  #app;
  #root;
  #person;
  #steps;
  #tries;
  errors = [];
  texts = [];

  constructor(driver, { live, app, root, person }, steps) {
    this.#driver = driver;
    this.#live = live;
    this.#app = app;
    this.#root = root;
    this.#person = person;
    this.#steps = steps;
    this.#tries = new AppTries(live, app, root);
  }

  async due(part, isLast) {
    const asked = askedFor(part);
    if (asked) await this.#tries.asked(asked);
    if (part.aside || part.state || part.problem || part.window || this.#driver.hasWindow || (!isLast && isPassing(part.screen))) return undefined;
    if (isLoading(part.screen)) {
      if (isLast) await this.#tries.wasOpen();
      return undefined;
    }
    const next = isLast ? '' : (this.#steps[this.#driver.count] ?? '');
    const due = await this.#tries.due();
    const isOwn = (kind) => due[kind].length > 0 && !ALONE[kind].test(next);
    const wanted = { sizes: isOwn('sizes'), designs: isOwn('designs') && !/\bup\b/.test(part.screen.further), states: isLast && isOwn('states') && !this.#steps.some((step) => ALONE.states.test(step)) };
    return Object.values(wanted).some(Boolean) ? { ...wanted, files: due } : undefined;
  }

  async look({ screen }, { sizes, designs, states, files }) {
    const reported = new AppErrors(this.#live, this.#app, screen.at);
    const views = [];
    const see = async (one) => {
      await reported.mark(one.screen.at);
      views.push(one);
    };
    const unseen = states ? await this.#driver.whatItRead() : undefined;
    const start = Date.now();
    if (sizes) {
      for await (const one of this.#driver.tryAlone(this.#tries.knows(LOSES_PAGES))) await see({ ...one, faults: await this.#tries.faults(one.screen, (one.faultsOnly ? views.at(-1).screen : screen).items) });
      if (this.#driver.hasLostPages) {
        this.#tries.learn(LOSES_PAGES);
        this.texts.push('This app opens anew with each language, so trying this screen in the others closed it. Take the steps to it again.');
      }
    }
    const took = Date.now() - start;
    const sized = [...views];
    const design = designs && !this.#driver.hasLostPages ? await this.#ofItsDesign(screen, see) : undefined;
    const errors = await reported.found();
    views.forEach((one, index) => Object.assign(one, { errors: errors[index] }));
    if (sized.length > 0) this.texts.push(this.#tries.report(this.#tries.note(sized, { screen, took }), files.sizes, sized));
    this.texts.push(design, this.#unseen(unseen, files.states));
    this.texts = this.texts.filter(Boolean);
    this.errors.push(...sized.flatMap((one) => one.errors));
  }

  #unseen(read, files) {
    const name = `states of ${read?.path}`;
    if (!read || this.#driver.hasLostPages || this.#tries.knows(name)) return undefined;
    this.#tries.learn(name);
    return this.#tries.unseen({ ...read, person: this.#person }, files);
  }

  async #ofItsDesign(screen, see) {
    const start = Date.now();
    let path, found;
    for (path of designsFor(this.#root, screen, this.#tries.shown)) {
      let compared;
      for await (const part of this.#driver.tryDesign(path)) {
        await see(part);
        compared = part.compared;
      }
      found = await compared;
      if (!found?.isOtherSkin) break;
    }
    if (!found) return undefined;
    const { isFirst, count, stays, lines } = found;
    const still = stays > 0 && `${stays} ${stays === 1 ? 'difference' : 'differences'} named before ${stays === 1 ? 'is' : 'are'} still there`;
    this.#tries.noteDesign(lines.length === 0, Date.now() - start);
    if (lines.length === 0) return still ? `Compared with its design \`${path}\` as well: nothing new is off, and ${still}.` : undefined;
    if (isFirst) return `This screen has a design, \`${path}\`, and differs from it in ${count} ${count === 1 ? 'place' : 'places'}. \`match ${path}\` names ${count === 1 ? 'it' : 'them'}.`;
    return [
      `Compared with its design \`${path}\` as well. Off there, and not before:`,
      ...lines.map((line) => `- ${line}`),
      ...(still ? [`- ${still}`] : []),
      `Mend what your change caused. When the user wants it this way, \`match ${path} as it is\` keeps it so.`,
    ].join('\n');
  }
}

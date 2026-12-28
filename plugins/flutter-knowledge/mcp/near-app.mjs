import { LiveApp } from './live-app.mjs';
import { readRecord } from './project.mjs';
import { isNear } from './vm-line.mjs';

const ANSWER_LIMIT = 1000;

export class NearApp extends LiveApp {
  #known;

  constructor(root) {
    super(root, { find: ANSWER_LIMIT, limit: ANSWER_LIMIT });
    this.#known = (readRecord(root, 'found').apps ?? []).filter(({ uri }) => isNear(uri));
  }

  async listed() {
    return this.#known;
  }
}

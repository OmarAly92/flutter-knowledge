import { readRecord, writeRecord } from './project.mjs';

const ACTS = /^(?:(?:double[ -]?)?(?:tap|click)|enter|type|hold|swipe|drag|submit)\b/i;
const [OFFERS, OFFERED_AGAIN, WORTH_A_FILM] = [3, 20 * 3600000, 4];
const KNOWN = ['this computer', 'film'];
const OFFER = `The user can have this walk as a short video${process.platform === 'darwin' ? ', each touch marked' : ''}: \`record <name>\` as its first step makes it. They may not know that, so end your report with one sentence that offers it.`;

export function filmOffer(steps) {
  const { count = 0, at = 0 } = readRecord(...KNOWN);
  if (count >= OFFERS || Date.now() - at < OFFERED_AGAIN || steps.filter((step) => ACTS.test(step)).length < WORTH_A_FILM) return undefined;
  writeRecord(KNOWN[0], { count: count + 1, at: Date.now() }, KNOWN[1]);
  return OFFER;
}

export function filmSeen() {
  writeRecord(KNOWN[0], { count: OFFERS }, KNOWN[1]);
}

export const STATES = /^states\s+((?:\w+\s+)?\S+?):\s+(.+)$/is;
export const NEXT_STEP = /(?:\s*(?:[,;>→]|->)\s*(?:then\s+)?|\s+(?:and\s+)?then\s+)(?=(?:tap|enter|submit|scroll|swipe|hold|back|reopen)\b)/i;
const TYPED = /^(\s*enter\s+[^:]+:\s*)(.+)$/is;
const TYPED_WITHIN = new RegExp(`(\\benter\\s+[^:]+:\\s*)(.+?)(?=${NEXT_STEP.source}|$)`, 'gis');

export function typedIn(step) {
  const whole = TYPED.exec(step);
  return whole ? [whole] : [...step.matchAll(TYPED_WITHIN)];
}

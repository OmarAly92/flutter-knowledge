export const TAP_STEP = /^(?:(double)[ -]?)?(?:tap|click)\s+(.+)$/is;
export const ENTER_STEP = /^(?:enter|type)\s+(.+?):(?:\s(.*))?$/is;
export const HOLD_STEP = /^(?:hold|long[ -]?press|press and hold)\s+(.+?)(?:\s+for\s+(\d+(?:\.\d+)?)\s*s(?:ec(?:ond)?s?)?)?$/is;
export const SCROLL_TO_STEP = /^scroll to\s+(.+)$/is;
export const SCROLL_STEP = /^scroll\s+(up|down|left|right)$/i;
export const SUBMIT_STEP = /^submit$/i;
export const BACK_STEP = /^(?:go\s+)?back$/i;
export const STATES = /^states\s+((?:\w+\s+)?\S+?):\s+(.+)$/is;
export const NEXT_STEP = /(?:\s*(?:[,;>→]|->)\s*(?:then\s+)?|\s+(?:and\s+)?then\s+)(?=(?:tap|enter|type|submit|scroll|swipe|hold|back|reopen)\b)/i;
const TYPED = /^(\s*(?:enter|type)\s+[^:]+:\s*)(.+)$/is;
const TYPED_WITHIN = new RegExp(`(\\b(?:enter|type)\\s+[^:]+:\\s*)(.+?)(?=${NEXT_STEP.source}|$)`, 'gis');

export function typedIn(step) {
  const whole = TYPED.exec(step);
  return whole ? [whole] : [...step.matchAll(TYPED_WITHIN)];
}

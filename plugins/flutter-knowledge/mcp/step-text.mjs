export const TAP_STEP = /^(?:(double)[ -]?)?(?:tap|click)\s+(.+)$/is;
export const ENTER_STEP = /^(?:enter|type)\s+(.+?):(?:\s(.*))?$/is;
export const HOLD_STEP = /^(?:hold|long[ -]?press|press and hold)\s+(.+?)(?:\s+for\s+(\d+(?:\.\d+)?)\s*s(?:ec(?:ond)?s?)?)?$/is;
export const ENTER_ALONE = /^(?:enter|type)\s+(\S.*)$/is;
export const SCROLL_TO_STEP = /^scroll\s+(?:(?:up|down|left|right)\s+)?to\s+(.+)$/is;
export const SCROLL_STEP = /^scroll\s+(up|down|left|right)$/i;
export const SUBMIT_STEP = /^submit$/i;
export const BACK_STEP = /^(?:go\s+)?back$/i;
export const STATES = /^states\s+((?:\w+\s+)?\S+?):\s+(.+)$/is;
export const NEXT_STEP = /(?:\s*(?:[,;>→]|->)\s*(?:then\s+)?|\s+(?:and\s+)?then\s+)(?=(?:tap|enter|type|submit|scroll|swipe|hold|back|reopen)\b)/i;
const NEXT = NEXT_STEP.source.replaceAll('\\s*', '\\s{0,20}').replaceAll('\\s+', '\\s{1,20}');
const FIELD = `(?:(?!${NEXT})[^:]){1,200}:`;
const NAMED = `\\b(?:enter|type)\\s+(?=\\S)${FIELD}\\s*`;
const ALONE = `(?=(?:enter|type)\\s)(?<=^\\s*states\\s+(?:\\w+\\s+)?\\S+?:\\s+|[,;>→]\\s*(?:then\\s+)?|\\bthen\\s+)(?:enter|type)\\s+(?=\\S)(?:${FIELD}\\s+)?`;
const [WHOLE, LATER, LATER_NAMED] = [/^(\s*(?:enter|type)\s+(?:[^:]+:(?:\s+|$))?)(.*)$/is, `${ALONE}|${NAMED}`, NAMED].map((form) => (typeof form === 'string' ? new RegExp(`(${form})(.+?)(?=${NEXT}|$)`, 'gis') : form));
const TAKES_NO_STEP = /^\s*(?:fake|open|push|emit|scan)\b/i;
export const PERSON = /^\s*as\s+([\p{L}\p{N}][\p{L}\p{N} _-]{0,23}?)\s*:\s*/iu;

export function typedIn(step, isStep = true) {
  const [who = ''] = (isStep && PERSON.exec(step)) || [];
  const rest = step.slice(who.length);
  const whole = isStep && WHOLE.exec(rest);
  const found = whole ? [whole] : [...rest.matchAll(isStep && !TAKES_NO_STEP.test(rest) ? LATER : LATER_NAMED)];
  return found.filter(([, , typed]) => typed).map((one) => Object.assign(one, { index: one.index + who.length }));
}

export const unquoted = (text) => /^(["'])((?:(?!\1).)+)\1$/s.exec(text)?.[2] ?? text;

export const typedBy = ([, before, typed]) => (before.includes(':') ? typed.trim() : unquoted(typed.trim()));

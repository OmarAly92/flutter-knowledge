import { homedir } from 'node:os';
import { typedBy, typedIn } from './step-text.mjs';

const SECRET = /pass(?:word|code|phrase|wd)|token|secret|api_?key|authorization|session|cookie|card_?number|iban|(?:^|_)(?:pass|pwd|otp|pin|cvv|cvc|jwt)(?:_|$)|^(?:access|refresh)$|(?:verif\w*|confirm\w*|reset|sms|log_?in|auth\w*|security|activation)_?code$/;
const KEYS = [
  /-----BEGIN [A-Z ]*PRIVATE KEY(?: BLOCK)?-----[\s\S]*?(?:-----END [A-Z ]*PRIVATE KEY(?: BLOCK)?-----|$)/g,
  /(?<![A-Za-z\d+/])(?:[A-Za-z\d+/]{60,80}={0,2}(?:\\n|\s){1,8}){2,}[A-Za-z\d+/]{0,80}={0,2}/g,
  /\beyJ[\w-]{8,}\.[\w-]+(?:\.[\w-]*)?/g,
  /\b(?:sk|pk|rk)[-_](?=[\w-]*\d)[\w-]{16,}/g,
  /\b(?:gh[pousr]|github_pat|npm|whsec|hf|shpat)_\w{16,}/g,
  /\bglpat-[\w-]{16,}/g,
  /\bxox[abeprs]-[\w-]{10,}/g,
  /\bhooks\.slack\.com\/services\/[\w/]+/g,
  /\bAIza[\w-]{30,}/g,
  /\bya29\.[\w.-]{10,}/g,
  /\bGOCSPX-[\w-]{10,}/g,
  /\bSG\.[\w-]{10,}\.[\w-]{10,}/g,
  /\bA(?:KIA|SIA)[A-Z\d]{16}\b/g,
  /\d{6,12}:[\w-]{30,}/g,
  /[\w-]{8,64}:APA91[\w-]{10,}/g,
  /\b\d{1,12}\|[A-Za-z\d]{40,}\b/g,
  /\b[\da-f]{64}\b/gi,
];
const AUTHORIZATION = /(authorization\\*["'`]?\s*(?:=>|[:=])\s*\\*["'`]?)(?:digest\b[^\n]*|(?:[a-z][\w-]*\s+)?[^\s"'`,;&)}\]\\]+)/gi;
const BEARER = /\b([Bb](?:earer|asic))\s+(?=[\w.~+/=-]*[\dA-Z=])[\w.~+/=-]{8,}/g;
const COOKIE = /(cookies?\\*["'`]?\s*(?:=>|[:=])\s*\\*["'`]?)(?!(?:null|none|true|false)\b)(?:[\w.-]+=[^;\s"'`,}\\]*(?:;\s*[\w.-]+(?:=[^;\s"'`,}\\]*)?)*|[^\s"'`,;}\\]+)/gi;
const NAMED =
  /((?:pass(?:word|code|phrase|wd)|secret|(?:api|private|access|signing|encryption)[_-]?key|(?:auth|access|refresh|device|session|csrf)[_-]?token|iban|(?<=\w_)(?:pass|pwd)(?![a-z])|(?<=["'])(?:pass|pwd)(?=\\*["']))[\w-]{0,40}\\*["'`]?(?:\s*(?:=>|[:=])\s*|[ \t]+(?=["'])))(?!(?:true|false|null|none|required|missing)\b|\w{1,60}\()(?:\\+"[^"]*"|"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'|[^\s"'`,;&)}\]\\]+)/gi;
const CODE = /((?:(?<![A-Za-z])(?:otp|pin|cvv|cvc)|Otp|OTP|Pin|PIN|Cvv|CVV|Cvc|CVC)(?![a-z])[\w-]{0,40}\\*["'`]?\s*(?:=>|[:=])\s*)(?:\\*"[^"]*"|'[^']*'|\d{3,8}\b)/g;
const TOKEN = /(token[\w-]{0,40}\\*["'`]?\s*(?:=>|[:=])\s*["'`]?)(?=[\w.~+/=-]{0,200}\d)(?=[\d.~+/=_-]{0,200}[a-z])([\w.~+/=-]{16,})/gi;
const QUOTED_TOKEN = /(token\\*["'`]?\s*(?:=>|[:=])\s*)(\\+"[^"]*"|"[^"]*"|'[^']*')/gi;
const QUERY = /([?&](?:[\w.-]{0,40}(?:token|secret|signature|credential|password|api_?key|session)[\w.-]{0,40}|key|sig|auth)=)(?!\(hidden)[^&\s"'`#)]+/gi;
const FLAG = /(--[\w-]{0,40}(token|secret|password|key)[\w-]{0,40}[= ])(?!\(hidden)([^\s-]\S*)/gi;
const RESOURCE = /(name="[\w.-]{0,80}(?:key|token|secret|password)[\w.-]{0,80}"[^>\n]{0,80}>|<key>[\w.-]{0,80}(?:key|token|secret|password)[\w.-]{0,80}<\/key>\s*<string>)[^<]+/gi;
const NAME = /^[a-z_]{1,40}\d{0,3}[a-z_]{0,40}(?:\.[a-z_]{1,40}\d{0,3}[a-z_]{0,40})+$|^[\w./-]+\.(?:dart|json|ya?ml|s?css|html|md|js|ts|py|png|svg)$/i;
const HOME = /(?<![\w.~}\])-])(?:\/Users|\/home|[A-Z]:\\Users)[/\\][^/\\\s"'`:]+/g;
const E_MAIL = /[\p{L}\p{N}_.+-]{1,64}@(?!\d(?:\.\d)?x[.~])[\p{L}\p{N}-]{1,64}(?:\.[\p{L}\p{N}-]{1,64}){0,6}\.\p{L}{2,}/gu;
const NUMBERS =
  /\+\d[\d -]{7,}\d|\b0[1-9]\d{1,2}[ -]\d{3,4}[ -]\d{3,4}\b|\(0\d{1,4}\)[ -]?\d{3,4}[ -]?\d{3,4}\b|\b[A-Z]{2}\d{2}(?: ?[\dA-Z]{4}){3,7}(?: ?[\dA-Z]{1,3})?\b|\b\d{4}([ -])\d{4}\1\d{4}\1\d{1,7}\b|(?<!\d\.|[\da-f]{4}-)\b\d{9,}\b/g;
const QUOTED = /`([^`]+)(?=`)/g;
const STEP = /^(?:as\s[^:]{1,30}:\s*)?(?:(?:double[ -]?)?(?:tap|click)|enter|type(?!\s+'[^']*'\s+is\b)|states|submit|scroll|swipe|drag|hold|back|reopen)\b/i;

export function isSecret(key) {
  return SECRET.test(key.replace(/([a-z\d])([A-Z])/g, '$1_$2').toLowerCase());
}

function shorter(text, folder, name) {
  if (!folder || folder.length < 2) return text;
  const place = new RegExp(`${folder.replace(/[\\^$.*+?()[\]{}|]/g, '\\$&')}(?:[/\\\\]|(?![\\w.-]))`, 'g');
  return text.replace(place, (found) => (found.length > folder.length ? name : name.slice(0, -1) || '.'));
}

export function withoutKeys(text) {
  return KEYS.reduce((shown, key) => shown.replace(key, '(hidden)'), text)
    .replace(/(:\/\/)[^\s/?#@"'`]+@/g, '$1(hidden)@')
    .replace(AUTHORIZATION, '$1(hidden)')
    .replace(BEARER, '$1 (hidden)')
    .replace(QUERY, '$1(hidden)');
}

export function withoutSecrets(text, root) {
  return withoutKeys(shorter(shorter(`${text}`, root, ''), homedir(), '~/'))
    .replace(HOME, '~')
    .replace(COOKIE, '$1(hidden)')
    .replace(/(\s(?:-u|--user)[ =]["']?[^\s:"']+:)[^\s"']+/g, '$1(hidden)')
    .replace(FLAG, (all, flag, about, value) => (about.toLowerCase() === 'token' && NAME.test(value) ? all : `${flag}(hidden)`))
    .replace(NAMED, '$1(hidden)')
    .replace(CODE, '$1(hidden)')
    .replace(QUOTED_TOKEN, (all, name, value) => (NAME.test(value.replace(/^\\*["']|\\*["']$/g, '')) ? all : `${name}(hidden)`))
    .replace(TOKEN, (all, name, value) => (NAME.test(value) ? all : `${name}(hidden)`))
    .replace(RESOURCE, '$1(hidden)')
    .replace(/(--dart-define[= ][\w-]+=)\S+/g, '$1(hidden)')
    .replace(E_MAIL, '(e-mail)')
    .replace(NUMBERS, '(number)')
    .replace(QUOTED, (_, text) => `\`${withoutTyped(text, STEP.test(text))}`);
}

function withoutTyped(step, isStep = true, kept = (text) => text) {
  let from = 0;
  const parts = typedIn(step, isStep).map((found) => {
    const before = step.slice(from, found.index + found[1].length);
    from = found.index + found[0].length;
    return `${kept(before)}(${found[2].length} characters)`;
  });
  return `${parts.join('')}${kept(step.slice(from))}`;
}

export function inputWithoutSecrets(value, root, key = '') {
  if (Array.isArray(value)) return value.map((item) => inputWithoutSecrets(item, root, key));
  if (value && typeof value === 'object') return Object.fromEntries(Object.entries(value).map(([name, item]) => [name, inputWithoutSecrets(item, root, name)]));
  if (value === null || typeof value === 'boolean') return value;
  if (isSecret(key) && !(/token/i.test(key) && NAME.test(value))) return '(hidden)';
  if (typeof value !== 'string') return value;
  return key === 'steps' ? withoutTyped(value, true, (text) => withoutSecrets(text, root)) : withoutSecrets(value, root);
}

export function typedTexts({ steps } = {}) {
  return (Array.isArray(steps) ? steps : []).flatMap((step) => typedIn(`${step}`)).map(typedBy).filter((typed) => typed.length > 2);
}

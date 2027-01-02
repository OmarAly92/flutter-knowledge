import { createHash } from 'node:crypto';
import { basename } from 'node:path';
import { commandsIn } from './shell.mjs';
import { askTurn, told } from './turns.mjs';

const FRONT = String.raw`^(?:(?:\w+=\S*|time|nice(?:\s+-n\s*\S+)?|caffeinate|env|fvm|php|sudo)\s+)*`;
const HEAVY = [
  { form: new RegExp(`${FRONT}(?:\\S*/)?(?:pest|phpunit)\\b(.*)$`, 's'), name: 'the tests', match: String.raw`(?:^|[\s/])(?:pest|phpunit)(?:\s|$)`, kind: 'tests' },
  { form: new RegExp(`${FRONT}(?:\\S*/)?artisan\\s+test\\b(.*)$`, 's'), name: 'the tests', match: String.raw`artisan test|(?:^|[\s/])(?:pest|phpunit)(?:\s|$)`, kind: 'tests' },
  { form: new RegExp(`${FRONT}composer\\s+(?:run(?:-script)?\\s+)?tests?\\b(.*)$`, 's'), name: 'the tests', match: String.raw`composer(?:\.phar)? .*test|(?:^|[\s/])(?:pest|phpunit)(?:\s|$)`, kind: 'tests' },
  { form: new RegExp(`${FRONT}(?:\\S*/)?flutter\\s+test\\b(.*)$`, 's'), name: 'the tests', match: String.raw`flutter_tools\.snapshot .*\btest\b`, kind: 'tests' },
  { form: new RegExp(`${FRONT}(?:\\S*/)?flutter\\s+build\\s+(?:apk|appbundle|ios|ipa|macos)\\b(.*)$`, 's'), name: 'a build', match: String.raw`flutter_tools\.snapshot .*\bbuild\b`, kind: 'build' },
  { form: new RegExp(`${FRONT}xcodebuild\\b(?!.*-(?:version|list|showsdks|showBuildSettings|showdestinations))(.*)$`, 's'), name: 'a build', match: String.raw`(?:^|/)xcodebuild\s`, kind: 'build' },
  { form: new RegExp(`${FRONT}(?:\\S*/)?gradlew?\\b(?=.*\\b(?:assemble|bundle|build|test|install|lint))(.*)$`, 's'), name: 'a build', match: String.raw`org\.gradle\.(?:wrapper\.GradleWrapperMain|launcher\.GradleMain)|gradle-wrapper\.jar`, kind: 'build' },
];
const NOW = /(?:^|[\s;&|])FK_NOW=1\s/;
const ONE_ONLY = /--(?:plain-)?(?:filter|name|group)[= ]|(?:^|\s)\S+(?:_test\.dart|Test\.php)\b/;
const REDIRECTED = /\s*[\d&]?>{1,2}\s*(?:&\d|\S+)/g;
const SEVERAL = /--parallel\b|(?:^|\s)-p\b|--processes\b/;
const [SHORT, ONE_CORE] = [30000, 0.15];

export function commandTurn({ command = '', session, cwd = '' }) {
  const [heavy] = commandsIn(command).flatMap((one) => HEAVY.flatMap(({ form, ...kind }) => (form.test(one) ? [{ ...kind, rest: form.exec(one)[1] }] : [])));
  if (!session || !heavy || process.platform === 'win32') return undefined;
  const { name, match, kind } = heavy;
  const rest = heavy.rest.replace(REDIRECTED, '').trim();
  const isPhp = match.includes('pest');
  const answer = askTurn({
    key: createHash('sha256').update([session, cwd, kind, rest].join('\n')).digest('hex'),
    kind,
    what: `${name} of \`${basename(cwd)}\``,
    pid: process.ppid,
    match,
    isUrgent: NOW.test(command),
    ...(ONE_ONLY.test(rest) && { lasts: SHORT }),
    ...(isPhp && !SEVERAL.test(rest) && { weight: ONE_CORE }),
  });
  if (answer.may) return undefined;
  return `${told(answer)} Send the same command again in a minute: it runs when its turn has come. Meanwhile go on with other work, and tell the user in one line what this waits for. When the user says to start now, put \`FK_NOW=1 \` before it, never by yourself.`;
}

import { androidNames, isOneOf } from './android-phone.mjs';
import { bundleIds, installMark } from './devices.mjs';
import { LAUNCHES, changedAfter, readRecord } from './project.mjs';
import { ago } from './snapshot.mjs';

const MOST_NAMED = 3;
const WORD = String.raw`("[^"]+"|'[^']+'|[^\s;&|)]+)`;
const IOS = new RegExp(String.raw`(?:^|[;&|(]|\bxcrun\s)\s*simctl\s+(?:terminate|launch)\s+(?:-\S+\s+)*${WORD}\s+${WORD}`, 'gm');
const ANDROID = /(?:^|[;&|(\s/"])(?:adb|\$\{?\w*adb\w*\}?)"?\s+((?:-[ed]\s+|-[st]\s+\S+\s+)*)shell\s+["']?((?:am\s+(?:force-stop|start(?:-activity)?)|monkey|pm\s+clear)\s[^;&|\n]*)/gim;
const OPENS_LINK = /\bVIEW\b/;
const CLEARS = /^pm\s+clear\b/;

const bare = (word) => word.replace(/["']/g, '');

const isVariable = (word) => word.startsWith('$');

function callsIn(command) {
  const line = command.replace(/\\\n\s*/g, ' ');
  const ios = [...line.matchAll(IOS)].map(([, device, app]) => ({ isIos: true, device: bare(device), app }));
  const android = [...line.matchAll(ANDROID)].map(([, options, app]) => ({ device: bare(/-s\s+(\S+)/.exec(options)?.[1] ?? 'booted'), app, clears: CLEARS.test(app) }));
  return [...ios, ...android].filter(({ app }) => !OPENS_LINK.test(app));
}

function openedIn(root, command) {
  const names = { true: [...bundleIds(root)], false: androidNames(root) };
  const isOurs = (word, all) => (isVariable(word) ? all.some((name) => command.includes(name)) : isOneOf(all, word));
  const calls = callsIn(command).filter(({ app, isIos = false }) => bare(app).split(/[\s/]+/).some((word) => isOurs(word, names[isIos])));
  const known = LAUNCHES.map((kind) => readRecord(root, kind)).filter(({ installed }) => installed).sort((one, other) => other.up - one.up).map(({ installed }) => installed);
  const isMeant = ({ device, isIos = false }, { id, name, platform }) => (platform === 'ios') === isIos && (['booted', id, name].includes(device) || isVariable(device));
  const meant = known.flatMap((one) => calls.filter((call) => isMeant(call, one)).map((call) => ({ one, ...call })));
  return meant.find(({ one, device }) => [one.id, one.name].includes(device)) ?? meant[0] ?? {};
}

export async function olderCode(root, command) {
  const { one, clears } = openedIn(root, command);
  if (!one || (await installMark(root, one)) !== one.mark) return null;
  if (clears) return one.renewed ? { code: 'cleared', text: '`pm clear` also took the current code off that phone, so the app there is a build from before your last changes again. The step `fresh` starts it without its old data and with the current code.' } : null;
  const changed = changedAfter(root, one.code);
  if (changed.length === 0) return null;
  const only = 'and only the app that `drive_app` runs has';
  if (one.code === 0) return { code: one.mark, text: `The app installed on that phone is a build from before your last changes, ${only} them. To open the current code by hand, build and install it first.` };
  const files = `${changed.slice(0, MOST_NAMED).map((file) => `\`${file}\``).join(', ')}${changed.length > MOST_NAMED ? ` and ${changed.length - MOST_NAMED} more` : ''}`;
  return {
    code: one.code,
    text: `The app installed on that phone has the code of ${ago(one.code)}. Since then ${files} changed, ${only} that. Close it, and the step \`run -d ${one.id}\` starts it with the current code and puts that into the installed app too, in about ten seconds. Then it can be closed and opened by hand.`,
  };
}

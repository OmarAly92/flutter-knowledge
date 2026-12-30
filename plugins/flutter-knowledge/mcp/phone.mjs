import { AndroidPhone } from './android-phone.mjs';
import { Simulator } from './simulator.mjs';

const PLACE = {
  from: 'dart:io',
  source: `() => Platform.isAndroid
  ? 'android \${File('/proc/sys/kernel/random/boot_id').readAsStringSync().trim()} \${File('/proc/self/cmdline').readAsStringSync().split('\\u0000').first}'
  : 'ios \$pid \${Platform.resolvedExecutable}'`,
};

export async function phoneOf(live, app, root) {
  const place = await live.using(app, { place: PLACE }, 'place()');
  const [, boot, name] = /^android (\S+) (\S+)$/.exec(place) ?? [];
  const [, pid, file] = /^ios (\d+) (.+)$/s.exec(place) ?? [];
  return boot ? AndroidPhone.find(root, boot, name) : file && Simulator.at(file, Number(pid));
}

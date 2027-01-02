import { mkdirSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { AppMatch } from './app-match.mjs';
import { dart } from './live-app.mjs';
import { Refusal } from './refusal.mjs';

const UI = 'dart:ui';
const PICTURES = 'build/pictures';
export const SETTING = /^(?:(dark|light)(?:\s+mode)?|language\s+([a-z]{2,3})(?:[-_]([a-z]{4}))?(?:[-_]([a-z]{2}|\d{3}))?)$/i;
export const PICTURE = /^save\s+(?:picture\s+)?([\p{L}\p{N}][\p{L}\p{N} ._-]*?)\.png$/iu;

const PHONE = `() {
  final phone = PlatformDispatcher.instance;
  final before = phone._configuration;
  void tell(_PlatformConfiguration after) {
    final now = phone._configuration;
    phone._configuration = after;
    if (after.platformBrightness != now.platformBrightness) phone.onPlatformBrightnessChanged?.call();
    if (after.locales.join(' ') != now.locales.join(' ')) phone.onLocaleChanged?.call();
  }
  void back() => tell(phone._configuration.copyWith(platformBrightness: before.platformBrightness, locales: before.locales));
  final limit = Timer(const Duration(minutes: 10), back);
  return <String, Function>{
    'look': (bool isDark) => tell(phone._configuration.copyWith(platformBrightness: isDark ? Brightness.dark : Brightness.light)),
    'language': (Locale one) => tell(phone._configuration.copyWith(locales: [one, ...before.locales.where((other) => other.languageCode != one.languageCode)])),
    'back': () {
      limit.cancel();
      back();
    },
  };
}()`;

const textOf = (text) => (text ? dart(text) : 'null');

export class AppSettings {
  #live;
  #app;
  #root;
  #phone;
  #wanted = new Map();

  constructor(live, app, root) {
    this.#live = live;
    this.#app = app;
    this.#root = root;
  }

  async set(step) {
    const [, look, language, script, country] = SETTING.exec(step);
    const named = [language?.toLowerCase(), script && `${script[0].toUpperCase()}${script.slice(1).toLowerCase()}`, country?.toUpperCase()];
    const call = look
      ? `(state['look'] as void Function(bool))(${look.toLowerCase() === 'dark'})`
      : `(state['language'] as void Function(Locale))(Locale.fromSubtags(languageCode: ${textOf(named[0])}, scriptCode: ${textOf(named[1])}, countryCode: ${textOf(named[2])}))`;
    this.#wanted.set(look ? 'look' : 'language', call);
    await this.#tell(call);
  }

  async #tell(call) {
    const library = this.#app.libraries.find(({ uri }) => uri === UI)?.id;
    if (!library) throw new Refusal('the settings of the phone can only be changed in a debug build.');
    this.#phone ??= (await this.#live.run(this.#app, PHONE, { library })).id;
    await this.#live.evaluate(this.#app, `() { ${call}; return ''; }()`, { library, scope: { state: this.#phone } });
  }

  async again() {
    if (this.#wanted.size === 0) return;
    this.#phone = undefined;
    for (const call of this.#wanted.values()) await this.#tell(call);
  }

  async stop() {
    if (this.#phone) await this.#live.evaluate(this.#app, `() { state['back']!(); return ''; }()`, { scope: { state: this.#phone } }).catch(() => {});
    this.#phone = undefined;
    this.#wanted.clear();
  }

  async #still() {
    const phone = await this.#live.phone(this.#app);
    return (await phone?.still?.().catch(() => undefined)) ?? Buffer.from(await this.#live.picture(this.#app, 'view.flutterView.devicePixelRatio'), 'base64');
  }

  async picture(step) {
    const [, name] = PICTURE.exec(step);
    const banner = new AppMatch(this.#live, this.#app, this.#root);
    await banner.hideBanner();
    const data = await this.#still().finally(() => banner.stop());
    const path = `${PICTURES}/${name.trim().replace(/\s+/g, '-')}.png`;
    mkdirSync(join(this.#root, PICTURES), { recursive: true });
    writeFileSync(join(this.#root, path), data);
    return `${path}, ${data.readUInt32BE(16)}x${data.readUInt32BE(20)}`;
  }
}

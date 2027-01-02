import { setTimeout as sleep } from 'node:timers/promises';
import { MEND, RENEW } from './live-app.mjs';

const MEDIA_QUERY = 'package:flutter/src/widgets/media_query.dart';
const PHONE = { width: 320, height: 568, text: 1.3, top: 20, bottom: 0, keyboard: 253 };
const LARGEST_TEXT = 2;
const MAX_LANGUAGES = 2;
const LANGUAGE_WAIT = 10000;

const FIND = `
  final binding = WidgetsBinding.instance;
  Element? find(bool Function(Element) wanted) {
    Element? found;
    void visit(Element element) {
      if (found == null && wanted(element)) found = element;
      if (found == null) element.visitChildren(visit);
    }
    visit(binding.rootElement!);
    return found;
  }
`;

const media = ({ width, height, text, top, bottom, keyboard }) => `() {
  ${FIND}
  final element = find((element) => element is StatefulElement && element.state is _MediaQueryFromViewState) as StatefulElement;
  final state = element.state as _MediaQueryFromViewState;
  final small = state._data!.copyWith(
    size: const Size(${width}, ${height}),
    textScaler: const TextScaler.linear(${text}),
    padding: const EdgeInsets.only(top: ${top}, bottom: ${bottom}),
    viewPadding: const EdgeInsets.only(top: ${top}, bottom: ${bottom}),
    viewInsets: EdgeInsets.only(bottom: math.min(state._data!.viewInsets.bottom, ${keyboard})),
  );
  return () {
    mend(binding.renderViews.first);
    state.setState(() => state._data = small);
  };
}()`;

const shrink = ({ width, height }) => `() {
  final binding = WidgetsBinding.instance;
  final view = binding.renderViews.first;
  final ratio = view.flutterView.devicePixelRatio;
  const size = Size(${width}, ${height});
  Timer.run(() {
    view.configuration = ViewConfiguration(
      physicalConstraints: BoxConstraints.tight(size * ratio),
      logicalConstraints: BoxConstraints.tight(size),
      devicePixelRatio: ratio,
    );
    media();
  });
  void restore() {
    mend(view);
    binding.handleMetricsChanged();
  }
  final limit = Timer(const Duration(minutes: 1), restore);
  return () {
    limit.cancel();
    Timer.run(restore);
  };
}()`;

const EASY = {
  library: 'package:easy_localization/src/easy_localization_controller.dart',
  state: '_EasyLocalizationState',
  owner: 'state.localizationController as EasyLocalizationController',
  load: 'owner._locale = locale; final loaded = owner.loadTranslations().then((_) => owner.notifyListeners());',
};

const PLAIN = {
  library: 'package:flutter/src/widgets/app.dart',
  state: '_LocalizationsState',
  owner: 'state',
  load: 'owner.load(locale); final loaded = Future<void>.value();',
};

const LATER = `(void Function() stop) {
  final limit = Timer(const Duration(minutes: 1), stop);
  return limit.cancel;
}`;

const languages = ({ state, owner, load }) => `() {
  ${FIND}
  ${RENEW}
  final app = find((element) => element.widget is WidgetsApp);
  final element = find((element) => element is StatefulElement && element.state.runtimeType.toString() == '${state}');
  if (app == null || element == null) return <String, Object>{'names': ''};
  final state = (element as StatefulElement).state as dynamic;
  final owner = ${owner};
  final own = owner.locale as Locale;
  bool leftwards(Locale locale) => const ['ar', 'fa', 'he', 'ur'].contains(locale.languageCode);
  final others = (app.widget as WidgetsApp).supportedLocales.where((locale) => locale.languageCode != own.languageCode);
  final shown = [...others.where(leftwards), ...others.where((locale) => !leftwards(locale))].take(${MAX_LANGUAGES}).toList();
  var busy = false;
  var done = false;
  dynamic cancel;
  void speak(Locale locale) {
    busy = true;
    ${load}
    loaded.then((_) => Future<void>.delayed(const Duration(milliseconds: 100))).whenComplete(() => renew(binding.rootElement!)).whenComplete(() => mend(binding.renderViews.first)).whenComplete(() => busy = false);
  }
  void stop() {
    cancel?.call();
    if (!done && element.mounted && owner.locale != own) speak(own);
    done = true;
  }
  if (shown.isNotEmpty) cancel = later(stop);
  return <String, Object>{'names': shown.join(','), 'speak': (int index) => speak(shown[index]), 'busy': () => busy, 'stop': stop};
}()`;

export class AppFit {
  #live;
  #app;
  #undos = [];

  constructor(live, app) {
    this.#live = live;
    this.#app = app;
  }

  async *views(text = PHONE.text, isInOwnLanguage = false) {
    const phone = `${PHONE.width}x${PHONE.height} phone`;
    const largest = Math.max(text, LARGEST_TEXT);
    await this.resize({ ...PHONE, text });
    yield { title: `On a ${phone} with text at ${text}` };
    if (text < largest) {
      const data = await this.#mediaOf({ ...PHONE, text: largest });
      await this.#do(data, `Timer.run(state); return ''`);
      yield { title: `With text at ${largest}`, faultsOnly: true };
    }
    await this.stop();
    if (isInOwnLanguage) return;
    const { id, names } = await this.#languages();
    if (names.length > 0) this.#undos.push(() => this.#speak(id, `state['stop']()`));
    for (const [index, name] of names.entries()) {
      await this.#speak(id, `state['speak'](${index})`);
      yield { title: `In \`${name}\``, language: name };
      await this.resize({ ...PHONE, text: largest });
      yield { title: `In \`${name}\` on a ${phone} with text at ${largest}`, faultsOnly: true, language: name };
      await this.#undoLast();
    }
    await this.stop();
  }

  async resize(phone) {
    const data = await this.#mediaOf(phone);
    const size = await this.#live.run(this.#app, shrink(phone), { scope: { media: data, mend: await this.#mend() } });
    this.#undos.push(() => this.#do(size.id, `state(); return ''`));
  }

  async stop() {
    while (this.#undos.length > 0) await this.#undoLast();
  }

  async #undoLast() {
    const undo = this.#undos.pop();
    await undo().catch(() => this.#live.find().then(undo)).catch(() => {});
  }

  async #mediaOf(phone) {
    const { id } = await this.#live.run(this.#app, media(phone), { library: this.#library(MEDIA_QUERY), scope: { mend: await this.#mend() } });
    return id;
  }

  #mend() {
    return this.#live.keep(this.#app, MEND.source, MEND).catch(() => this.#live.keep(this.#app, '(Object root) {}'));
  }

  #library(file) {
    return this.#app.libraries.find(({ uri }) => uri === file)?.id;
  }

  async #languages() {
    for (const kind of [EASY, PLAIN]) {
      const library = this.#library(kind.library);
      if (!library) continue;
      const { id: later } = await this.#live.run(this.#app, LATER);
      const { id } = await this.#live.run(this.#app, languages(kind), { library, scope: { later, mend: await this.#mend() } });
      const names = await this.#do(id, `return state['names']`);
      if (names) return { id, names: names.split(',') };
    }
    return { names: [] };
  }

  async #speak(id, action) {
    await this.#do(id, `${action}; return ''`);
    const start = Date.now();
    while ((await this.#do(id, `return '\${state['busy']()}'`)) === 'true' && Date.now() - start < LANGUAGE_WAIT) await sleep(100);
  }

  #do(state, action) {
    return this.#live.evaluate(this.#app, `() { ${action}; }()`, { scope: { state } });
  }
}

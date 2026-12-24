import { setTimeout as sleep } from 'node:timers/promises';

const MAX_WIDGETS = 12;

export class AppRebuilds {
  #live;
  #app;
  #since;

  constructor(live, app) {
    this.#live = live;
    this.#app = app;
  }

  async start() {
    await this.#track(true);
    await sleep(500);
    this.#since = (await this.#live.stream(this.#app, 'Extension')).at(-1)?.timestamp ?? 0;
  }

  async stop() {
    const events = (await this.#live.stream(this.#app, 'Extension')).filter(({ timestamp }) => timestamp > this.#since);
    const { result: files } = await this.#live.ask(this.#app, 'ext.flutter.inspector.widgetLocationIdMap', {});
    await this.#track(false);
    const counts = new Map();
    for (const { extensionData } of events.filter(({ extensionKind }) => extensionKind === 'Flutter.RebuiltWidgets')) {
      for (let at = 0; at < extensionData.events.length; at += 2) {
        const id = extensionData.events[at];
        counts.set(id, (counts.get(id) ?? 0) + extensionData.events[at + 1]);
      }
    }
    const widgets = Object.entries(files).flatMap(([file, { ids, lines, names }]) => {
      const path = this.#live.path(file);
      return path ? ids.flatMap((id, index) => (counts.has(id) ? [{ name: names[index], place: `${path}:${lines[index]}`, times: counts.get(id) }] : [])) : [];
    });
    const most = widgets.sort((a, b) => b.times - a.times);
    return [
      most.length > 0 ? 'Widgets rebuilt meanwhile:' : 'No widget of this project was rebuilt.',
      ...most.slice(0, MAX_WIDGETS).map(({ name, place, times }) => `- ${name}, ${times} ${times === 1 ? 'time' : 'times'} (${place})`),
      ...(most.length > MAX_WIDGETS ? [`…and ${most.length - MAX_WIDGETS} more, no more often than the last.`] : []),
    ].join('\n');
  }

  #track(enabled) {
    return this.#live.ask(this.#app, 'ext.flutter.inspector.trackRebuildDirtyWidgets', { enabled: `${enabled}` });
  }
}

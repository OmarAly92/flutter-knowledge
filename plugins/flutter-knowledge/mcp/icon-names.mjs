import { existsSync, readdirSync } from 'node:fs';
import { join } from 'node:path';
import { packagesOf, readText } from './project.mjs';

const OF_FLUTTER = { MaterialIcons: 'lib/src/material/icons.dart', 'packages/cupertino_icons/CupertinoIcons': 'lib/src/cupertino/icons.dart' };
const PACKAGE = /^packages\/([^/]+)\//;

export class IconNames {
  #root;
  #sources = new Map();
  #names = new Map();

  constructor(root) {
    this.#root = root;
  }

  of(glyph) {
    if (!this.#names.has(glyph)) this.#names.set(glyph, this.#find(glyph));
    return this.#names.get(glyph);
  }

  #find(glyph) {
    const [, code, family] = /^(\w+) (.*)$/.exec(glyph) ?? [];
    if (!family) return '';
    if (!this.#sources.has(family)) this.#sources.set(family, this.#sourcesOf(family));
    const named = new RegExp(`\\b(\\w+)\\s*=\\s*(?:const\\s+)?[\\w.]+\\(\\s*0x0*${code}\\b`, 'i');
    for (const source of this.#sources.get(family)) {
      const [, name] = named.exec(source) ?? [];
      if (name) return name;
    }
    return '';
  }

  #sourcesOf(family) {
    const ofFlutter = OF_FLUTTER[family];
    const owner = ofFlutter ? 'flutter' : PACKAGE.exec(family)?.[1];
    const folder = owner ? packagesOf(this.#root).find(({ name }) => name === owner)?.folder : this.#root;
    if (!folder || !existsSync(join(folder, 'lib'))) return [];
    const files = ofFlutter ? [ofFlutter] : readdirSync(join(folder, 'lib'), { recursive: true }).filter((file) => file.endsWith('.dart')).map((file) => join('lib', file));
    return files.map((file) => readText(folder, file)).filter((source) => source.includes('IconData'));
  }
}

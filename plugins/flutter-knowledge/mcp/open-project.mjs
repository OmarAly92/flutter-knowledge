import { AppLaunch } from './app-launch.mjs';
import { DartServer } from './dart-server.mjs';
import { Journal } from './feedback.mjs';
import { LiveApp } from './live-app.mjs';
import { recordServer } from './project.mjs';
import { SourceCheck } from './source-check.mjs';

export class OpenProject {
  #dart;

  constructor(root, name, harness) {
    this.root = root;
    this.name = name;
    this.launch = new AppLaunch(root, name, (uri) => this.live.follow(uri));
    this.live = new LiveApp(root, { uncaught: (app) => this.launch.uncaught(app), own: () => this.launch.own });
    this.source = new SourceCheck(root);
    this.journal = new Journal(root, harness);
    recordServer(root, true);
  }

  get dart() {
    if (!this.#dart || this.#dart.closed) this.#dart = new DartServer(this.root);
    return this.#dart;
  }

  close() {
    this.live.close();
    this.launch.close();
    this.source.close();
    this.journal.close();
    this.#dart?.close();
    recordServer(this.root, false);
  }
}

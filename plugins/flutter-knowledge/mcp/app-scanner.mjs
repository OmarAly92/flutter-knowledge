import { HeldCalls } from './held-calls.mjs';

export const SCAN = /^scan\s+(.+)$/is;
export const OPENED_AGAIN = 'opened again';
const NO_ACCESS = /^(?:denied|refused|not allowed)$/i;
const CHANNEL = 'dev.steenbakker.mobile_scanner/scanner';
const QR_CODE = 256;
const TEXT = 7;
const CAMERA = `<String, Object?>{
  'textureId': 1 << 40,
  'size': <String, Object?>{'width': 1080.0, 'height': 1920.0},
  'cameraDirection': 1,
  'numberOfCameras': 1,
  'currentTorchState': 0,
  'initialDeviceOrientation': 'PORTRAIT_UP',
  'naturalDeviceOrientation': 'PORTRAIT_UP',
  'handlesCropAndRotation': true,
  'sensorOrientation': 90,
}`;
const REFUSED = 'const MobileScannerException(errorCode: MobileScannerErrorCode.permissionDenied)';
const START_AGAIN = `() {
  final refused = <dynamic>[];
  void visit(Element element) {
    if (element is StatefulElement && element.widget.runtimeType.toString() == 'MobileScanner') {
      final dynamic controller = (element.state as dynamic).controller;
      if (controller.value.error != null && controller.value.isRunning != true) refused.add(controller);
    }
    element.visitChildren(visit);
  }
  visit(WidgetsBinding.instance.rootElement!);
  for (final controller in refused) Timer.run(() => controller.start().catchError((Object _) {}));
  return refused.isEmpty ? '' : 'again';
}()`;
const KIND = {
  step: SCAN,
  channel: `${CHANNEL}/method`,
  handle: 'MethodChannelMobileScanner().methodChannel',
  library: 'package:mobile_scanner/src/method_channel/mobile_scanner_method_channel.dart',
  platform: 'MobileScannerPlatform',
  own: 'MethodChannelMobileScanner',
  none: 'no scanner of `mobile_scanner` is open at this point.',
};

const choiceOf = (step) => SCAN.exec(step)[1].trim();

const isDenied = (step) => NO_ACCESS.test(choiceOf(step));

export class AppScanner extends HeldCalls {
  #live;
  #app;
  #messages;
  #refuses = false;
  #asked = false;
  #isOpen = false;

  constructor(live, app, messages) {
    super(live, app, KIND);
    this.#live = live;
    this.#app = app;
    this.#messages = messages;
  }

  async start(steps) {
    if (steps) this.#refuses = isDenied(steps.find((step) => SCAN.test(step)));
    this.#asked = false;
    this.#isOpen = false;
    if (this.library(KIND.library)) await super.start();
  }

  plain(call) {
    if (call === 'state') return '1';
    return call === 'start' ? CAMERA : 'null';
  }

  async take(step) {
    const wasRefused = this.#refuses && this.#asked;
    this.#refuses = isDenied(step);
    this.#asked = false;
    if (this.#refuses) return wasRefused;
    if ((await this.#live.evaluate(this.#app, START_AGAIN)) !== 'again') return this.#scan(step);
    this.#isOpen = false;
    this.keep(step);
    return OPENED_AGAIN;
  }

  async answer(held) {
    const calls = this.own(held);
    this.#asked ||= calls.includes('state');
    if (this.#refuses && calls.includes('state')) {
      this.next();
      await this.fail(calls, REFUSED, this.library(KIND.library));
      return true;
    }
    if (await super.answer(held)) {
      this.#isOpen ||= calls.includes('start');
      return true;
    }
    return this.#isOpen && !this.#refuses && this.unused.length > 0 && this.#scan(this.next());
  }

  #scan(step) {
    const code = choiceOf(step);
    return this.#messages.send(`${CHANNEL}/event`, '', { name: 'barcode', data: [{ rawValue: code, displayValue: code, format: QR_CODE, type: TEXT }] });
  }
}

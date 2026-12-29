import { HeldCalls } from './held-calls.mjs';
import { Refusal } from './refusal.mjs';

export const FACE = /^(face(?:\s*id)?|finger(?:print)?|touch\s*id|biometrics?)(?:\s+(.+))?$/i;
const RIGHT = /^(?:ok|yes|right|match(?:es|ing)?|recogni[sz]ed)$/i;
const WRONG = /^(?:no|wrong|cancel(?:led)?|denied|none|not recogni[sz]ed)$/i;
const FORM = '`face ok` for a user that the phone recognises, or `face no` for one who cancels';
const PLATFORM = 'package:local_auth_platform_interface/default_method_channel_platform.dart';
const ERRORS = 'package:local_auth_platform_interface/types/auth_exception.dart';
const KIND = {
  step: FACE,
  channel: 'plugins.flutter.io/local_auth',
  library: PLATFORM,
  platform: 'LocalAuthPlatform',
  own: 'DefaultLocalAuthPlatform',
  plain: { getAvailableBiometrics: "<String>['face', 'fingerprint']", isDeviceSupported: 'true', stopAuthentication: 'true' },
  none: 'the app asks for no face or fingerprint at this point.',
  missing: 'only a check that the app asks for with `local_auth` can be answered here, and this app does not use it.',
};

export class AppFace extends HeldCalls {
  constructor(live, app) {
    super(live, app, KIND);
  }

  async give(step, calls) {
    const [, , choice = 'ok'] = FACE.exec(step);
    if (RIGHT.test(choice)) return this.reply(calls, 'true');
    if (!WRONG.test(choice)) throw new Refusal(`write ${FORM}.`);
    if (!this.library(ERRORS)) return this.reply(calls, 'false');
    return this.fail(calls, 'const LocalAuthException(code: LocalAuthExceptionCode.userCanceled)', this.library(PLATFORM));
  }
}

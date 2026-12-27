import 'package:dio/dio.dart';
import 'package:easy_localization/easy_localization.dart';
import 'package:flutter/widgets.dart';
import 'package:<app>/app_injection.dart';
import 'package:<app>/core/data/cache/cache_helper.dart';
import 'package:<app>/core/di/injection.dart';
import 'package:<app>/core/helpers/app_assets.dart';
import 'package:<app>/core/l10n/app_locales.dart';
import 'package:<app>/core/l10n/locale_keys.g.dart';
import 'package:<app>/core/services/network/network_status.dart';
import 'package:<app>/core/theme/skin/loading/skin_registry.dart';
import 'package:<app>/my_app.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:talker/talker.dart';

import 'server.dart';

Object? replyOf(Object? data) => {'status': true, 'data': data};

Object? refusalOf(String message, [String? code]) => {
  'status': false,
  'message': message,
  'code': code,
};

String get noConnection => LocaleKeys.noNetwork.tr();

String get tryAgain => LocaleKeys.retry.tr();

Locale? get otherLanguage => AppLocales.ar;

Future<void> startApp(FakeServer server, Map<String, Object> saved) async {
  SharedPreferences.setMockInitialValues(saved);
  await CacheHelper.init();
  EasyLocalization.logger.enableBuildModes = [];
  await EasyLocalization.ensureInitialized();
  await sl.reset();
  registerAppDependencies();
  await _replace<Talker>(Talker(settings: TalkerSettings(enabled: false)));
  await _replace<NetworkStatus>(_Connection(server));
  sl<Dio>().httpClientAdapter = server;
  await sl<SkinRegistry>().load();
}

Widget theApp(Locale? locale) => EasyLocalization(
  supportedLocales: AppLocales.supported,
  startLocale: locale ?? AppLocales.en,
  saveLocale: false,
  path: AppAssets.translations,
  fallbackLocale: AppLocales.en,
  ignorePluralRules: false,
  child: const MyApp(),
);

Future<void> _replace<T extends Object>(T standIn) async {
  await sl.unregister<T>();
  sl.registerSingleton<T>(standIn);
}

class _Connection implements NetworkStatus {
  _Connection(this._server);

  final FakeServer _server;

  @override
  Future<bool> get isConnected => _server.isReached;

  @override
  Stream<bool> get onConnectivityChanged => const Stream.empty();
}

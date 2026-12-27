import 'package:core_reference_check/start/core/di/injection.dart';
import 'package:core_reference_check/start/core/services/network/network_status.dart';
import 'package:core_reference_check/start/core/theme/skin/loading/skin_registry.dart';
import 'package:dio/dio.dart';
import 'package:talker/talker.dart';

void registerAppDependencies() {
  sl
    ..registerLazySingleton<Talker>(Talker.new)
    ..registerLazySingleton<NetworkStatus>(NoNetwork.new)
    ..registerLazySingleton<SkinRegistry>(SkinRegistry.new)
    ..registerLazySingleton<Dio>(
      () => Dio(BaseOptions(baseUrl: 'https://library.example')),
    );
}

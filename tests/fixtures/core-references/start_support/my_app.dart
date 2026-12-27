import 'dart:async';

import 'package:core_reference_check/start/core/data/cache/cache_helper.dart';
import 'package:core_reference_check/start/core/di/injection.dart';
import 'package:core_reference_check/start/core/l10n/locale_keys.g.dart';
import 'package:core_reference_check/start/core/services/network/network_status.dart';
import 'package:core_reference_check/start/core/theme/skin/loading/skin_registry.dart';
import 'package:dio/dio.dart';
import 'package:easy_localization/easy_localization.dart';
import 'package:flutter/material.dart';

class MyApp extends StatelessWidget {
  const MyApp({super.key});

  @override
  Widget build(BuildContext context) => WidgetsApp(
    color: sl<SkinRegistry>().theme.primaryColor,
    locale: context.locale,
    supportedLocales: context.supportedLocales,
    localizationsDelegates: context.localizationDelegates,
    pageRouteBuilder: <T>(settings, builder) =>
        MaterialPageRoute<T>(settings: settings, builder: builder),
    home: Theme(
      data: sl<SkinRegistry>().theme,
      child: const Material(child: SafeArea(child: NoticeBody())),
    ),
  );
}

class NoticeBody extends StatefulWidget {
  const NoticeBody({super.key});

  @override
  State<NoticeBody> createState() => _NoticeBodyState();
}

class _NoticeBodyState extends State<NoticeBody> {
  String? _notice;
  String? _problem;

  @override
  void initState() {
    super.initState();
    unawaited(_load());
  }

  Future<void> _load() async {
    setState(() => _problem = null);
    try {
      if (!await sl<NetworkStatus>().isConnected) return;
      final reply = await sl<Dio>().get<Map<String, dynamic>>('/notice');
      final data = reply.data!['data'] as Map<String, dynamic>;
      if (mounted) setState(() => _notice = data['text'] as String);
    } on DioException catch (error) {
      final said = error.response?.data;
      final problem = said is Map ? said['message'] : LocaleKeys.noNetwork.tr();
      if (mounted) setState(() => _problem = '$problem');
    }
  }

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.start,
    children: [
      Text(LocaleKeys.hello.tr(namedArgs: {'name': CacheHelper.name ?? '-'})),
      if (_problem case final problem?) ...[
        Text(problem),
        TextButton(
          onPressed: () => unawaited(_load()),
          child: Text(LocaleKeys.retry.tr()),
        ),
      ] else if (_notice case final notice?)
        Text(notice)
      else
        const CircularProgressIndicator(),
    ],
  );
}

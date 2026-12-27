import 'package:core_reference_check/club_app.dart';
import 'package:core_reference_check/feature/loans/logic/loans_cubit.dart'
    as loans;
import 'package:core_reference_check/habits_app.dart';
import 'package:core_reference_check/loans_app.dart' as app;
import 'package:core_reference_check/orders_app.dart';
import 'package:core_reference_check/parcels_app.dart';
import 'package:core_reference_check/ticks.dart';
import 'package:dio/dio.dart';
import 'package:flutter/widgets.dart';

import 'server.dart';

Object? replyOf(Object? data) => {'data': data};

Object? refusalOf(String message, [String? code]) => {
  'message': message,
  'code': code,
};

String get noConnection => loans.noConnection;

String get tryAgain => app.tryAgain;

Locale? otherLanguage;

final _dio = Dio(BaseOptions(baseUrl: 'https://library.example'));

Future<void> startApp(FakeServer server, Map<String, Object> saved) async {
  loans.fault = '${saved['fault'] ?? ''}';
  isConnected = () => server.isReached;
  _dio.httpClientAdapter = server;
}

Widget theApp(Locale? locale) => switch (loans.fault) {
  'ticks' => const TicksApp(),
  final fault when fault.startsWith('says ') => WordsApp(
    words: fault.substring(5).split('|'),
  ),
  final fault when fault.startsWith('club') => ClubApp(dio: _dio),
  final fault when fault.startsWith('parcels') => ParcelsApp(
    dio: _dio,
    fault: fault,
    locale: locale,
  ),
  final fault when fault.startsWith('orders') => OrdersApp(
    dio: _dio,
    fault: fault,
  ),
  final fault when fault.startsWith('habits') => HabitsApp(
    dio: _dio,
    fault: fault,
  ),
  _ => app.LoansApp(dio: _dio),
};

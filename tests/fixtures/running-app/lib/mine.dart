import 'package:dio/dio.dart';
import 'package:flutter/material.dart';

final api = Dio(BaseOptions(baseUrl: const String.fromEnvironment('SERVER')))
  ..interceptors.add(
    InterceptorsWrapper(
      onRequest: (options, handler) {
        options.extra['sent'] = true;
        handler.next(options);
      },
      onResponse: (response, handler) {
        final sent = response.requestOptions.extra['sent'] as bool;
        if (sent) handler.next(response);
      },
      onError: (error, handler) {
        final sent = error.requestOptions.extra['sent'] as bool;
        if (sent) handler.next(error);
      },
    ),
  );

class MineScreen extends StatefulWidget {
  const MineScreen({super.key});

  @override
  State<MineScreen> createState() => _MineScreenState();
}

class _MineScreenState extends State<MineScreen> {
  List<Object?>? trips;
  String booking = 'Not booked';
  String? problem;
  RequestOptions? failed;

  @override
  void initState() {
    super.initState();
    load();
  }

  Future<void> load() async {
    setState(() => trips = problem = null);
    try {
      final response = await api.get<Map<String, dynamic>>(
        '/mine',
        queryParameters: {'page': 1},
      );
      setState(() => trips = response.data!['data'] as List<Object?>);
    } on DioException catch (error) {
      setState(() => problem = reason(error));
    } catch (error, stack) {
      FlutterError.reportError(
        FlutterErrorDetails(exception: error, stack: stack),
      );
    }
  }

  Future<void> book(Future<Object?> Function() send) async {
    setState(() => booking = 'Booking');
    try {
      await send();
      setState(() => booking = 'Booked');
    } on DioException catch (error) {
      failed = error.requestOptions;
      if (!mounted) return;
      setState(() => booking = 'Not booked');
      ScaffoldMessenger.of(
        context,
      ).showSnackBar(SnackBar(content: Text(reason(error))));
    }
  }

  String reason(DioException error) => switch (error.response?.data) {
    {'message': final String message} => message,
    _ => error.type.name,
  };

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('My trips')),
      body: Column(
        children: [
          if (problem case final problem?)
            Text('Failed: $problem')
          else if (trips case final trips?)
            Text(trips.isEmpty ? 'No trips yet' : '${trips.length} trips')
          else
            const CircularProgressIndicator(),
          Text(booking),
          TextButton(onPressed: load, child: const Text('Again')),
          TextButton(
            onPressed: () => book(
              () => api.post<Object?>('/mine/7/book', data: {'tickets': 2}),
            ),
            child: const Text('Book'),
          ),
          TextButton(
            onPressed: () => book(() => api.fetch<Object?>(failed!)),
            child: const Text('Resend'),
          ),
        ],
      ),
    );
  }
}

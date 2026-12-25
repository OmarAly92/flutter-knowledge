import 'dart:async';

import 'package:dio/dio.dart';
import 'package:flutter/material.dart';

import 'mine.dart';

class StopsScreen extends StatefulWidget {
  const StopsScreen({super.key});

  @override
  State<StopsScreen> createState() => _StopsScreenState();
}

class _StopsScreenState extends State<StopsScreen> {
  Timer? pause;
  String kind = 'Bus';
  String typed = '';
  String found = 'Type a stop';

  void search(String text) {
    typed = text;
    pause?.cancel();
    if (text.isEmpty) return setState(() => found = 'Type a stop');
    pause = Timer(const Duration(milliseconds: 400), load);
  }

  void choose(String wanted) {
    if (wanted == kind) return;
    kind = wanted;
    load();
  }

  Future<void> load() async {
    setState(() => found = 'Searching');
    try {
      final response = await api.get<Map<String, dynamic>>(
        '/stops',
        queryParameters: {'query': typed, 'kind': kind},
      );
      final stops = response.data!['data'] as List<Object?>;
      setState(
        () => found = stops.isEmpty ? 'No stops' : '${stops.length} stops',
      );
    } on DioException catch (error) {
      setState(() => found = 'Failed: ${error.type.name}');
    }
  }

  @override
  void dispose() {
    pause?.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: Column(
        children: [
          TextField(
            onChanged: search,
            decoration: const InputDecoration(hintText: 'Find a stop'),
          ),
          Wrap(
            children: [
              for (final wanted in ['Bus', 'Metro'])
                ChoiceChip(
                  label: Text(wanted),
                  selected: wanted == kind,
                  onSelected: (_) => choose(wanted),
                ),
            ],
          ),
          Text(found),
        ],
      ),
    );
  }
}

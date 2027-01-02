import 'dart:convert';
import 'dart:io';
import 'dart:isolate';

import 'package:dio/dio.dart';
import 'package:flutter/material.dart';

const _server = String.fromEnvironment('SERVER');
final _client = Dio(BaseOptions(baseUrl: _server));
final _kept = File(
  '${Directory.systemTemp.path}/running_app_notes_${Uri.parse(_server).port}.json',
);

Future<void> share() async {
  try {
    final request = await HttpClient().postUrl(Uri.parse('$_server/shares'));
    await (await request.close()).drain<void>();
  } on SocketException {
    return;
  }
}

Future<bool> leaveNote(String text) async {
  try {
    final request = await HttpClient().postUrl(Uri.parse('$_server/notes'));
    request.write(jsonEncode({'text': text}));
    await (await request.close()).drain<void>();
    return true;
  } on SocketException {
    _kept.writeAsStringSync(jsonEncode([...waiting, text]));
    return false;
  }
}

List<Object?> get waiting => _kept.existsSync()
    ? jsonDecode(_kept.readAsStringSync()) as List<Object?>
    : const [];

Future<void> sendWaiting() async {
  await Isolate.run(() => 'warm');
  final notes = waiting;
  if (_kept.existsSync()) _kept.deleteSync();
  for (final note in notes) {
    await leaveNote('$note');
  }
}

class NotesScreen extends StatefulWidget {
  const NotesScreen({super.key});

  @override
  State<NotesScreen> createState() => _NotesScreenState();
}

class _NotesScreenState extends State<NotesScreen> {
  String told = 'No note yet';

  Future<void> leave() async {
    final isSent = await leaveNote('Quiet car');
    if (mounted) setState(() => told = isSent ? 'Sent' : 'Sent later');
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: Column(
        children: [
          Text(told),
          TextButton(onPressed: leave, child: const Text('Leave a note')),
          TextButton(
            onPressed: () => Isolate.run(share),
            child: const Text('Share it'),
          ),
        ],
      ),
    );
  }
}

class MeScreen extends StatefulWidget {
  const MeScreen({super.key});

  @override
  State<MeScreen> createState() => _MeScreenState();
}

class _MeScreenState extends State<MeScreen> {
  static String token = 'old';
  String name = 'Nobody yet';

  Future<String> ask() async {
    final reply = await _client.get<Map<String, dynamic>>(
      '/me',
      options: Options(headers: {'authorization': 'Bearer $token'}),
    );
    return reply.data!['name'] as String;
  }

  Future<void> load() async {
    try {
      final found = await ask().catchError((Object _) async {
        final reply = await Dio().post<Map<String, dynamic>>(
          '$_server/session/extend',
          data: {'refresh_token': 'good'},
        );
        token = reply.data!['token'] as String;
        return ask();
      });
      if (mounted) setState(() => name = found);
    } on DioException {
      if (mounted) setState(() => name = 'Signed out');
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: Column(
        children: [
          Text(name),
          TextButton(onPressed: load, child: const Text('Load me')),
        ],
      ),
    );
  }
}

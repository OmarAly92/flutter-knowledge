import 'dart:async';

import 'package:flutter/material.dart';

import 'mine.dart';

typedef Room = Map<String, dynamic>;

class RoomsScreen extends StatefulWidget {
  const RoomsScreen({super.key});

  @override
  State<RoomsScreen> createState() => _RoomsScreenState();
}

class _RoomsScreenState extends State<RoomsScreen> {
  List<Room> rooms = const [];
  Timer? following;

  @override
  void initState() {
    super.initState();
    load();
  }

  Future<void> load() async {
    final response = await api.get<Map<String, dynamic>>('/rooms');
    if (!mounted) return;
    setState(() => rooms = (response.data!['data'] as List<Object?>).cast());
  }

  void follow() => following = Timer.periodic(
    const Duration(milliseconds: 1500),
    (_) => load(),
  );

  @override
  void dispose() {
    following?.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: Column(
        children: [
          TextButton(onPressed: load, child: const Text('Reload')),
          TextButton(onPressed: follow, child: const Text('Follow')),
          for (final room in rooms)
            ListTile(
              title: Text(room['name'] as String),
              subtitle: Text('${room['beds']} beds'),
              onTap: () => Navigator.of(context).push(
                MaterialPageRoute<void>(builder: (_) => EditRoomScreen(room)),
              ),
            ),
        ],
      ),
    );
  }
}

class EditRoomScreen extends StatefulWidget {
  const EditRoomScreen(this.room, {super.key});

  final Room room;

  @override
  State<EditRoomScreen> createState() => _EditRoomScreenState();
}

class _EditRoomScreenState extends State<EditRoomScreen> {
  final beds = TextEditingController();
  final rent = TextEditingController();

  @override
  void dispose() {
    beds.dispose();
    rent.dispose();
    super.dispose();
  }

  Future<void> save() async {
    await api.patch<Object?>(
      '/rooms/${widget.room['id']}',
      data: {
        'beds': int.parse(beds.text),
        'rent': int.parse(rent.text.replaceAll('.', '')),
      },
    );
    if (mounted) Navigator.of(context).pop();
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: Column(
        children: [
          TextField(
            controller: beds,
            decoration: const InputDecoration(labelText: 'Beds'),
          ),
          TextField(
            controller: rent,
            decoration: const InputDecoration(labelText: 'Rent'),
          ),
          TextButton(onPressed: save, child: const Text('Save')),
        ],
      ),
    );
  }
}

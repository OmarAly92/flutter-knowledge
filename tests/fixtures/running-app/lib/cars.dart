import 'dart:async';

import 'package:flutter/material.dart';

import 'mine.dart';

typedef Car = Map<String, dynamic>;

class CarsScreen extends StatefulWidget {
  const CarsScreen({super.key});

  @override
  State<CarsScreen> createState() => _CarsScreenState();
}

class _CarsScreenState extends State<CarsScreen> {
  List<Car> cars = const [];
  Timer? following;

  @override
  void initState() {
    super.initState();
    load();
  }

  Future<void> load() async {
    final response = await api.get<Map<String, dynamic>>('/cars');
    if (!mounted) return;
    setState(() => cars = (response.data!['data'] as List<Object?>).cast());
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
          for (final car in cars)
            ListTile(
              title: Text(car['name'] as String),
              subtitle: Text('${car['seats']} seats'),
              onTap: () => Navigator.of(context).push(
                MaterialPageRoute<void>(builder: (_) => EditCarScreen(car)),
              ),
            ),
        ],
      ),
    );
  }
}

class EditCarScreen extends StatefulWidget {
  const EditCarScreen(this.car, {super.key});

  final Car car;

  @override
  State<EditCarScreen> createState() => _EditCarScreenState();
}

class _EditCarScreenState extends State<EditCarScreen> {
  final seats = TextEditingController();
  final load = TextEditingController();

  @override
  void dispose() {
    seats.dispose();
    load.dispose();
    super.dispose();
  }

  Future<void> save() async {
    await api.patch<Object?>(
      '/cars/${widget.car['id']}',
      data: {
        'seats': int.parse(seats.text),
        'load': int.parse(load.text.replaceAll('.', '')),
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
            controller: seats,
            decoration: const InputDecoration(labelText: 'Seats'),
          ),
          TextField(
            controller: load,
            decoration: const InputDecoration(labelText: 'Load'),
          ),
          TextButton(onPressed: save, child: const Text('Save')),
        ],
      ),
    );
  }
}

import 'package:flutter/material.dart';

class WordsApp extends StatelessWidget {
  const WordsApp({required this.words, super.key});

  final List<String> words;

  @override
  Widget build(BuildContext context) => MaterialApp(
    home: Scaffold(
      body: ListView(children: [for (final word in words) Text(word)]),
    ),
  );
}

class TicksApp extends StatefulWidget {
  const TicksApp({super.key});

  @override
  State<TicksApp> createState() => _TicksAppState();
}

class _TicksAppState extends State<TicksApp> {
  bool _milk = false;
  bool _wifi = false;
  bool _lone = false;
  String _color = 'Blue';
  int _taps = 0;
  bool _isCopied = false;

  Future<void> _copies() async {
    setState(() => _isCopied = true);
    await Future<void>.delayed(const Duration(seconds: 2));
    if (mounted) setState(() => _isCopied = false);
  }

  @override
  Widget build(BuildContext context) => MaterialApp(
    home: Scaffold(
      body: ListView(
        children: [
          CheckboxListTile(
            title: const Text('Milk'),
            value: _milk,
            onChanged: (value) => setState(() => _milk = value!),
          ),
          SwitchListTile(
            title: const Text('Wifi'),
            value: _wifi,
            onChanged: (value) => setState(() => _wifi = value),
          ),
          RadioGroup<String>(
            groupValue: _color,
            onChanged: (value) => setState(() => _color = value!),
            child: const Column(
              children: [
                RadioListTile<String>(title: Text('Red'), value: 'Red'),
                RadioListTile<String>(title: Text('Blue'), value: 'Blue'),
              ],
            ),
          ),
          ListTile(
            title: const Text('Plain'),
            subtitle: Text('$_taps'),
            onTap: () => setState(() => _taps++),
          ),
          ListTile(
            title: const Text('Code'),
            trailing: Icon(_isCopied ? Icons.check : Icons.copy),
            onTap: _copies,
          ),
          Checkbox(
            key: const ValueKey('lone'),
            semanticLabel: 'Lone',
            value: _lone,
            onChanged: (value) => setState(() => _lone = value!),
          ),
          const SizedBox(height: 1200),
          const TextField(decoration: InputDecoration(labelText: 'Note')),
        ],
      ),
    ),
  );
}

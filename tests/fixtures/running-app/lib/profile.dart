import 'package:flutter/material.dart' hide UiKitView;

const anchor = '\u200b';

class ProfileScreen extends StatefulWidget {
  const ProfileScreen({super.key});

  @override
  State<ProfileScreen> createState() => _ProfileScreenState();
}

class _ProfileScreenState extends State<ProfileScreen> {
  final day = TextEditingController(text: anchor);
  final month = TextEditingController(text: anchor);
  final name = TextEditingController();
  String status = 'Not sent';
  int submits = 0;
  int tab = 0;

  @override
  void dispose() {
    day.dispose();
    month.dispose();
    name.dispose();
    super.dispose();
  }

  void send() {
    final isFilled = [
      day,
      month,
      name,
    ].every((field) => field.text.replaceAll(anchor, '').isNotEmpty);
    submits += 1;
    setState(() => status = isFilled ? 'Sent with $submits' : 'Fill all');
  }

  void sendLater() {
    setState(() => status = 'Sending');
    Future<void>.delayed(
      const Duration(milliseconds: 600),
      () => setState(() => status = 'Sent later'),
    );
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: Column(
        children: [
          DatePart(hint: 'DD', controller: day),
          DatePart(hint: 'MM', controller: month),
          TextField(controller: name),
          Text(status),
          TextButton(onPressed: send, child: const Text('Send')),
          TextButton(onPressed: sendLater, child: const Text('Send later')),
          TextButton(
            onPressed: () => Navigator.of(
              context,
            ).push(MaterialPageRoute<void>(builder: (_) => const BikeScreen())),
            child: const Text('My bike'),
          ),
          TextButton(
            onPressed: () => showModalBottomSheet<void>(
              context: context,
              builder: (_) => const TextField(
                decoration: InputDecoration(labelText: 'Seller'),
              ),
            ),
            child: const Text('Add a seller'),
          ),
          if (tab == 1) const SizedBox(height: 40, child: NoPicture()),
          SizedBox(
            height: 60,
            child: PhoneBar(
              labels: const ['Home', 'Account'],
              currentIndex: tab,
              onTap: (index) => setState(() => tab = index),
            ),
          ),
        ],
      ),
    );
  }
}

class BikeScreen extends StatelessWidget {
  const BikeScreen({super.key});

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Bike')),
      body: ListView(
        children: const [
          Text('Brand'),
          TextField(),
          SizedBox(height: 1500),
          Text('Gears'),
          TextField(),
          Text('We print your frame number on the ticket'),
          TextField(decoration: InputDecoration(hintText: 'Red')),
          Text('Frame number'),
          TextField(decoration: InputDecoration(hintText: 'ABC 123')),
        ],
      ),
    );
  }
}

class DatePart extends StatelessWidget {
  const DatePart({super.key, required this.hint, required this.controller});

  final String hint;
  final TextEditingController controller;

  @override
  Widget build(BuildContext context) {
    return Semantics(
      label: hint,
      child: Stack(
        children: [
          TextField(controller: controller),
          Positioned.fill(
            child: IgnorePointer(
              child: ValueListenableBuilder(
                valueListenable: controller,
                builder: (_, value, _) =>
                    value.text.replaceAll(anchor, '').isEmpty
                    ? Text(hint)
                    : const SizedBox.shrink(),
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class NoPicture extends StatelessWidget {
  const NoPicture({super.key});

  @override
  Widget build(BuildContext context) =>
      throw StateError('No picture was chosen');
}

class PhoneBar extends StatelessWidget {
  const PhoneBar({
    super.key,
    required this.labels,
    required this.currentIndex,
    required this.onTap,
  });

  final List<String> labels;
  final int currentIndex;
  final ValueChanged<int> onTap;

  @override
  Widget build(BuildContext context) => const UiKitView(viewType: 'phone_bar');
}

class UiKitView extends StatelessWidget {
  const UiKitView({super.key, required this.viewType});

  final String viewType;

  @override
  Widget build(BuildContext context) => const SizedBox.expand();
}

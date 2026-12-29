import 'package:flutter/material.dart';

const seats = ['A1', 'A2', 'A3', 'A4'];
const classes = ['Economy', 'Business', 'First'];

class SeatsScreen extends StatefulWidget {
  const SeatsScreen({super.key});

  @override
  State<SeatsScreen> createState() => _SeatsScreenState();
}

class _SeatsScreenState extends State<SeatsScreen>
    with SingleTickerProviderStateMixin {
  late final glow = AnimationController(
    vsync: this,
    duration: const Duration(seconds: 1),
  )..repeat(reverse: true);
  String seat = seats.first;
  String travelClass = classes.first;
  String status = 'Nothing yet';

  @override
  void dispose() {
    glow.dispose();
    super.dispose();
  }

  void openNotice() {
    showDialog<void>(
      context: context,
      builder: (dialog) => Center(
        child: Material(
          child: SizedBox(
            width: 280,
            height: 160,
            child: OverflowBox(
              alignment: Alignment.topLeft,
              maxHeight: 320,
              child: Column(
                children: [
                  const SizedBox(height: 90, child: Text('New timetable')),
                  TextButton(
                    onPressed: Navigator.of(dialog).pop,
                    child: const Text('Read on'),
                  ),
                  const SizedBox(height: 90),
                  TextButton(
                    onPressed: Navigator.of(dialog).pop,
                    child: const Text('Not now'),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: Column(
        children: [
          Text('Seat $seat'),
          Row(
            children: [
              for (final name in seats)
                GestureDetector(
                  onTap: () => setState(() => seat = name),
                  child: Container(
                    padding: const EdgeInsets.all(12),
                    color: name == seat ? Colors.teal : Colors.white,
                    child: Text(name),
                  ),
                ),
            ],
          ),
          FadeTransition(opacity: glow, child: const Text('Selling fast')),
          DropdownButton<String>(
            value: travelClass,
            onChanged: (value) => setState(() => travelClass = value!),
            items: [
              for (final name in classes)
                DropdownMenuItem(value: name, child: Text(name)),
            ],
          ),
          TextButton(
            onPressed: () => setState(() => status = 'Hidden pressed'),
            child: const Text('Under the menu'),
          ),
          Text(status),
          SizedBox(
            width: 300,
            height: 64,
            child: Stack(
              children: [
                Positioned.fill(
                  child: ElevatedButton(
                    onPressed: () => setState(() => status = 'Booked'),
                    child: const Text('Book it'),
                  ),
                ),
                Positioned(
                  left: 90,
                  right: 0,
                  top: 0,
                  bottom: 0,
                  child: GestureDetector(
                    onTap: () => setState(() => status = 'Advert'),
                    child: Container(
                      color: Colors.amber,
                      alignment: Alignment.center,
                      child: const Text('Advert'),
                    ),
                  ),
                ),
              ],
            ),
          ),
          TextButton(
            onPressed: () => ScaffoldMessenger.of(context).showSnackBar(
              const SnackBar(
                duration: Duration(milliseconds: 500),
                content: Text('Held for you'),
              ),
            ),
            child: const Text('Hold a seat'),
          ),
          TextButton(onPressed: openNotice, child: const Text('News')),
          const Spacer(),
          Stack(
            children: [
              LayerBar(onTap: (name) => setState(() => status = name)),
              Positioned.fill(
                child: ClipRect(
                  clipper: FirstHalf(),
                  child: LayerBar(
                    onTap: (name) => setState(() => status = name),
                  ),
                ),
              ),
            ],
          ),
        ],
      ),
    );
  }
}

class LayerBar extends StatelessWidget {
  const LayerBar({super.key, required this.onTap});

  final ValueChanged<String> onTap;

  @override
  Widget build(BuildContext context) {
    return Row(
      children: [
        for (final name in const ['Map', 'List'])
          Expanded(
            child: GestureDetector(
              behavior: HitTestBehavior.opaque,
              onTap: () => onTap('$name opened'),
              child: SizedBox(height: 48, child: Center(child: Text(name))),
            ),
          ),
      ],
    );
  }
}

class FirstHalf extends CustomClipper<Rect> {
  @override
  Rect getClip(Size size) => Offset.zero & Size(size.width / 2, size.height);

  @override
  bool shouldReclip(FirstHalf oldClipper) => false;
}

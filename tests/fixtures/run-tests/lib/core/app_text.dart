import 'package:flutter/widgets.dart';

class AppText extends StatelessWidget {
  const AppText(this.text, {super.key, this.size = 16});

  final String text;
  final double size;

  @override
  Widget build(BuildContext context) => Text(
    text,
    style: TextStyle(fontSize: size, color: const Color(0xFF1B1B1F)),
  );
}

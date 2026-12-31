import 'package:flutter/widgets.dart';
import 'package:tested_app/core/app_text.dart';

class TripCard extends StatelessWidget {
  const TripCard({required this.city, super.key});

  final String city;

  @override
  Widget build(BuildContext context) => Container(
    margin: const EdgeInsets.all(8),
    padding: const EdgeInsets.all(12),
    decoration: BoxDecoration(
      color: const Color(0xFFE8DEF8),
      borderRadius: BorderRadius.circular(8),
    ),
    child: AppText(city),
  );
}

import 'package:flutter/material.dart';
import 'package:tested_app/core/app_text.dart';
import 'package:tested_app/feature/trips/trip_card.dart';

class TripsPage extends StatelessWidget {
  const TripsPage({required this.cities, super.key});

  final List<String> cities;

  @override
  Widget build(BuildContext context) => Scaffold(
    body: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        const AppText('Trips', size: 24),
        for (final city in cities) TripCard(city: city),
      ],
    ),
  );
}

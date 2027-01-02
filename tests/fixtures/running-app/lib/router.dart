import 'package:easy_localization/easy_localization.dart';
import 'package:flutter/material.dart' hide RangeSlider;

import 'loaders.dart';
import 'rooms.dart';
import 'choice.dart';
import 'notes.dart';
import 'tours.dart';
import 'stats.dart';
import 'talk.dart';

Route<void>? makeRoute(RouteSettings settings) {
  switch (settings.name) {
    case 'meal-screen':
      final choice = settings.arguments as MealChoice;
      return MaterialPageRoute(
        builder: (_) => MealScreen(name: '${choice.name}${choice.portion}'),
      );
    case 'late-meal-screen':
      return MaterialPageRoute(
        builder: (_) => MealScreen(name: settings.arguments as String),
      );
    case 'talk-screen':
      return MaterialPageRoute(builder: (_) => const TalkScreen());
    case 'loaders-screen':
      return MaterialPageRoute(builder: (_) => const LoadersScreen());
    case 'bones-screen':
      return MaterialPageRoute(builder: (_) => const BonesScreen());
    case 'rooms-screen':
      return MaterialPageRoute(builder: (_) => const RoomsScreen());
    case 'stats-screen':
      return MaterialPageRoute(builder: (_) => const StatsScreen());
    case 'tours-screen':
      return MaterialPageRoute(builder: (_) => const ToursScreen());
    case 'range-screen':
      return MaterialPageRoute(
        builder: (_) => const Scaffold(body: RangeSlider(from: 3, to: 7)),
      );
    case 'laps-screen':
      return MaterialPageRoute(builder: (_) => const LapsScreen());
    case 'lists-screen':
      return MaterialPageRoute(builder: (_) => const ListsScreen());
    case 'notes-screen':
      return MaterialPageRoute(builder: (_) => const NotesScreen());
    case 'me-screen':
      return MaterialPageRoute(builder: (_) => const MeScreen());
    case 'words-screen':
      return MaterialPageRoute(builder: (_) => const WordsScreen());
  }
  return null;
}

class MealScreen extends StatelessWidget {
  const MealScreen({required this.name, super.key});

  final String name;

  @override
  Widget build(BuildContext context) {
    return Scaffold(body: Center(child: Text('Meal: $name')));
  }
}

class WordsScreen extends StatelessWidget {
  const WordsScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final other = context.locale.languageCode == 'en' ? 'ar' : 'en';
    return Scaffold(
      body: Center(
        child: TextButton(
          onPressed: () => context.setLocale(Locale(other)),
          child: Text('nobody'.tr()),
        ),
      ),
    );
  }
}

class LapsScreen extends StatelessWidget {
  const LapsScreen({super.key});

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: Stack(
        children: [
          const Center(child: CircularProgressIndicator()),
          Positioned(
            left: 0,
            top: 0,
            child: SizedBox(width: 800, child: Column(children: [ListView()])),
          ),
          const Positioned(left: 0, bottom: 0, child: Text('Not drawn')),
        ],
      ),
    );
  }
}

class ListsScreen extends StatefulWidget {
  const ListsScreen({super.key});

  @override
  State<ListsScreen> createState() => _ListsScreenState();
}

class _ListsScreenState extends State<ListsScreen> {
  int taps = 0;

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Lists')),
      body: ListView(
        children: [
          const Text('Above'),
          Column(
            children: [
              TextButton(
                onPressed: () => setState(() => taps += 1),
                child: Text('Tapped $taps'),
              ),
              ListView(
                shrinkWrap: MediaQuery.sizeOf(context).width > 330,
                children: [
                  TextButton(onPressed: () {}, child: const Text('Row')),
                ],
              ),
            ],
          ),
          const Text('Below'),
        ],
      ),
    );
  }
}

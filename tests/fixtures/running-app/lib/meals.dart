import 'package:flutter/material.dart';

const meals = ['Breakfast', 'Snack', 'Lunch', 'Dinner', 'Water'];
const foods = ['Oats', 'Eggs', 'Rice'];
const times = ['Early', 'Noon', 'Late'];
const hours = ['Two', 'Four', 'Six', 'Eight', 'Ten', 'Twelve'];

class MealsScreen extends StatefulWidget {
  const MealsScreen({super.key});

  @override
  State<MealsScreen> createState() => _MealsScreenState();
}

class Leftover extends StatefulWidget {
  const Leftover({super.key});

  @override
  State<Leftover> createState() => _LeftoverState();
}

class _LeftoverState extends State<Leftover> {
  final node = FocusNode();
  late final attachment = node.attach(context);

  @override
  Widget build(BuildContext context) {
    attachment.reparent();
    return TextButton(
      onPressed: node.requestFocus,
      child: const Text('Take the focus'),
    );
  }
}

class _MealsScreenState extends State<MealsScreen> {
  final eaten = <String>{};
  String meal = 'None';
  String more = 'nothing';
  String time = 'None';

  Widget choice(String name) {
    return TextButton(
      onPressed: () => setState(() => time = name),
      child: Text(time == name ? '$name, chosen' : name),
    );
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: Stack(
        children: [
          OverflowBox(
            alignment: Alignment.topCenter,
            maxHeight: 680,
            child: NestedScrollView(
              headerSliverBuilder: (context, inner) => const [
                SliverToBoxAdapter(
                  child: SizedBox(height: 200, child: Text('Food')),
                ),
              ],
              body: ListView(
                children: [
                  const SizedBox(height: 410),
                  SizedBox(
                    height: 60,
                    child: ListView(
                      scrollDirection: Axis.horizontal,
                      children: [
                        for (final name in meals)
                          SizedBox(
                            width: 500,
                            child: TextButton(
                              onPressed: () => setState(() => meal = name),
                              child: Text(name),
                            ),
                          ),
                      ],
                    ),
                  ),
                  Text('Chosen: $meal'),
                  SizedBox(
                    height: meal == 'Water' ? 1500 : 0,
                    child: Text('Sent: $more'),
                  ),
                  SizedBox(
                    height: eaten.isEmpty ? 20 : 0,
                    child: const FittedBox(child: Text('Tiny')),
                  ),
                  const LinearProgressIndicator(value: 0 / 0),
                  Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      for (final food in foods)
                        Padding(
                          padding: const EdgeInsets.all(8),
                          child: Row(
                            children: [
                              Expanded(child: Text(food)),
                              GestureDetector(
                                onTap: () => setState(() => eaten.add(food)),
                                child: eaten.contains(food)
                                    ? const Text('Eaten')
                                    : Container(
                                        width: 24,
                                        height: 24,
                                        decoration: BoxDecoration(
                                          border: Border.all(),
                                        ),
                                      ),
                              ),
                            ],
                          ),
                        ),
                      const Row(
                        children: [
                          SizedBox(
                            width: 24,
                            child: TextField(
                              decoration: InputDecoration(
                                hintText: '40',
                                contentPadding: EdgeInsets.symmetric(
                                  horizontal: 12,
                                ),
                              ),
                            ),
                          ),
                          Text('grams'),
                        ],
                      ),
                      const Text('Notes'),
                      TextField(
                        decoration: const InputDecoration(labelText: 'More'),
                        onSubmitted: (text) => setState(() => more = text),
                      ),
                      const SizedBox(height: 180),
                      const Text('Made by hand'),
                      const SizedBox(height: 200),
                      SingleChildScrollView(
                        scrollDirection: Axis.horizontal,
                        child: Row(
                          children: [
                            for (final name in times)
                              SizedBox(width: 500, child: choice(name)),
                          ],
                        ),
                      ),
                      const Text('Hours'),
                      const SizedBox(height: 240),
                      SizedBox(
                        height: 200,
                        child: SingleChildScrollView(
                          child: Column(
                            children: [
                              for (final name in hours)
                                SizedBox(height: 100, child: choice(name)),
                            ],
                          ),
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 700),
                  if (meal != 'Snack') const Leftover(),
                  const Text('The end'),
                  const SizedBox(height: 100),
                ],
              ),
            ),
          ),
          Transform.translate(
            offset: const Offset(-2000, 0),
            child: const ModalBarrier(),
          ),
        ],
      ),
    );
  }
}

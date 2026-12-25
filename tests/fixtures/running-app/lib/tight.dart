import 'package:easy_localization/easy_localization.dart';
import 'package:flutter/material.dart';

class TightScreen extends StatelessWidget {
  const TightScreen({super.key, required this.easy});

  final bool easy;

  @override
  Widget build(BuildContext context) {
    final arabic = Localizations.localeOf(context).languageCode == 'ar';
    return Scaffold(
      body: Stack(
        children: [
          ListView(
            padding: EdgeInsets.zero,
            children: [
              const Row(children: [SizedBox(width: 400), Text('Wide')]),
              const Text(
                'A name that is too long for one line of a small phone',
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
              ),
              Text(arabic ? 'Mona 4.9 · 3 طلبات' : 'Mona 4.9 · 3 orders'),
              const Row(
                children: [
                  SizedBox(
                    width: 60,
                    child: Text(
                      'السبت 17 أكتوبر',
                      style: TextStyle(height: 0.8),
                    ),
                  ),
                  SizedBox(width: 60, child: Text('Reservation')),
                  SizedBox(width: 60, child: Text('We go')),
                ],
              ),
              const SizedBox(height: 380),
              Text(
                easy
                    ? 'nobody'.tr()
                    : arabic
                    ? 'لا أحد هنا'
                    : 'Nobody is here',
              ),
            ],
          ),
          Positioned(
            left: 0,
            right: 0,
            bottom: 0,
            child: SizedBox(
              height: 100,
              child: FilledButton(
                onPressed: () {},
                child: const Text('Invite'),
              ),
            ),
          ),
        ],
      ),
    );
  }
}

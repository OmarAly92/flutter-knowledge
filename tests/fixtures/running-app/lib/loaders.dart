import 'dart:convert';

import 'package:flutter/material.dart';

class LoadersScreen extends StatelessWidget {
  const LoadersScreen({super.key});

  @override
  Widget build(BuildContext context) {
    return const LoaderOverlay(
      child: Scaffold(
        body: Column(
          children: [
            Text(
              'A name that does not fit on one line of a phone',
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
            ),
            LoadingButton(label: 'Pay now'),
            _KeepSkeleton(child: Icon(Icons.star)),
            ShimmerPicture(),
          ],
        ),
      ),
    );
  }
}

class LoaderOverlay extends StatelessWidget {
  const LoaderOverlay({super.key, required this.child});

  final Widget child;

  @override
  Widget build(BuildContext context) => child;
}

class LoadingButton extends StatelessWidget {
  const LoadingButton({super.key, required this.label});

  final String label;

  @override
  Widget build(BuildContext context) {
    return TextButton(onPressed: () {}, child: Text(label));
  }
}

class _KeepSkeleton extends StatelessWidget {
  const _KeepSkeleton({required this.child}) : enabled = true;

  final bool enabled;
  final Widget child;

  @override
  Widget build(BuildContext context) => child;
}

class ShimmerPicture extends StatelessWidget {
  const ShimmerPicture({super.key});

  static final dot = base64Decode(
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGP4z8DwHwAFAAH/iZk9HQAAAABJRU5ErkJggg==',
  );

  @override
  Widget build(BuildContext context) => Image.memory(dot, width: 40);
}

class BonesScreen extends StatefulWidget {
  const BonesScreen({super.key});

  @override
  State<BonesScreen> createState() => _BonesScreenState();
}

class _BonesScreenState extends State<BonesScreen>
    with SingleTickerProviderStateMixin {
  late final controller = AnimationController(
    vsync: this,
    duration: const Duration(seconds: 1),
  )..repeat();

  @override
  void dispose() {
    controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title: const Text('Another name that is too long for one line here'),
      ),
      body: SkeletonRow(opacity: controller),
    );
  }
}

class SkeletonRow extends StatelessWidget {
  const SkeletonRow({super.key, required this.opacity});

  final Animation<double> opacity;

  @override
  Widget build(BuildContext context) {
    return FadeTransition(
      opacity: opacity,
      child: const SizedBox(
        width: 200,
        height: 40,
        child: ColoredBox(color: Colors.grey),
      ),
    );
  }
}

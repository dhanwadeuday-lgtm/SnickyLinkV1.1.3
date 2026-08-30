import 'dart:math' as math;
import 'package:flutter/material.dart';
import '../core/theme.dart';

/// SnickyLink lotus + needle brand mark (painted, matches the logo).
class SnickyLogo extends StatelessWidget {
  final double size;
  const SnickyLogo({super.key, this.size = 80});

  @override
  Widget build(BuildContext context) {
    return CustomPaint(size: Size(size, size), painter: _LotusPainter());
  }
}

class _LotusPainter extends CustomPainter {
  @override
  void paint(Canvas canvas, Size size) {
    final w = size.width, h = size.height;
    final paint = Paint()
      ..shader = const LinearGradient(
        begin: Alignment.topCenter,
        end: Alignment.bottomCenter,
        colors: [SnickyColors.roseCopper, SnickyColors.terracotta],
      ).createShader(Rect.fromLTWH(0, 0, w, h))
      ..style = PaintingStyle.fill;

    // center petal
    final center = Path()
      ..moveTo(w * .5, h * .05)
      ..quadraticBezierTo(w * .62, h * .35, w * .5, h * .62)
      ..quadraticBezierTo(w * .38, h * .35, w * .5, h * .05);
    canvas.drawPath(center, paint);

    // side petals
    for (final flip in [1, -1]) {
      final p = Path()
        ..moveTo(w * .5, h * .6)
        ..quadraticBezierTo(
            w * (.5 + .28 * flip), h * .38, w * (.5 + .3 * flip), h * .12)
        ..quadraticBezierTo(
            w * (.5 + .42 * flip), h * .42, w * .5, h * .6);
      canvas.drawPath(p, paint);
      final p2 = Path()
        ..moveTo(w * .5, h * .62)
        ..quadraticBezierTo(
            w * (.5 + .42 * flip), h * .5, w * (.5 + .47 * flip), h * .28)
        ..quadraticBezierTo(
            w * (.5 + .52 * flip), h * .55, w * .5, h * .62);
      canvas.drawPath(p2, paint);
    }

    // needle
    final needle = Paint()
      ..color = SnickyColors.midGreen
      ..strokeWidth = h * .035
      ..strokeCap = StrokeCap.round;
    canvas.drawLine(
        Offset(w * .08, h * .68), Offset(w * .92, h * .6), needle);
    // thread loop
    final thread = Paint()
      ..color = SnickyColors.terracotta
      ..style = PaintingStyle.stroke
      ..strokeWidth = h * .03
      ..strokeCap = StrokeCap.round;
    final loop = Path()
      ..moveTo(w * .62, h * .64)
      ..cubicTo(w * .85, h * .52, w * .95, h * .72, w * .72, h * .74)
      ..quadraticBezierTo(w * .45, h * .8, w * .3, h * .88);
    canvas.drawPath(loop, thread);
  }

  @override
  bool shouldRepaint(covariant CustomPainter oldDelegate) => false;
}

/// Wordmark: "Snicky" terracotta + "Link" green, tagline underneath.
class SnickyWordmark extends StatelessWidget {
  final double fontSize;
  final bool tagline;
  const SnickyWordmark({super.key, this.fontSize = 34, this.tagline = true});

  @override
  Widget build(BuildContext context) {
    final dark = Theme.of(context).brightness == Brightness.dark;
    return Column(
      children: [
        RichText(
          text: TextSpan(
            style: TextStyle(
              fontSize: fontSize,
              fontWeight: FontWeight.w800,
              fontFamily: 'Georgia',
              letterSpacing: 0.5,
            ),
            children: [
              const TextSpan(
                  text: 'Snicky',
                  style: TextStyle(color: SnickyColors.terracotta)),
              TextSpan(
                  text: 'Link',
                  style: TextStyle(
                      color: dark
                          ? SnickyColors.blush
                          : SnickyColors.deepGreen)),
            ],
          ),
        ),
        if (tagline) ...[
          const SizedBox(height: 4),
          Text(
            '— CONNECT · PLAY · GROW TOGETHER —',
            style: TextStyle(
              fontSize: fontSize * 0.26,
              letterSpacing: 1.6,
              fontWeight: FontWeight.w600,
              color: SnickyColors.terracotta.withValues(alpha: 0.85),
            ),
          ),
        ],
      ],
    );
  }
}

/// Category chip row used on the Snicks screen.
class CategoryChip extends StatelessWidget {
  final String emoji;
  final String label;
  final bool selected;
  final VoidCallback? onTap;
  const CategoryChip(
      {super.key,
      required this.emoji,
      required this.label,
      this.selected = false,
      this.onTap});

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return GestureDetector(
      onTap: onTap,
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          AnimatedContainer(
            duration: SnickyDurations.fast,
            width: 54,
            height: 54,
            decoration: BoxDecoration(
              shape: BoxShape.circle,
              color: selected
                  ? SnickyColors.terracotta
                  : theme.colorScheme.surfaceContainerHighest,
              border: Border.all(
                color: selected
                    ? SnickyColors.terracotta
                    : theme.colorScheme.outline.withValues(alpha: 0.2),
              ),
            ),
            child: Center(
                child: Text(emoji, style: const TextStyle(fontSize: 22))),
          ),
          const SizedBox(height: 6),
          SizedBox(
            width: 64,
            child: Text(
              label,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              textAlign: TextAlign.center,
              style: TextStyle(
                  fontSize: 10.5,
                  fontWeight: selected ? FontWeight.w700 : FontWeight.w500),
            ),
          ),
        ],
      ),
    );
  }
}

/// Emotional celebration overlay — confetti hearts (BONUS_AWARDED / VERIFIED).
class CelebrationOverlay extends StatefulWidget {
  final Widget child;
  final bool celebrate;
  const CelebrationOverlay(
      {super.key, required this.child, required this.celebrate});

  @override
  State<CelebrationOverlay> createState() => _CelebrationOverlayState();
}

class _CelebrationOverlayState extends State<CelebrationOverlay>
    with SingleTickerProviderStateMixin {
  late final AnimationController _c;

  @override
  void initState() {
    super.initState();
    _c = AnimationController(vsync: this, duration: SnickyDurations.celebration);
    if (widget.celebrate) _c.forward();
  }

  @override
  void didUpdateWidget(covariant CelebrationOverlay old) {
    super.didUpdateWidget(old);
    if (widget.celebrate && !old.celebrate) {
      _c.forward(from: 0);
    }
  }

  @override
  void dispose() {
    _c.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return Stack(
      children: [
        widget.child,
        AnimatedBuilder(
          animation: _c,
          builder: (context, _) {
            if (_c.value == 0 || _c.isCompleted) {
              return const SizedBox.shrink();
            }
            return IgnorePointer(
              child: CustomPaint(
                size: MediaQuery.of(context).size,
                painter: _ConfettiPainter(_c.value),
              ),
            );
          },
        ),
      ],
    );
  }
}

class _ConfettiPainter extends CustomPainter {
  final double t;
  _ConfettiPainter(this.t);

  @override
  void paint(Canvas canvas, Size size) {
    final rng = math.Random(7);
    for (int i = 0; i < 40; i++) {
      final x = rng.nextDouble() * size.width;
      final drift = (rng.nextDouble() - 0.5) * 80;
      final y = size.height * (0.15 + rng.nextDouble() * 0.5) +
          t * size.height * 0.45;
      final opacity = (1 - t).clamp(0.0, 1.0);
      final colors = [
        SnickyColors.terracotta,
        SnickyColors.roseCopper,
        SnickyColors.gold,
        SnickyColors.success,
      ];
      final paint = Paint()
        ..color = colors[i % colors.length].withValues(alpha: opacity);
      canvas.save();
      canvas.translate(x + drift * t, y);
      canvas.rotate(t * math.pi * 2 * (i.isEven ? 1 : -1));
      if (i % 3 == 0) {
        _drawHeart(canvas, paint, 6);
      } else {
        canvas.drawRRect(
            RRect.fromRectAndRadius(
                Rect.fromCenter(center: Offset.zero, width: 7, height: 10),
                const Radius.circular(2)),
            paint);
      }
      canvas.restore();
    }
  }

  void _drawHeart(Canvas canvas, Paint paint, double s) {
    final path = Path()
      ..moveTo(0, s * .4)
      ..cubicTo(-s * 1.2, -s * .6, -s * .4, -s * 1.4, 0, -s * .5)
      ..cubicTo(s * .4, -s * 1.4, s * 1.2, -s * .6, 0, s * .4);
    canvas.drawPath(path, paint);
  }

  @override
  bool shouldRepaint(covariant _ConfettiPainter old) => old.t != t;
}

/// Standard state widgets (loading / error / empty).
class LoadingView extends StatelessWidget {
  const LoadingView({super.key});
  @override
  Widget build(BuildContext context) => const Center(
      child: CircularProgressIndicator(color: SnickyColors.terracotta));
}

class ErrorView extends StatelessWidget {
  final String message;
  final VoidCallback onRetry;
  const ErrorView({super.key, required this.message, required this.onRetry});

  @override
  Widget build(BuildContext context) {
    return Center(
      child: Padding(
        padding: const EdgeInsets.all(SnickySpacing.xl),
        child: Column(
          mainAxisAlignment: MainAxisAlignment.center,
          children: [
            const Text('🥀', style: TextStyle(fontSize: 40)),
            const SizedBox(height: 12),
            Text(message, textAlign: TextAlign.center),
            const SizedBox(height: 16),
            SizedBox(
              width: 160,
              child: ElevatedButton(onPressed: onRetry, child: const Text('Retry')),
            ),
          ],
        ),
      ),
    );
  }
}

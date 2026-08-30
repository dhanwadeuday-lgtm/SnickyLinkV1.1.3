import 'dart:async';
import 'package:flutter/material.dart';
import '../../core/theme.dart';

/// Snick card — terracotta panel like "Today's Snick" in the design:
/// category, title, countdown, XP, state pill, We're In! button.
class SnickCard extends StatelessWidget {
  final Map<String, dynamic> snick;
  final VoidCallback onTap;
  final bool hero;
  const SnickCard(
      {super.key, required this.snick, required this.onTap, this.hero = false});

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final dark = theme.brightness == Brightness.dark;
    final state = snick['state'] as String;
    final displayState = (snick['display_state'] as String?) ?? state;
    final mysteryHidden =
        (snick['is_mystery'] as bool? ?? false) && !(snick['revealed'] as bool);
    final done = state == 'VERIFIED';
    final dead =
        state == 'EXPIRED' || state == 'FAILED' || state == 'SKIPPED';
    final waiting = state == 'UPCOMING';
    final active = state == 'AVAILABLE' || state == 'STARTED';
    final slot = snick['slot_number'] as int? ?? 0;

    // Card surface: active/hero cards get the wine hero look; everything else
    // sits on the calm theme surface so the screen isn't a wall of colour.
    final Color bg;
    final Color fg;
    final Color labelColor;
    if (done) {
      bg = SnickyColors.success.withValues(alpha: dark ? 0.22 : 0.14);
      fg = theme.colorScheme.onSurface;
      labelColor = SnickyColors.success;
    } else if (dead || waiting) {
      bg = theme.colorScheme.surface;
      fg = theme.colorScheme.onSurface.withValues(alpha: 0.6);
      labelColor = theme.colorScheme.onSurface.withValues(alpha: 0.45);
    } else {
      // active or mystery → hero wine card
      bg = SnickyColors.mutedWine;
      fg = Colors.white;
      labelColor = SnickyColors.peach;
    }

    return GestureDetector(
      onTap: onTap,
      child: AnimatedContainer(
        duration: SnickyDurations.fast,
        width: double.infinity,
        padding: EdgeInsets.all(hero ? 26 : 22),
        decoration: BoxDecoration(
          color: bg,
          borderRadius: BorderRadius.circular(SnickyRadius.xl),
          boxShadow: (active || done) && !dead
              ? [
                  BoxShadow(
                      color: bg.withValues(alpha: dark ? 0.35 : 0.25),
                      blurRadius: 20,
                      offset: const Offset(0, 8))
                ]
              : null,
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            // top line: SNICK #NN label + status pill only (minimal)
            Row(
              children: [
                Text(
                  mysteryHidden
                      ? 'MYSTERY SNICK'
                      : slot > 0
                          ? 'SNICK #${slot.toString().padLeft(2, '0')}'
                          : (snick['category'] as String).toUpperCase(),
                  style: TextStyle(
                      fontSize: 11,
                      letterSpacing: 1.6,
                      fontWeight: FontWeight.w800,
                      color: labelColor),
                ),
                const Spacer(),
                _StatePill(state: displayState, mysteryHidden: mysteryHidden),
              ],
            ),
            SizedBox(height: hero ? 18 : 14),
            // BIG title — the star of the card
            Text(
              mysteryHidden ? 'Tap to reveal today\'s surprise ✨' : snick['title'],
              maxLines: hero ? 4 : 3,
              overflow: TextOverflow.ellipsis,
              style: TextStyle(
                fontSize: hero ? 26 : 22,
                height: 1.25,
                fontWeight: FontWeight.w800,
                fontFamily: 'Georgia',
                color: fg,
              ),
            ),
            SizedBox(height: hero ? 22 : 18),
            // bottom line: one clear affordance (button-like) + timer
            Row(
              children: [
                if (active)
                  _MiniCta(
                    label: state == 'STARTED' ? 'Continue' : 'Open Snick',
                    onWine: bg == SnickyColors.mutedWine,
                  )
                else if (done)
                  Text('Completed 🎉',
                      style: TextStyle(
                          fontSize: 14,
                          fontWeight: FontWeight.w700,
                          color: labelColor))
                else if (waiting)
                  Row(mainAxisSize: MainAxisSize.min, children: [
                    Icon(Icons.lock_outline, size: 16, color: fg),
                    const SizedBox(width: 6),
                    Text(
                      displayState == 'LOCKED'
                          ? 'Opens ${_slotTime(snick)}'
                          : 'Opening soon',
                      style: TextStyle(
                          fontSize: 13.5, fontWeight: FontWeight.w600, color: fg),
                    ),
                  ])
                else
                  Text(
                    state == 'VERIFYING' || state == 'SUBMITTED'
                        ? 'Verifying…'
                        : state == 'SKIPPED'
                            ? 'Skipped'
                            : 'Missed ❤️',
                    style: TextStyle(
                        fontSize: 13.5, fontWeight: FontWeight.w600, color: fg),
                  ),
                const Spacer(),
                if (active)
                  CountdownText(
                      seconds: snick['seconds_remaining'] as int,
                      style: TextStyle(
                          fontSize: 13,
                          fontWeight: FontWeight.w700,
                          color: fg.withValues(alpha: 0.9))),
              ],
            ),
          ],
        ),
      ),
    );
  }
}

/// A calm "not-yet-revealed" placeholder used when we only surface a few
/// snicks up-front and keep the rest hidden until the user asks for more.
/// Reads as a soft shimmering card rather than a wall of text.
class LockedSnickCard extends StatelessWidget {
  final int index;
  const LockedSnickCard({super.key, this.index = 0});

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final dark = theme.brightness == Brightness.dark;
    final base = theme.colorScheme.surface;
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.all(22),
      decoration: BoxDecoration(
        color: base,
        borderRadius: BorderRadius.circular(SnickyRadius.xl),
        border: Border.all(
          color: SnickyColors.peach.withValues(alpha: dark ? 0.14 : 0.30),
          width: 1.2,
        ),
      ),
      child: Row(
        children: [
          Icon(Icons.lock_outline_rounded,
              size: 20, color: SnickyColors.peach.withValues(alpha: 0.9)),
          const SizedBox(width: 14),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Container(
                  height: 12,
                  width: double.infinity,
                  decoration: BoxDecoration(
                    color: theme.colorScheme.onSurface.withValues(alpha: 0.08),
                    borderRadius: BorderRadius.circular(6),
                  ),
                ),
                const SizedBox(height: 10),
                Container(
                  height: 12,
                  width: 140,
                  decoration: BoxDecoration(
                    color: theme.colorScheme.onSurface.withValues(alpha: 0.06),
                    borderRadius: BorderRadius.circular(6),
                  ),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

/// A small pill that reads like a button — the single call to action on a card.
class _MiniCta extends StatelessWidget {
  final String label;
  final bool onWine;
  const _MiniCta({required this.label, required this.onWine});

  @override
  Widget build(BuildContext context) {
    // On a wine hero card the CTA is peach; otherwise it's the theme primary.
    final bg = onWine ? SnickyColors.peach : Theme.of(context).colorScheme.primary;
    final fg = onWine ? SnickyColors.inkWine : Theme.of(context).colorScheme.onPrimary;
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 18, vertical: 9),
      decoration: BoxDecoration(
        color: bg,
        borderRadius: BorderRadius.circular(SnickyRadius.pill),
      ),
      child: Text(label,
          style: TextStyle(
              fontSize: 13.5, fontWeight: FontWeight.w800, color: fg)),
    );
  }
}

String _slotTime(Map<String, dynamic> snick) {
  try {
    final start = DateTime.parse(snick['scheduled_start'] as String).toLocal();
    final end = DateTime.parse(snick['window_end'] as String).toLocal();
    String f(DateTime t) =>
        '${t.hour}:${t.minute.toString().padLeft(2, '0')}';
    return '${f(start)}–${f(end)}';
  } catch (_) {
    return '';
  }
}

class _StatePill extends StatelessWidget {
  final String state;
  final bool mysteryHidden;
  const _StatePill({required this.state, required this.mysteryHidden});

  @override
  Widget build(BuildContext context) {
    String label;
    Color color;
    if (mysteryHidden) {
      label = 'MYSTERY';
      color = SnickyColors.peach;
    } else {
      switch (state) {
        case 'VERIFIED':
          label = 'DONE';
          color = SnickyColors.success;
        case 'VERIFYING':
        case 'SUBMITTED':
          label = 'PENDING';
          color = SnickyColors.peach;
        case 'STARTED':
          label = 'LIVE';
          color = SnickyColors.peach;
        case 'UPCOMING':
        case 'LOCKED':
          label = 'SOON';
          color = SnickyColors.peach;
        case 'EXPIRED':
        case 'SKIPPED':
          label = 'CLOSED';
          color = Theme.of(context).colorScheme.onSurface.withValues(alpha: 0.4);
        case 'FAILED':
          label = 'RETRY';
          color = SnickyColors.peach;
        default:
          return const SizedBox.shrink();
      }
    }
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
      decoration: BoxDecoration(
        color: color.withValues(alpha: 0.20),
        borderRadius: BorderRadius.circular(SnickyRadius.pill),
      ),
      child: Text(label,
          style: TextStyle(
              fontSize: 9.5,
              letterSpacing: 1.1,
              fontWeight: FontWeight.w800,
              color: color)),
    );
  }
}

/// Live countdown driven by server-provided seconds (server is authoritative;
/// this only visualizes remaining time locally between refreshes).
class CountdownText extends StatefulWidget {
  final int seconds;
  final TextStyle? style;
  const CountdownText({super.key, required this.seconds, this.style});

  @override
  State<CountdownText> createState() => _CountdownTextState();
}

class _CountdownTextState extends State<CountdownText> {
  late int _remaining;
  Timer? _timer;

  @override
  void initState() {
    super.initState();
    _remaining = widget.seconds;
    _timer = Timer.periodic(const Duration(seconds: 1), (_) {
      if (_remaining > 0 && mounted) setState(() => _remaining--);
    });
  }

  @override
  void didUpdateWidget(covariant CountdownText old) {
    super.didUpdateWidget(old);
    if ((old.seconds - widget.seconds).abs() > 2) {
      _remaining = widget.seconds;
    }
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final h = _remaining ~/ 3600;
    final m = (_remaining % 3600) ~/ 60;
    final s = _remaining % 60;
    final text = h > 0
        ? '${h.toString().padLeft(2, '0')}:${m.toString().padLeft(2, '0')}:${s.toString().padLeft(2, '0')}'
        : '${m.toString().padLeft(2, '0')}:${s.toString().padLeft(2, '0')}';
    return Text(text, style: widget.style);
  }
}

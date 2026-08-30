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
    final state = snick['state'] as String;
    final displayState = (snick['display_state'] as String?) ?? state;
    final mysteryHidden =
        (snick['is_mystery'] as bool? ?? false) && !(snick['revealed'] as bool);
    final done = state == 'VERIFIED';
    final dead =
        state == 'EXPIRED' || state == 'FAILED' || state == 'SKIPPED';
    final waiting = state == 'UPCOMING';

    final bg = mysteryHidden
        ? SnickyColors.deepGreen
        : done
            ? SnickyColors.midGreen
            : dead || waiting
                ? Theme.of(context).colorScheme.surfaceContainerHighest
                : SnickyColors.copper;
    final fg = (dead || waiting) && !mysteryHidden
        ? Theme.of(context).colorScheme.onSurface.withValues(alpha: 0.55)
        : Colors.white;
    final slot = snick['slot_number'] as int? ?? 0;

    return GestureDetector(
      onTap: onTap,
      child: AnimatedContainer(
        duration: SnickyDurations.fast,
        padding: EdgeInsets.all(hero ? 22 : 16),
        decoration: BoxDecoration(
          color: bg,
          borderRadius: BorderRadius.circular(SnickyRadius.lg),
          border: mysteryHidden
              ? Border.all(
                  color: SnickyColors.roseCopper.withValues(alpha: 0.5),
                  width: 1.2)
              : null,
          boxShadow: dead
              ? null
              : [
                  BoxShadow(
                      color: bg.withValues(alpha: 0.35),
                      blurRadius: 14,
                      offset: const Offset(0, 6))
                ],
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Text(snick['emoji'] ?? '💫',
                    style: TextStyle(fontSize: hero ? 26 : 20)),
                const SizedBox(width: 8),
                if (slot > 0) ...[
                  Container(
                    padding: const EdgeInsets.symmetric(
                        horizontal: 7, vertical: 2),
                    decoration: BoxDecoration(
                      color: fg.withValues(alpha: 0.14),
                      borderRadius: BorderRadius.circular(SnickyRadius.pill),
                    ),
                    child: Text('S$slot · ${_slotTime(snick)}',
                        style: TextStyle(
                            fontSize: 9.5,
                            fontWeight: FontWeight.w800,
                            letterSpacing: 0.4,
                            color: fg.withValues(alpha: 0.9))),
                  ),
                  const SizedBox(width: 6),
                ],
                Expanded(
                  child: Text(
                    (snick['category'] as String).toUpperCase(),
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(
                        fontSize: 10.5,
                        letterSpacing: 1.4,
                        fontWeight: FontWeight.w700,
                        color: fg.withValues(alpha: 0.75)),
                  ),
                ),
                _StatePill(state: displayState, mysteryHidden: mysteryHidden),
              ],
            ),
            SizedBox(height: hero ? 14 : 10),
            Text(
              snick['title'],
              maxLines: hero ? 3 : 2,
              overflow: TextOverflow.ellipsis,
              style: TextStyle(
                fontSize: hero ? 21 : 15.5,
                height: 1.3,
                fontWeight: FontWeight.w700,
                fontFamily: 'Georgia',
                color: fg,
              ),
            ),
            SizedBox(height: hero ? 16 : 10),
            Row(
              children: [
                if (state == 'AVAILABLE' || state == 'STARTED') ...[
                  Icon(Icons.timer_outlined,
                      size: 15, color: fg.withValues(alpha: 0.85)),
                  const SizedBox(width: 4),
                  CountdownText(
                      seconds: snick['seconds_remaining'] as int,
                      style: TextStyle(
                          fontSize: 12.5,
                          fontWeight: FontWeight.w600,
                          color: fg.withValues(alpha: 0.85))),
                ] else if (waiting) ...[
                  Icon(Icons.lock_clock,
                      size: 15, color: fg.withValues(alpha: 0.85)),
                  const SizedBox(width: 4),
                  Text(
                    displayState == 'LOCKED'
                        ? 'Opens ${_slotTime(snick)}'
                        : 'Opens in ',
                    style: TextStyle(
                        fontSize: 12.5,
                        fontWeight: FontWeight.w600,
                        color: fg.withValues(alpha: 0.85)),
                  ),
                  if (displayState != 'LOCKED')
                    CountdownText(
                        seconds: snick['seconds_until_open'] as int? ?? 0,
                        style: TextStyle(
                            fontSize: 12.5,
                            fontWeight: FontWeight.w600,
                            color: fg.withValues(alpha: 0.85))),
                ] else
                  Text(
                    done
                        ? 'Completed 🎉'
                        : state == 'VERIFYING' || state == 'SUBMITTED'
                            ? 'Waiting for verification...'
                            : state == 'SKIPPED'
                                ? 'Skipped for today'
                                : dead
                                    ? 'That one got away ❤️'
                                    : state,
                    style: TextStyle(
                        fontSize: 12.5,
                        fontWeight: FontWeight.w600,
                        color: fg.withValues(alpha: 0.85)),
                  ),
                const Spacer(),
                Container(
                  padding:
                      const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
                  decoration: BoxDecoration(
                    color: Colors.white.withValues(alpha: 0.18),
                    borderRadius: BorderRadius.circular(SnickyRadius.pill),
                  ),
                  child: Text('+${snick['xp']} XP',
                      style: TextStyle(
                          fontSize: 11.5,
                          fontWeight: FontWeight.w800,
                          color: fg)),
                ),
              ],
            ),
          ],
        ),
      ),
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
      color = SnickyColors.gold;
    } else {
      switch (state) {
        case 'VERIFIED':
          label = 'DONE';
          color = SnickyColors.blush;
        case 'VERIFYING':
        case 'SUBMITTED':
          label = 'PENDING';
          color = SnickyColors.gold;
        case 'STARTED':
          label = 'LIVE';
          color = Colors.white;
        case 'UPCOMING':
          label = 'SOON';
          color = SnickyColors.roseCopper;
        case 'LOCKED':
          label = 'LOCKED';
          color = SnickyColors.roseCopper;
        case 'EXPIRED':
          label = 'CLOSED';
          color = SnickyColors.roseCopper;
        case 'SKIPPED':
          label = 'SKIPPED';
          color = SnickyColors.roseCopper;
        case 'FAILED':
          label = 'RETRY';
          color = SnickyColors.gold;
        default:
          return const SizedBox.shrink();
      }
    }
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
      decoration: BoxDecoration(
        color: color.withValues(alpha: 0.22),
        borderRadius: BorderRadius.circular(SnickyRadius.pill),
        border: Border.all(color: color.withValues(alpha: 0.55), width: 0.8),
      ),
      child: Text(label,
          style: TextStyle(
              fontSize: 9, letterSpacing: 1.1, fontWeight: FontWeight.w800,
              color: mysteryHidden || state != 'STARTED'
                  ? color
                  : Colors.white)),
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

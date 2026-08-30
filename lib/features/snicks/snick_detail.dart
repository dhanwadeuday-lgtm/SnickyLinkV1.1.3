import 'dart:math' as math;
import 'dart:typed_data';
import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import '../../core/api.dart';
import '../../core/app_state.dart';
import '../../core/theme.dart';
import 'snick_card.dart';

/// Full snick detail + submission flow, shown as a modal bottom sheet.
/// Handles: mystery reveal, start, TEXT / PHOTO_AI / PARTNER_CONFIRMATION
/// submission, partner confirm action, verification result + celebration.
Future<bool?> showSnickDetail(BuildContext context, Map<String, dynamic> snick) {
  return showModalBottomSheet<bool>(
    context: context,
    isScrollControlled: true,
    backgroundColor: Colors.transparent,
    builder: (_) => SnickDetailSheet(snick: snick),
  );
}

class SnickDetailSheet extends StatefulWidget {
  final Map<String, dynamic> snick;
  const SnickDetailSheet({super.key, required this.snick});

  @override
  State<SnickDetailSheet> createState() => _SnickDetailSheetState();
}

class _SnickDetailSheetState extends State<SnickDetailSheet> {
  late Map<String, dynamic> s;
  final _evidence = TextEditingController();
  bool _busy = false;
  bool _celebrated = false;
  String? _error;
  bool _changed = false;

  @override
  void initState() {
    super.initState();
    s = Map<String, dynamic>.from(widget.snick);
  }

  Future<void> _run(Future<dynamic> Function() action) async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final data = await action();
      if (data != null && mounted) {
        setState(() {
          s = Map<String, dynamic>.from(data);
          _changed = true;
          if (s['state'] == 'VERIFIED' && !_celebrated) _celebrated = true;
        });
      }
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e.message);
    } catch (_) {
      if (mounted) setState(() => _error = 'Network error — try again');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _submit() async {
    if (s['verification_type'] == 'PHOTO_AI') {
      // web-friendly synthetic evidence photo (camera unavailable in preview);
      // the MediaStorageProvider abstraction swaps in a real picker on device.
      final bytes = Uint8List.fromList(List<int>.generate(
          9000, (i) => (math.Random(i).nextInt(256))));
      await _run(() => Api.postForm('/snicks/${s['id']}/submit',
          {'text': _evidence.text},
          photoBytes: bytes, photoName: 'evidence.png'));
    } else {
      await _run(() =>
          Api.postForm('/snicks/${s['id']}/submit', {'text': _evidence.text}));
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final app = context.watch<AppState>();
    final state = s['state'] as String;
    final mysteryHidden = (s['is_mystery'] as bool) && !(s['revealed'] as bool);
    final vtype = s['verification_type'] as String;
    final isMine = s['confirmation_requested_of'] == app.user?['id'];

    return DraggableScrollableSheet(
      initialChildSize: 0.78,
      minChildSize: 0.5,
      maxChildSize: 0.95,
      expand: false,
      builder: (context, scroll) => Container(
        decoration: BoxDecoration(
          color: theme.scaffoldBackgroundColor,
          borderRadius:
              const BorderRadius.vertical(top: Radius.circular(28)),
        ),
        child: ListView(
          controller: scroll,
          padding: const EdgeInsets.fromLTRB(24, 12, 24, 32),
          children: [
            Center(
              child: Container(
                width: 44,
                height: 4,
                decoration: BoxDecoration(
                    color: theme.colorScheme.outline.withValues(alpha: 0.3),
                    borderRadius: BorderRadius.circular(2)),
              ),
            ),
            const SizedBox(height: 20),
            if (mysteryHidden) ...[
              const Center(child: Text('🎁', style: TextStyle(fontSize: 64))),
              const SizedBox(height: 16),
              Center(
                child: Text('Mystery Snick',
                    style: theme.textTheme.headlineSmall
                        ?.copyWith(fontWeight: FontWeight.w800)),
              ),
              const SizedBox(height: 8),
              Center(
                child: Text('Something special is hiding here...',
                    style: TextStyle(
                        color: theme.colorScheme.onSurface
                            .withValues(alpha: 0.6))),
              ),
              const SizedBox(height: 24),
              ElevatedButton(
                onPressed: _busy
                    ? null
                    : () => _run(() => Api.post('/snicks/${s['id']}/reveal')),
                child: const Text('Reveal the mystery ✨'),
              ),
            ] else ...[
              Row(
                children: [
                  Text(s['emoji'] ?? '💫', style: const TextStyle(fontSize: 32)),
                  const SizedBox(width: 10),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text((s['category'] as String).toUpperCase(),
                            style: const TextStyle(
                                fontSize: 11,
                                letterSpacing: 1.4,
                                fontWeight: FontWeight.w700,
                                color: SnickyColors.terracotta)),
                        Text(
                            '${s['pillar']} pillar · ${s['frequency']}'
                            ' · ~${s['estimated_minutes']} min',
                            style: TextStyle(
                                fontSize: 11.5,
                                color: theme.colorScheme.onSurface
                                    .withValues(alpha: 0.55))),
                      ],
                    ),
                  ),
                  Container(
                    padding: const EdgeInsets.symmetric(
                        horizontal: 12, vertical: 6),
                    decoration: BoxDecoration(
                      color: SnickyColors.terracotta.withValues(alpha: 0.15),
                      borderRadius: BorderRadius.circular(SnickyRadius.pill),
                    ),
                    child: Text('+${s['xp']} XP',
                        style: const TextStyle(
                            fontWeight: FontWeight.w800,
                            color: SnickyColors.terracotta)),
                  ),
                ],
              ),
              const SizedBox(height: 16),
              Text(s['title'],
                  style: theme.textTheme.headlineSmall?.copyWith(
                      fontWeight: FontWeight.w800, fontFamily: 'Georgia')),
              const SizedBox(height: 10),
              Text(s['description'] ?? '',
                  style: TextStyle(
                      height: 1.5,
                      color:
                          theme.colorScheme.onSurface.withValues(alpha: 0.75))),
              if ((s['habit_cue'] ?? '').toString().isNotEmpty) ...[
                const SizedBox(height: 16),
                _InfoTile(
                    icon: '⏰', label: 'When to do it', text: s['habit_cue']),
              ],
              if ((s['identity_statement'] ?? '').toString().isNotEmpty) ...[
                const SizedBox(height: 10),
                _InfoTile(
                    icon: '🌱',
                    label: 'The vote this casts',
                    text: s['identity_statement']),
              ],
              const SizedBox(height: 20),
              // timer strip
              if (state == 'UPCOMING')
                Container(
                  padding: const EdgeInsets.symmetric(
                      horizontal: 16, vertical: 12),
                  decoration: BoxDecoration(
                    color: theme.colorScheme.surfaceContainerHighest,
                    borderRadius: BorderRadius.circular(SnickyRadius.md),
                  ),
                  child: Row(
                    mainAxisAlignment: MainAxisAlignment.center,
                    children: [
                      const Icon(Icons.lock_clock,
                          size: 18, color: SnickyColors.roseCopper),
                      const SizedBox(width: 8),
                      Text('Slot ${s['slot_number']} opens in ',
                          style: TextStyle(
                              fontSize: 12.5,
                              color: theme.colorScheme.onSurface
                                  .withValues(alpha: 0.6))),
                      CountdownText(
                          seconds: s['seconds_until_open'] as int? ?? 0,
                          style: const TextStyle(
                              fontSize: 16,
                              fontWeight: FontWeight.w800,
                              color: SnickyColors.roseCopper)),
                    ],
                  ),
                ),
              if (state == 'AVAILABLE' || state == 'STARTED')
                Container(
                  padding: const EdgeInsets.symmetric(
                      horizontal: 16, vertical: 12),
                  decoration: BoxDecoration(
                    color: theme.colorScheme.surfaceContainerHighest,
                    borderRadius: BorderRadius.circular(SnickyRadius.md),
                  ),
                  child: Row(
                    mainAxisAlignment: MainAxisAlignment.center,
                    children: [
                      const Icon(Icons.timer_outlined,
                          size: 18, color: SnickyColors.terracotta),
                      const SizedBox(width: 8),
                      CountdownText(
                          seconds: s['seconds_remaining'] as int,
                          style: const TextStyle(
                              fontSize: 18,
                              fontWeight: FontWeight.w800,
                              color: SnickyColors.terracotta)),
                      const SizedBox(width: 8),
                      Text('left in your window',
                          style: TextStyle(
                              fontSize: 12.5,
                              color: theme.colorScheme.onSurface
                                  .withValues(alpha: 0.6))),
                    ],
                  ),
                ),
              const SizedBox(height: 20),
              // ── state-driven action area ──
              if (state == 'AVAILABLE')
                ElevatedButton(
                  onPressed: _busy
                      ? null
                      : () => _run(() => Api.post('/snicks/${s['id']}/start')),
                  child: const Text("We're in! 💚"),
                ),
              if (state == 'STARTED' || state == 'FAILED') ...[
                if (state == 'FAILED')
                  Padding(
                    padding: const EdgeInsets.only(bottom: 12),
                    child: Text(
                        "That didn't go through — no stress, try again 💛",
                        textAlign: TextAlign.center,
                        style: TextStyle(
                            color: SnickyColors.gold.withValues(alpha: 0.9),
                            fontSize: 13)),
                  ),
                TextField(
                  controller: _evidence,
                  maxLines: 3,
                  decoration: InputDecoration(
                    hintText: vtype == 'TEXT'
                        ? 'Write your answer / what happened...'
                        : vtype == 'PHOTO_AI'
                            ? 'Add a note with your photo (optional)'
                            : 'How did it go? (optional)',
                  ),
                ),
                const SizedBox(height: 14),
                ElevatedButton(
                  onPressed: _busy ? null : _submit,
                  child: Text(vtype == 'PHOTO_AI'
                      ? 'Submit with photo 📸'
                      : vtype == 'PARTNER_CONFIRMATION'
                          ? 'Done — ask partner to confirm 💚'
                          : 'Submit ✨'),
                ),
                const SizedBox(height: 8),
                TextButton(
                  onPressed: _busy
                      ? null
                      : () => _run(() => Api.post('/snicks/${s['id']}/skip')),
                  child: Text('Skip for today',
                      style: TextStyle(
                          color: theme.colorScheme.onSurface
                              .withValues(alpha: 0.5))),
                ),
              ],
              // AI review pending: Try Again / Ask Partner / Request Review
              if (state == 'VERIFYING' &&
                  (s['review_pending'] as bool? ?? false) &&
                  !(s['confirmation_pending'] as bool? ?? false)) ...[
                Container(
                  padding: const EdgeInsets.all(16),
                  decoration: BoxDecoration(
                    color: SnickyColors.gold.withValues(alpha: 0.12),
                    borderRadius: BorderRadius.circular(SnickyRadius.md),
                  ),
                  child: const Column(
                    children: [
                      Text('🔎', style: TextStyle(fontSize: 26)),
                      SizedBox(height: 6),
                      Text("We couldn't fully verify your photo",
                          style: TextStyle(fontWeight: FontWeight.w700)),
                      SizedBox(height: 4),
                      Text('No worries — pick what works for you two:',
                          textAlign: TextAlign.center,
                          style: TextStyle(fontSize: 12.5)),
                    ],
                  ),
                ),
                const SizedBox(height: 12),
                Row(
                  children: [
                    Expanded(
                      child: OutlinedButton(
                        onPressed: _busy
                            ? null
                            : () => setState(() {
                                  s['state'] = 'FAILED'; // reopen composer
                                }),
                        child: const Text('Try again 📸'),
                      ),
                    ),
                    const SizedBox(width: 10),
                    Expanded(
                      child: ElevatedButton(
                        onPressed: _busy
                            ? null
                            : () => _run(() =>
                                Api.post('/snicks/${s['id']}/ask_partner')),
                        child: const Text('Ask partner 💚'),
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 8),
                TextButton(
                  onPressed: _busy
                      ? null
                      : () async {
                          final messenger = ScaffoldMessenger.of(context);
                          await _run(() async {
                            await Api.post(
                                '/snicks/${s['id']}/request_review');
                            return null;
                          });
                          if (mounted) {
                            messenger.showSnackBar(const SnackBar(
                                content:
                                    Text('Sent for a human review 💌')));
                          }
                        },
                  child: const Text('Request a human review'),
                ),
              ],
              if (state == 'VERIFYING' && (s['confirmation_pending'] as bool))
                isMine
                    ? Column(
                        children: [
                          const Text('Your partner says this is done —',
                              textAlign: TextAlign.center),
                          const SizedBox(height: 12),
                          Row(
                            children: [
                              Expanded(
                                child: OutlinedButton(
                                  onPressed: _busy
                                      ? null
                                      : () => _run(() => Api.post(
                                          '/snicks/${s['id']}/confirm',
                                          {'confirmed': false})),
                                  child: const Text('Not yet 🙈'),
                                ),
                              ),
                              const SizedBox(width: 12),
                              Expanded(
                                child: ElevatedButton(
                                  onPressed: _busy
                                      ? null
                                      : () => _run(() => Api.post(
                                          '/snicks/${s['id']}/confirm',
                                          {'confirmed': true})),
                                  child: const Text('Confirm ✅'),
                                ),
                              ),
                            ],
                          ),
                        ],
                      )
                    : Container(
                        padding: const EdgeInsets.all(16),
                        decoration: BoxDecoration(
                          color: SnickyColors.gold.withValues(alpha: 0.12),
                          borderRadius:
                              BorderRadius.circular(SnickyRadius.md),
                        ),
                        child: const Row(
                          children: [
                            Text('⏳', style: TextStyle(fontSize: 22)),
                            SizedBox(width: 10),
                            Expanded(
                                child: Text(
                                    'Waiting for your partner to confirm...',
                                    style:
                                        TextStyle(fontWeight: FontWeight.w600))),
                          ],
                        ),
                      ),
              if (state == 'VERIFIED')
                Container(
                  padding: const EdgeInsets.all(20),
                  decoration: BoxDecoration(
                    color: SnickyColors.success.withValues(alpha: 0.14),
                    borderRadius: BorderRadius.circular(SnickyRadius.lg),
                    border: Border.all(
                        color: SnickyColors.success.withValues(alpha: 0.4)),
                  ),
                  child: Column(
                    children: [
                      const Text('🎉', style: TextStyle(fontSize: 40)),
                      const SizedBox(height: 8),
                      const Text('Snick Completed!',
                          style: TextStyle(
                              fontSize: 18, fontWeight: FontWeight.w800)),
                      const SizedBox(height: 4),
                      Text('+${s['xp']} XP earned · memory saved 📸',
                          style: TextStyle(
                              fontSize: 13,
                              color: theme.colorScheme.onSurface
                                  .withValues(alpha: 0.7))),
                    ],
                  ),
                ),
              if (state == 'EXPIRED' || state == 'SKIPPED')
                Container(
                  padding: const EdgeInsets.all(20),
                  decoration: BoxDecoration(
                    color: theme.colorScheme.surfaceContainerHighest,
                    borderRadius: BorderRadius.circular(SnickyRadius.lg),
                  ),
                  child: Column(
                    children: [
                      const Text('🌙', style: TextStyle(fontSize: 36)),
                      const SizedBox(height: 8),
                      Text(
                          state == 'SKIPPED'
                              ? 'Skipped — and that\'s okay'
                              : 'That one got away ❤️',
                          style:
                              const TextStyle(fontWeight: FontWeight.w700)),
                      const SizedBox(height: 4),
                      const Text('Ready for the next one?',
                          textAlign: TextAlign.center,
                          style: TextStyle(fontSize: 13)),
                    ],
                  ),
                ),
            ],
            if (_error != null) ...[
              const SizedBox(height: 12),
              Text(_error!,
                  textAlign: TextAlign.center,
                  style: const TextStyle(
                      color: SnickyColors.danger, fontSize: 13)),
            ],
            const SizedBox(height: 8),
            TextButton(
              onPressed: () => Navigator.of(context).pop(_changed),
              child: const Text('Close'),
            ),
          ],
        ),
      ),
    );
  }
}

class _InfoTile extends StatelessWidget {
  final String icon;
  final String label;
  final String text;
  const _InfoTile(
      {required this.icon, required this.label, required this.text});

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Container(
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
        color: theme.colorScheme.surfaceContainerHighest,
        borderRadius: BorderRadius.circular(SnickyRadius.md),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(icon, style: const TextStyle(fontSize: 18)),
          const SizedBox(width: 10),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(label.toUpperCase(),
                    style: TextStyle(
                        fontSize: 9.5,
                        letterSpacing: 1.2,
                        fontWeight: FontWeight.w700,
                        color: theme.colorScheme.onSurface
                            .withValues(alpha: 0.5))),
                const SizedBox(height: 3),
                Text(text,
                    style: const TextStyle(fontSize: 13, height: 1.4)),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

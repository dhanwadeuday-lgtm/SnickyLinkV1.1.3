import 'dart:async';
import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import '../../core/api.dart';
import '../../core/app_state.dart';
import '../../core/theme.dart';
import '../../shared/widgets.dart';
import '../snicks/snick_card.dart';
import '../snicks/snick_detail.dart';

/// Home tab — greeting, Today's Snick hero card, streak + progress,
/// calendar strip, notifications (per the Home screenshot).
class HomeScreen extends StatefulWidget {
  final VoidCallback? onGoToSnicks;
  const HomeScreen({super.key, this.onGoToSnicks});

  @override
  State<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends State<HomeScreen> {
  Map<String, dynamic>? _today;
  Map<String, dynamic>? _progression;
  List<Map<String, dynamic>> _notifications = [];
  List<Map<String, dynamic>> _calendar = [];
  bool _loading = true;
  String? _error;
  StreamSubscription? _sub;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      _load();
      _sub = context.read<AppState>().events.listen((e) {
        const refreshOn = {
          'SNICK_VERIFIED', 'SNICK_STARTED', 'SNICK_SUBMITTED',
          'SNICK_UNLOCKED', 'DIAMOND_UNLOCKED', 'STREAK_UPDATED',
          'SNICK_EXPIRED', 'VERIFICATION_FAILED', 'XP_AWARDED',
          'LEVEL_UP', 'MYSTERY_REVEALED',
        };
        if (refreshOn.contains(e['kind'])) _load(silent: true);
      });
    });
  }

  @override
  void dispose() {
    _sub?.cancel();
    super.dispose();
  }

  Future<void> _load({bool silent = false}) async {
    if (!silent) setState(() => _loading = true);
    try {
      final results = await Future.wait([
        Api.get('/snicks/today'),
        Api.get('/couples/me/progression'),
        Api.get('/notifications'),
        Api.get('/calendar'),
      ]);
      if (!mounted) return;
      setState(() {
        _today = Map<String, dynamic>.from(results[0]);
        _progression = Map<String, dynamic>.from(results[1]);
        _notifications =
            List<Map<String, dynamic>>.from(results[2]['notifications']);
        _calendar = List<Map<String, dynamic>>.from(results[3]['events']);
        _loading = false;
        _error = null;
      });
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _error = e is ApiException ? e.message : 'Could not load your day';
        _loading = false;
      });
    }
  }

  Map<String, dynamic>? get _heroSnick {
    if (_today == null) return null;
    final snicks = List<Map<String, dynamic>>.from(_today!['snicks']);
    // priority: started > available non-mystery > available mystery >
    // next upcoming slot > any
    for (final s in snicks) {
      if (s['state'] == 'STARTED') return s;
    }
    for (final s in snicks) {
      if (s['state'] == 'AVAILABLE' && !(s['is_mystery'] as bool? ?? false)) {
        return s;
      }
    }
    for (final s in snicks) {
      if (s['state'] == 'AVAILABLE') return s;
    }
    for (final s in snicks) {
      if (s['state'] == 'UPCOMING') return s;
    }
    return snicks.isNotEmpty ? snicks.first : null;
  }

  @override
  Widget build(BuildContext context) {
    final app = context.watch<AppState>();
    if (_loading) return const LoadingView();
    if (_error != null) {
      return ErrorView(message: _error!, onRetry: _load);
    }

    final user = app.user!;
    final snicks =
        List<Map<String, dynamic>>.from(_today?['snicks'] ?? const []);
    final doneToday =
        snicks.where((s) => s['state'] == 'VERIFIED').length;
    final hero = _heroSnick;
    final prog = _progression!;
    final streak = prog['streak'] as Map<String, dynamic>;
    final level = prog['level'] as Map<String, dynamic>;

    return RefreshIndicator(
      color: SnickyColors.terracotta,
      onRefresh: () => _load(silent: true),
      child: ListView(
        padding: const EdgeInsets.fromLTRB(
            SnickySpacing.md, SnickySpacing.sm, SnickySpacing.md, 110),
        children: [
          // ── header: greeting + streak flame ──
          Row(
            children: [
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(_greeting(),
                        style: TextStyle(
                            fontSize: 13,
                            color: Theme.of(context)
                                .colorScheme
                                .onSurface
                                .withValues(alpha: 0.6))),
                    Text(
                      '${user['display_name']} ${user['avatar_emoji'] ?? ''}',
                      style: const TextStyle(
                          fontSize: 24,
                          fontWeight: FontWeight.w800,
                          fontFamily: 'Georgia'),
                    ),
                  ],
                ),
              ),
              _StreakBadge(days: streak['current'] as int),
            ],
          ),
          const SizedBox(height: 6),
          Text(
            'Together with ${user['partner_name']} ${user['partner_emoji'] ?? '💚'} · ${prog['days_together']} day${prog['days_together'] == 1 ? '' : 's'}',
            style: TextStyle(
                fontSize: 12.5,
                color: Theme.of(context)
                    .colorScheme
                    .onSurface
                    .withValues(alpha: 0.55)),
          ),
          const SizedBox(height: SnickySpacing.lg),

          // ── calendar strip ──
          _CalendarStrip(events: _calendar),
          const SizedBox(height: SnickySpacing.lg),

          // ── Today's Snick hero ──
          Row(
            children: [
              const Text("Today's Snick",
                  style: TextStyle(
                      fontSize: 18,
                      fontWeight: FontWeight.w800,
                      fontFamily: 'Georgia')),
              const Spacer(),
              Text('$doneToday / ${snicks.length} done',
                  style: const TextStyle(
                      fontSize: 12.5,
                      fontWeight: FontWeight.w700,
                      color: SnickyColors.terracotta)),
            ],
          ),
          const SizedBox(height: SnickySpacing.sm),
          if (hero != null)
            SnickCard(
              snick: hero,
              hero: true,
              onTap: () async {
                final changed = await showSnickDetail(context, hero);
                if (changed == true) _load(silent: true);
              },
            )
          else
            _EmptyCard(
                text: doneToday > 0
                    ? 'All snicks done for today! You two are amazing 💚'
                    : 'No snicks yet — pull to refresh.'),
          const SizedBox(height: SnickySpacing.sm),
          if (snicks.length > 1)
            TextButton(
              onPressed: widget.onGoToSnicks,
              child: const Text('See all today\'s snicks →',
                  style: TextStyle(
                      color: SnickyColors.terracotta,
                      fontWeight: FontWeight.w700)),
            ),
          const SizedBox(height: SnickySpacing.md),

          // ── progress card ──
          _ProgressCard(prog: prog, level: level),
          const SizedBox(height: SnickySpacing.lg),

          // ── notifications ──
          Row(
            children: [
              const Text('Notifications',
                  style: TextStyle(
                      fontSize: 18,
                      fontWeight: FontWeight.w800,
                      fontFamily: 'Georgia')),
              const Spacer(),
              if (_notifications.any((n) => !(n['read'] as bool)))
                TextButton(
                  onPressed: () async {
                    try {
                      await Api.post('/notifications/read');
                      _load(silent: true);
                      if (mounted) context.read<AppState>().refreshUser();
                    } catch (_) {}
                  },
                  child: const Text('Mark all read',
                      style: TextStyle(
                          fontSize: 12, color: SnickyColors.terracotta)),
                ),
            ],
          ),
          const SizedBox(height: SnickySpacing.xs),
          if (_notifications.isEmpty)
            const _EmptyCard(text: 'Nothing new — go do a Snick together! ✨')
          else
            ..._notifications.take(6).map((n) => _NotificationTile(n: n)),
        ],
      ),
    );
  }

  String _greeting() {
    final h = DateTime.now().hour;
    if (h < 12) return 'Good morning,';
    if (h < 17) return 'Good afternoon,';
    return 'Good evening,';
  }
}

class _StreakBadge extends StatelessWidget {
  final int days;
  const _StreakBadge({required this.days});

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 8),
      decoration: BoxDecoration(
        color: SnickyColors.terracotta.withValues(alpha: 0.14),
        borderRadius: BorderRadius.circular(SnickyRadius.pill),
        border: Border.all(
            color: SnickyColors.terracotta.withValues(alpha: 0.4)),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          const Text('🔥', style: TextStyle(fontSize: 16)),
          const SizedBox(width: 5),
          Text('$days',
              style: const TextStyle(
                  fontSize: 15,
                  fontWeight: FontWeight.w800,
                  color: SnickyColors.terracotta)),
        ],
      ),
    );
  }
}

/// 7-day calendar strip with today highlighted, dots on event days.
class _CalendarStrip extends StatelessWidget {
  final List<Map<String, dynamic>> events;
  const _CalendarStrip({required this.events});

  @override
  Widget build(BuildContext context) {
    final now = DateTime.now();
    final start = now.subtract(Duration(days: now.weekday - 1)); // Monday
    final eventDays = events
        .map((e) => (e['day'] as String? ?? ''))
        .where((d) => d.length >= 10)
        .map((d) => d.substring(0, 10))
        .toSet();
    const names = ['M', 'T', 'W', 'T', 'F', 'S', 'S'];

    return Container(
      padding: const EdgeInsets.symmetric(vertical: 12, horizontal: 8),
      decoration: BoxDecoration(
        color: Theme.of(context).colorScheme.surface,
        borderRadius: BorderRadius.circular(SnickyRadius.lg),
        border: Border.all(
            color: Theme.of(context)
                .colorScheme
                .outline
                .withValues(alpha: 0.12)),
      ),
      child: Row(
        children: List.generate(7, (i) {
          final d = start.add(Duration(days: i));
          final isToday = d.day == now.day &&
              d.month == now.month &&
              d.year == now.year;
          final key =
              '${d.year}-${d.month.toString().padLeft(2, '0')}-${d.day.toString().padLeft(2, '0')}';
          final hasEvent = eventDays.contains(key);
          return Expanded(
            child: Column(
              children: [
                Text(names[i],
                    style: TextStyle(
                        fontSize: 10.5,
                        fontWeight: FontWeight.w600,
                        color: Theme.of(context)
                            .colorScheme
                            .onSurface
                            .withValues(alpha: 0.5))),
                const SizedBox(height: 6),
                Container(
                  width: 34,
                  height: 34,
                  decoration: BoxDecoration(
                    shape: BoxShape.circle,
                    color: isToday ? SnickyColors.terracotta : null,
                  ),
                  child: Center(
                    child: Text('${d.day}',
                        style: TextStyle(
                            fontSize: 13.5,
                            fontWeight:
                                isToday ? FontWeight.w800 : FontWeight.w500,
                            color: isToday
                                ? Colors.white
                                : Theme.of(context).colorScheme.onSurface)),
                  ),
                ),
                const SizedBox(height: 3),
                Container(
                  width: 5,
                  height: 5,
                  decoration: BoxDecoration(
                    shape: BoxShape.circle,
                    color: hasEvent
                        ? SnickyColors.gold
                        : Colors.transparent,
                  ),
                ),
              ],
            ),
          );
        }),
      ),
    );
  }
}

class _ProgressCard extends StatelessWidget {
  final Map<String, dynamic> prog;
  final Map<String, dynamic> level;
  const _ProgressCard({required this.prog, required this.level});

  @override
  Widget build(BuildContext context) {
    final progress = (level['progress'] as num).toDouble();
    return Container(
      padding: const EdgeInsets.all(18),
      decoration: BoxDecoration(
        gradient: const LinearGradient(
          begin: Alignment.topLeft,
          end: Alignment.bottomRight,
          colors: [SnickyColors.deepGreen, SnickyColors.midGreen],
        ),
        borderRadius: BorderRadius.circular(SnickyRadius.lg),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(level['name'] as String,
                        style: const TextStyle(
                            fontSize: 17,
                            fontWeight: FontWeight.w800,
                            fontFamily: 'Georgia',
                            color: Colors.white)),
                    const SizedBox(height: 2),
                    Text(
                      level['next_level'] != null
                          ? 'Next: ${level['next_level']} at ${level['next_level_xp']} XP'
                          : 'Max level reached!',
                      style: TextStyle(
                          fontSize: 11.5,
                          color: Colors.white.withValues(alpha: 0.7)),
                    ),
                  ],
                ),
              ),
              Column(
                crossAxisAlignment: CrossAxisAlignment.end,
                children: [
                  Text('${prog['xp']} XP',
                      style: const TextStyle(
                          fontSize: 18,
                          fontWeight: FontWeight.w800,
                          color: SnickyColors.blush)),
                  Text('💎 ${prog['diamonds']}',
                      style: TextStyle(
                          fontSize: 12,
                          color: Colors.white.withValues(alpha: 0.8))),
                ],
              ),
            ],
          ),
          const SizedBox(height: 14),
          ClipRRect(
            borderRadius: BorderRadius.circular(SnickyRadius.pill),
            child: LinearProgressIndicator(
              value: progress.clamp(0.0, 1.0),
              minHeight: 8,
              backgroundColor: Colors.white.withValues(alpha: 0.15),
              valueColor:
                  const AlwaysStoppedAnimation(SnickyColors.roseCopper),
            ),
          ),
        ],
      ),
    );
  }
}

class _NotificationTile extends StatelessWidget {
  final Map<String, dynamic> n;
  const _NotificationTile({required this.n});

  @override
  Widget build(BuildContext context) {
    final unread = !(n['read'] as bool);
    return Container(
      margin: const EdgeInsets.only(bottom: 8),
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
        color: Theme.of(context).colorScheme.surface,
        borderRadius: BorderRadius.circular(SnickyRadius.md),
        border: Border.all(
          color: unread
              ? SnickyColors.terracotta.withValues(alpha: 0.4)
              : Theme.of(context)
                  .colorScheme
                  .outline
                  .withValues(alpha: 0.1),
        ),
      ),
      child: Row(
        children: [
          Container(
            width: 8,
            height: 8,
            decoration: BoxDecoration(
              shape: BoxShape.circle,
              color: unread ? SnickyColors.terracotta : Colors.transparent,
            ),
          ),
          const SizedBox(width: 10),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(n['title'] as String,
                    style: const TextStyle(
                        fontSize: 13.5, fontWeight: FontWeight.w700)),
                if ((n['body'] as String? ?? '').isNotEmpty) ...[
                  const SizedBox(height: 2),
                  Text(n['body'] as String,
                      maxLines: 2,
                      overflow: TextOverflow.ellipsis,
                      style: TextStyle(
                          fontSize: 12,
                          color: Theme.of(context)
                              .colorScheme
                              .onSurface
                              .withValues(alpha: 0.65))),
                ],
              ],
            ),
          ),
        ],
      ),
    );
  }
}

class _EmptyCard extends StatelessWidget {
  final String text;
  const _EmptyCard({required this.text});

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.all(20),
      decoration: BoxDecoration(
        color: Theme.of(context).colorScheme.surfaceContainerHighest,
        borderRadius: BorderRadius.circular(SnickyRadius.lg),
      ),
      child: Center(
        child: Text(text,
            textAlign: TextAlign.center,
            style: TextStyle(
                fontSize: 13.5,
                color: Theme.of(context)
                    .colorScheme
                    .onSurface
                    .withValues(alpha: 0.7))),
      ),
    );
  }
}

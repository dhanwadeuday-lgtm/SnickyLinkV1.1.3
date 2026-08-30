import 'dart:math' as math;
import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import '../../core/api.dart';
import '../../core/app_state.dart';
import '../../core/theme.dart';
import '../../shared/widgets.dart';

/// Profile / Journey — couple header, stats rings, pillar scores,
/// memories, Our Story timeline, settings (theme, privacy, admin, logout).
class ProfileScreen extends StatefulWidget {
  const ProfileScreen({super.key});

  @override
  State<ProfileScreen> createState() => _ProfileScreenState();
}

class _ProfileScreenState extends State<ProfileScreen> {
  Map<String, dynamic>? _diamonds;
  Map<String, dynamic>? _prog;
  List<Map<String, dynamic>> _memories = [];
  List<Map<String, dynamic>> _timeline = [];
  bool _loading = true;
  String? _error;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) => _load());
  }

  Future<void> _load({bool silent = false}) async {
    if (!silent) setState(() => _loading = true);
    try {
      final results = await Future.wait([
        Api.get('/couples/me/progression'),
        Api.get('/couples/me/memories'),
        Api.get('/couples/me/story'),
        Api.get('/couples/me/diamonds'),
      ]);
      if (!mounted) return;
      setState(() {
        _prog = Map<String, dynamic>.from(results[0]);
        _memories = List<Map<String, dynamic>>.from(results[1]['memories']);
        _timeline = List<Map<String, dynamic>>.from(results[2]['timeline']);
        _diamonds = Map<String, dynamic>.from(results[3]);
        _loading = false;
        _error = null;
      });
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _error = e is ApiException ? e.message : 'Could not load profile';
        _loading = false;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final app = context.watch<AppState>();
    if (_loading) return const LoadingView();
    if (_error != null) return ErrorView(message: _error!, onRetry: _load);

    final user = app.user!;
    final prog = _prog!;
    final pillars = Map<String, dynamic>.from(prog['pillars']);
    final pillarStreaks = Map<String, dynamic>.from(prog['pillar_streaks']);
    final level = Map<String, dynamic>.from(prog['level']);
    final streak = Map<String, dynamic>.from(prog['streak']);

    return RefreshIndicator(
      color: SnickyColors.terracotta,
      onRefresh: () => _load(silent: true),
      child: ListView(
        padding: const EdgeInsets.fromLTRB(16, 8, 16, 120),
        children: [
          // ── couple header ──
          Container(
            padding: const EdgeInsets.all(20),
            decoration: BoxDecoration(
              gradient: const LinearGradient(
                begin: Alignment.topLeft,
                end: Alignment.bottomRight,
                colors: [SnickyColors.deepGreen, SnickyColors.midGreen],
              ),
              borderRadius: BorderRadius.circular(SnickyRadius.lg),
            ),
            child: Column(
              children: [
                Row(
                  mainAxisAlignment: MainAxisAlignment.center,
                  children: [
                    _avatar(user['avatar_emoji'] ?? '🌸'),
                    Transform.translate(
                      offset: const Offset(-10, 0),
                      child: _avatar(user['partner_emoji'] ?? '🌿'),
                    ),
                  ],
                ),
                const SizedBox(height: 12),
                Text(
                  prog['couple_nickname'] as String? ??
                      '${user['display_name']} & ${user['partner_name']}',
                  style: const TextStyle(
                      fontSize: 21,
                      fontWeight: FontWeight.w800,
                      fontFamily: 'Georgia',
                      color: Colors.white),
                ),
                const SizedBox(height: 4),
                Text(
                  '${level['name']} · ${prog['days_together']} day${prog['days_together'] == 1 ? '' : 's'} together',
                  style: TextStyle(
                      fontSize: 12.5,
                      color: Colors.white.withValues(alpha: 0.75)),
                ),
                const SizedBox(height: 18),
                Row(
                  mainAxisAlignment: MainAxisAlignment.spaceEvenly,
                  children: [
                    _StatRing(
                        label: 'Streak',
                        value: '${streak['current']}',
                        sub: '🔥 best ${streak['longest']}',
                        progress: math.min(
                            (streak['current'] as int) / 30.0, 1.0)),
                    _StatRing(
                        label: 'Snicks',
                        value: '${prog['snicks_completed']}',
                        sub: '${prog['completion_rate']}% done',
                        progress:
                            (prog['completion_rate'] as num) / 100.0),
                    _StatRing(
                        label: 'Diamonds',
                        value: '${prog['diamonds']}',
                        sub: 'next at ${prog['next_milestone'] ?? '—'}',
                        progress: prog['next_milestone'] != null
                            ? math.min(
                                (prog['snicks_completed'] as int) /
                                    (prog['next_milestone'] as int),
                                1.0)
                            : 1.0),
                  ],
                ),
              ],
            ),
          ),
          const SizedBox(height: SnickySpacing.lg),

          // ── pillars ──
          const Text('Your Four Pillars',
              style: TextStyle(
                  fontSize: 18,
                  fontWeight: FontWeight.w800,
                  fontFamily: 'Georgia')),
          const SizedBox(height: 4),
          Text('Snicks adapt to strengthen your weakest pillar first.',
              style: TextStyle(
                  fontSize: 12,
                  color: Theme.of(context)
                      .colorScheme
                      .onSurface
                      .withValues(alpha: 0.6))),
          const SizedBox(height: 12),
          ...['Communication', 'Emotional', 'Efforts', 'Trust'].map((p) {
            final score = (pillars[p] as num?)?.toDouble() ?? 70;
            final pStreak = pillarStreaks[p] as int? ?? 0;
            return _PillarBar(
                name: p, score: score, streak: pStreak, emoji: _pillarEmoji(p));
          }),
          const SizedBox(height: SnickySpacing.lg),

          // ── memories ──
          Row(
            children: [
              const Text('Memories',
                  style: TextStyle(
                      fontSize: 18,
                      fontWeight: FontWeight.w800,
                      fontFamily: 'Georgia')),
              const Spacer(),
              Text('${_memories.length} saved',
                  style: TextStyle(
                      fontSize: 12,
                      color: Theme.of(context)
                          .colorScheme
                          .onSurface
                          .withValues(alpha: 0.55))),
            ],
          ),
          const SizedBox(height: 10),
          if (_memories.isEmpty)
            _emptyBox('Complete snicks together to collect memories 📸')
          else
            SizedBox(
              height: 130,
              child: ListView.builder(
                scrollDirection: Axis.horizontal,
                itemCount: _memories.length,
                itemBuilder: (context, i) {
                  final m = _memories[i];
                  return Container(
                    width: 170,
                    margin: const EdgeInsets.only(right: 10),
                    padding: const EdgeInsets.all(14),
                    decoration: BoxDecoration(
                      color: SnickyColors.terracotta.withValues(alpha: 0.14),
                      borderRadius: BorderRadius.circular(SnickyRadius.md),
                      border: Border.all(
                          color: SnickyColors.terracotta
                              .withValues(alpha: 0.35)),
                    ),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(m['emoji'] as String? ?? '💚',
                            style: const TextStyle(fontSize: 20)),
                        const SizedBox(height: 6),
                        Expanded(
                          child: Text(m['title'] as String? ?? 'Memory',
                              maxLines: 3,
                              overflow: TextOverflow.ellipsis,
                              style: const TextStyle(
                                  fontSize: 12.5,
                                  fontWeight: FontWeight.w700)),
                        ),
                        Text(_shortDate(m['created_at'] as String?),
                            style: TextStyle(
                                fontSize: 10.5,
                                color: Theme.of(context)
                                    .colorScheme
                                    .onSurface
                                    .withValues(alpha: 0.55))),
                      ],
                    ),
                  );
                },
              ),
            ),
          const SizedBox(height: SnickySpacing.lg),

          // ── Diamond Vault ──
          const Text('Diamond Vault',
              style: TextStyle(
                  fontSize: 18,
                  fontWeight: FontWeight.w800,
                  fontFamily: 'Georgia')),
          const SizedBox(height: 4),
          Text('Milestones you\'ve unlocked together 💎',
              style: TextStyle(
                  fontSize: 12,
                  color: Theme.of(context)
                      .colorScheme
                      .onSurface
                      .withValues(alpha: 0.6))),
          const SizedBox(height: 12),
          _diamondVault(context),
          const SizedBox(height: SnickySpacing.lg),

          // ── Story Card ──
          _storyCardButton(context),
          const SizedBox(height: SnickySpacing.lg),

          // ── our story ──
          const Text('Our Story',
              style: TextStyle(
                  fontSize: 18,
                  fontWeight: FontWeight.w800,
                  fontFamily: 'Georgia')),
          const SizedBox(height: 10),
          if (_timeline.isEmpty)
            _emptyBox('Your story starts with your first Snick ✨')
          else
            ..._timeline.take(12).map((t) => _TimelineTile(t: t)),
          const SizedBox(height: SnickySpacing.lg),

          // ── settings ──
          const Text('Settings',
              style: TextStyle(
                  fontSize: 18,
                  fontWeight: FontWeight.w800,
                  fontFamily: 'Georgia')),
          const SizedBox(height: 10),
          _settingsCard(context, app, user),
          const SizedBox(height: 20),
          OutlinedButton.icon(
            onPressed: () async {
              await app.logout();
            },
            icon: const Icon(Icons.logout_rounded, size: 18),
            label: const Text('Log out'),
          ),
        ],
      ),
    );
  }

  Widget _settingsCard(
      BuildContext context, AppState app, Map<String, dynamic> user) {
    final lbOptIn = user['leaderboard_opt_in'] as bool? ?? true;
    final commOptIn = user['community_opt_in'] as bool? ?? true;
    return Container(
      decoration: BoxDecoration(
        color: Theme.of(context).colorScheme.surface,
        borderRadius: BorderRadius.circular(SnickyRadius.lg),
        border: Border.all(
            color:
                Theme.of(context).colorScheme.outline.withValues(alpha: 0.12)),
      ),
      child: Column(
        children: [
          SwitchListTile(
            title: const Text('Dark theme',
                style: TextStyle(fontSize: 14.5, fontWeight: FontWeight.w600)),
            secondary: const Icon(Icons.dark_mode_outlined),
            activeThumbColor: SnickyColors.terracotta,
            value: app.themeMode == ThemeMode.dark,
            onChanged: (_) => app.toggleTheme(),
          ),
          const Divider(height: 1),
          SwitchListTile(
            title: const Text('Show us on the leaderboard',
                style: TextStyle(fontSize: 14.5, fontWeight: FontWeight.w600)),
            subtitle: const Text('Both partners must opt in to appear',
                style: TextStyle(fontSize: 11.5)),
            secondary: const Icon(Icons.leaderboard_outlined),
            activeThumbColor: SnickyColors.terracotta,
            value: lbOptIn,
            onChanged: (v) => _updateSetting('leaderboard_opt_in', v),
          ),
          const Divider(height: 1),
          SwitchListTile(
            title: const Text('Appear anonymously',
                style: TextStyle(fontSize: 14.5, fontWeight: FontWeight.w600)),
            subtitle: const Text('Shown as "A lovely couple" on rankings',
                style: TextStyle(fontSize: 11.5)),
            secondary: const Icon(Icons.visibility_off_outlined),
            activeThumbColor: SnickyColors.terracotta,
            value: user['leaderboard_anonymous'] as bool? ?? false,
            onChanged: (v) => _updateSetting('leaderboard_anonymous', v),
          ),
          const Divider(height: 1),
          SwitchListTile(
            title: const Text('Reduce motion',
                style: TextStyle(fontSize: 14.5, fontWeight: FontWeight.w600)),
            subtitle: const Text(
                'Simpler fades instead of celebration effects',
                style: TextStyle(fontSize: 11.5)),
            secondary: const Icon(Icons.motion_photos_off_outlined),
            activeThumbColor: SnickyColors.terracotta,
            value: app.reducedMotion,
            onChanged: (v) => app.setReducedMotion(v),
          ),
          const Divider(height: 1),
          ListTile(
            leading: const Icon(Icons.notifications_outlined),
            title: const Text('Notification preferences',
                style: TextStyle(fontSize: 14.5, fontWeight: FontWeight.w600)),
            trailing: const Icon(Icons.chevron_right, size: 20),
            onTap: () => _showNotificationPrefs(context),
          ),
          const Divider(height: 1),
          SwitchListTile(
            title: const Text('Community sharing',
                style: TextStyle(fontSize: 14.5, fontWeight: FontWeight.w600)),
            subtitle: const Text('Allow posting to the community feed',
                style: TextStyle(fontSize: 11.5)),
            secondary: const Icon(Icons.people_outline),
            activeThumbColor: SnickyColors.terracotta,
            value: commOptIn,
            onChanged: (v) => _updateSetting('community_opt_in', v),
          ),
          if (user['is_admin'] == true) ...[
            const Divider(height: 1),
            ListTile(
              leading: const Icon(Icons.admin_panel_settings_outlined,
                  color: SnickyColors.gold),
              title: const Text('Admin · Snick library',
                  style:
                      TextStyle(fontSize: 14.5, fontWeight: FontWeight.w600)),
              trailing: const Icon(Icons.chevron_right, size: 20),
              onTap: () => Navigator.of(context).push(MaterialPageRoute(
                  builder: (_) => const AdminSnicksScreen())),
            ),
          ],
        ],
      ),
    );
  }

  Widget _diamondVault(BuildContext context) {
    final unlocked =
        List<Map<String, dynamic>>.from(_diamonds?['unlocked'] ?? const []);
    final upcoming =
        List<Map<String, dynamic>>.from(_diamonds?['upcoming'] ?? const []);
    if (unlocked.isEmpty && upcoming.isEmpty) {
      return _emptyBox('Complete Snicks together to unlock diamonds 💎');
    }
    return SizedBox(
      height: 128,
      child: ListView(
        scrollDirection: Axis.horizontal,
        children: [
          for (final d in unlocked)
            _DiamondTile(
                title: d['title'] as String? ?? '',
                milestone: d['milestone'] as int,
                rarity: d['rarity'] as String? ?? 'COMMON',
                unlocked: true),
          for (final d in upcoming.take(3))
            _DiamondTile(
                title: d['title'] as String? ?? '',
                milestone: d['milestone'] as int,
                rarity: d['rarity'] as String? ?? 'COMMON',
                unlocked: false,
                remaining: d['remaining'] as int? ?? 0),
        ],
      ),
    );
  }

  Widget _storyCardButton(BuildContext _) {
    return OutlinedButton.icon(
      onPressed: () async {
        try {
          final data = await Api.get('/couples/me/story_card');
          if (!mounted) return;
          Api.post('/analytics/track', {'kind': 'STORY_CARD_VIEWED'})
              .catchError((_) => null);
          final ctx = context; // State.context, guarded by this.mounted
          showDialog(
            context: ctx,
            builder: (_) => StoryCardDialog(
                data: Map<String, dynamic>.from(data)),
          );
        } catch (_) {}
      },
      icon: const Icon(Icons.auto_stories_outlined, size: 18),
      label: const Text('View our Story Card ✨'),
    );
  }

  Future<void> _showNotificationPrefs(BuildContext _) async {
    Map<String, dynamic>? prefs;
    try {
      prefs = Map<String, dynamic>.from(
          await Api.get('/notifications/preferences'));
    } catch (_) {
      return;
    }
    if (!mounted) return;
    final ctx = context; // State.context, guarded by this.mounted above
    showModalBottomSheet(
      context: ctx,
      isScrollControlled: true,
      backgroundColor: Theme.of(ctx).scaffoldBackgroundColor,
      shape: const RoundedRectangleBorder(
          borderRadius: BorderRadius.vertical(top: Radius.circular(24))),
      builder: (_) => NotificationPrefsSheet(prefs: prefs!),
    );
  }

  Future<void> _updateSetting(String key, bool value) async {
    try {
      await Api.patch('/users/me/settings', {key: value});
      if (mounted) {
        final app = context.read<AppState>();
        app.setUserField(key, value);
        await app.refreshUser();
      }
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(
            content: Text(
                e is ApiException ? e.message : 'Could not save setting')));
      }
    }
  }

  Widget _avatar(String emoji) => Container(
        width: 62,
        height: 62,
        decoration: BoxDecoration(
          shape: BoxShape.circle,
          color: SnickyColors.blush.withValues(alpha: 0.25),
          border: Border.all(color: SnickyColors.roseCopper, width: 2),
        ),
        child: Center(child: Text(emoji, style: const TextStyle(fontSize: 28))),
      );

  Widget _emptyBox(String text) => Container(
        padding: const EdgeInsets.all(18),
        width: double.infinity,
        decoration: BoxDecoration(
          color: Theme.of(context).colorScheme.surfaceContainerHighest,
          borderRadius: BorderRadius.circular(SnickyRadius.md),
        ),
        child: Text(text,
            textAlign: TextAlign.center,
            style: TextStyle(
                fontSize: 13,
                color: Theme.of(context)
                    .colorScheme
                    .onSurface
                    .withValues(alpha: 0.65))),
      );

  String _pillarEmoji(String p) => switch (p) {
        'Communication' => '💬',
        'Emotional' => '💗',
        'Efforts' => '🌟',
        'Trust' => '🤝',
        _ => '💚',
      };

  String _shortDate(String? iso) {
    if (iso == null) return '';
    try {
      final dt = DateTime.parse(iso).toLocal();
      const months = [
        'Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
        'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'
      ];
      return '${months[dt.month - 1]} ${dt.day}';
    } catch (_) {
      return '';
    }
  }
}

class _StatRing extends StatelessWidget {
  final String label;
  final String value;
  final String sub;
  final double progress;
  const _StatRing(
      {required this.label,
      required this.value,
      required this.sub,
      required this.progress});

  @override
  Widget build(BuildContext context) {
    return Column(
      children: [
        SizedBox(
          width: 74,
          height: 74,
          child: Stack(
            fit: StackFit.expand,
            children: [
              CircularProgressIndicator(
                value: progress.clamp(0.0, 1.0),
                strokeWidth: 5,
                backgroundColor: Colors.white.withValues(alpha: 0.15),
                valueColor:
                    const AlwaysStoppedAnimation(SnickyColors.roseCopper),
              ),
              Center(
                child: Text(value,
                    style: const TextStyle(
                        fontSize: 19,
                        fontWeight: FontWeight.w800,
                        color: Colors.white)),
              ),
            ],
          ),
        ),
        const SizedBox(height: 8),
        Text(label,
            style: const TextStyle(
                fontSize: 12.5,
                fontWeight: FontWeight.w700,
                color: Colors.white)),
        Text(sub,
            style: TextStyle(
                fontSize: 10,
                color: Colors.white.withValues(alpha: 0.65))),
      ],
    );
  }
}

class _PillarBar extends StatelessWidget {
  final String name;
  final double score;
  final int streak;
  final String emoji;
  const _PillarBar(
      {required this.name,
      required this.score,
      required this.streak,
      required this.emoji});

  @override
  Widget build(BuildContext context) {
    return Container(
      margin: const EdgeInsets.only(bottom: 10),
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
        color: Theme.of(context).colorScheme.surface,
        borderRadius: BorderRadius.circular(SnickyRadius.md),
        border: Border.all(
            color:
                Theme.of(context).colorScheme.outline.withValues(alpha: 0.12)),
      ),
      child: Column(
        children: [
          Row(
            children: [
              Text(emoji, style: const TextStyle(fontSize: 18)),
              const SizedBox(width: 8),
              Text(name,
                  style: const TextStyle(
                      fontSize: 14, fontWeight: FontWeight.w700)),
              const Spacer(),
              if (streak > 0) ...[
                Text('🔥$streak',
                    style: const TextStyle(
                        fontSize: 11.5, fontWeight: FontWeight.w700)),
                const SizedBox(width: 8),
              ],
              Text(score.round().toString(),
                  style: const TextStyle(
                      fontSize: 15,
                      fontWeight: FontWeight.w800,
                      color: SnickyColors.terracotta)),
            ],
          ),
          const SizedBox(height: 8),
          ClipRRect(
            borderRadius: BorderRadius.circular(SnickyRadius.pill),
            child: LinearProgressIndicator(
              value: (score / 100).clamp(0.0, 1.0),
              minHeight: 6,
              backgroundColor: Theme.of(context)
                  .colorScheme
                  .surfaceContainerHighest,
              valueColor: AlwaysStoppedAnimation(
                score >= 80
                    ? SnickyColors.success
                    : score >= 60
                        ? SnickyColors.terracotta
                        : SnickyColors.danger,
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class _TimelineTile extends StatelessWidget {
  final Map<String, dynamic> t;
  const _TimelineTile({required this.t});

  @override
  Widget build(BuildContext context) {
    return IntrinsicHeight(
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Column(
            children: [
              Container(
                width: 12,
                height: 12,
                margin: const EdgeInsets.only(top: 4),
                decoration: const BoxDecoration(
                    shape: BoxShape.circle, color: SnickyColors.terracotta),
              ),
              Expanded(
                child: Container(
                    width: 2,
                    color: SnickyColors.terracotta.withValues(alpha: 0.25)),
              ),
            ],
          ),
          const SizedBox(width: 12),
          Expanded(
            child: Padding(
              padding: const EdgeInsets.only(bottom: 18),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(t['title'] as String? ?? '',
                      style: const TextStyle(
                          fontSize: 14, fontWeight: FontWeight.w700)),
                  if ((t['detail'] as String? ?? '').isNotEmpty)
                    Text(t['detail'] as String,
                        style: TextStyle(
                            fontSize: 12,
                            color: Theme.of(context)
                                .colorScheme
                                .onSurface
                                .withValues(alpha: 0.65))),
                ],
              ),
            ),
          ),
        ],
      ),
    );
  }
}

/// Admin — toggle snick definitions on/off (admin users only).
class AdminSnicksScreen extends StatefulWidget {
  const AdminSnicksScreen({super.key});

  @override
  State<AdminSnicksScreen> createState() => _AdminSnicksScreenState();
}

class _AdminSnicksScreenState extends State<AdminSnicksScreen> {
  List<Map<String, dynamic>> _defs = [];
  bool _loading = true;
  String? _error;
  String _query = '';

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    setState(() => _loading = true);
    try {
      final data = await Api.get('/admin/snicks');
      if (!mounted) return;
      setState(() {
        _defs = List<Map<String, dynamic>>.from(data['snicks']);
        _loading = false;
        _error = null;
      });
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _error = e is ApiException ? e.message : 'Could not load library';
        _loading = false;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final filtered = _query.isEmpty
        ? _defs
        : _defs
            .where((d) => (d['title'] as String)
                .toLowerCase()
                .contains(_query.toLowerCase()))
            .toList();
    return Scaffold(
      appBar: AppBar(title: Text('Snick Library (${_defs.length})')),
      body: _loading
          ? const LoadingView()
          : _error != null
              ? ErrorView(message: _error!, onRetry: _load)
              : Column(
                  children: [
                    Padding(
                      padding: const EdgeInsets.fromLTRB(16, 4, 16, 8),
                      child: TextField(
                        onChanged: (v) => setState(() => _query = v),
                        decoration: const InputDecoration(
                            hintText: 'Search snicks...',
                            prefixIcon: Icon(Icons.search)),
                      ),
                    ),
                    Expanded(
                      child: ListView.builder(
                        padding: const EdgeInsets.fromLTRB(16, 0, 16, 24),
                        itemCount: filtered.length,
                        itemBuilder: (context, i) {
                          final d = filtered[i];
                          return SwitchListTile(
                            dense: true,
                            title: Text(d['title'] as String,
                                maxLines: 2,
                                overflow: TextOverflow.ellipsis,
                                style: const TextStyle(fontSize: 13)),
                            subtitle: Text(
                                '${d['category']}${d['is_mystery'] == true ? ' · Mystery' : ''}',
                                style: const TextStyle(fontSize: 11)),
                            activeThumbColor: SnickyColors.terracotta,
                            value: d['active'] as bool,
                            onChanged: (v) async {
                              setState(() => d['active'] = v);
                              try {
                                await Api.post(
                                    '/admin/snicks/${d['id']}/toggle',
                                    {'active': v});
                              } catch (_) {
                                setState(() => d['active'] = !v);
                              }
                            },
                          );
                        },
                      ),
                    ),
                  ],
                ),
    );
  }
}

/// Diamond Vault tile — unlocked diamonds glow; upcoming ones show progress.
class _DiamondTile extends StatelessWidget {
  final String title;
  final int milestone;
  final String rarity;
  final bool unlocked;
  final int remaining;
  const _DiamondTile(
      {required this.title,
      required this.milestone,
      required this.rarity,
      required this.unlocked,
      this.remaining = 0});

  Color get _rarityColor => switch (rarity) {
        'MYTHIC' || 'LEGENDARY' => SnickyColors.gold,
        'EPIC' || 'RARE' => SnickyColors.roseCopper,
        _ => SnickyColors.midGreen,
      };

  @override
  Widget build(BuildContext context) {
    return Container(
      width: 132,
      margin: const EdgeInsets.only(right: 10),
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        color: unlocked
            ? _rarityColor.withValues(alpha: 0.16)
            : Theme.of(context).colorScheme.surfaceContainerHighest,
        borderRadius: BorderRadius.circular(SnickyRadius.md),
        border: Border.all(
            color: unlocked
                ? _rarityColor.withValues(alpha: 0.55)
                : Theme.of(context)
                    .colorScheme
                    .outline
                    .withValues(alpha: 0.15)),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(unlocked ? '💎' : '🔒', style: const TextStyle(fontSize: 20)),
          const SizedBox(height: 6),
          Expanded(
            child: Text(title,
                maxLines: 2,
                overflow: TextOverflow.ellipsis,
                style: TextStyle(
                    fontSize: 12.5,
                    fontWeight: FontWeight.w700,
                    color: unlocked
                        ? null
                        : Theme.of(context)
                            .colorScheme
                            .onSurface
                            .withValues(alpha: 0.55))),
          ),
          Text(
              unlocked
                  ? '$milestone Snicks · ${rarity.toLowerCase()}'
                  : '$remaining more to go',
              style: TextStyle(
                  fontSize: 10,
                  color: Theme.of(context)
                      .colorScheme
                      .onSurface
                      .withValues(alpha: 0.55))),
        ],
      ),
    );
  }
}

/// Shareable Story Card (spec section 12) — premium branded summary of the
/// couple's journey, rendered from /couples/me/story_card.
class StoryCardDialog extends StatelessWidget {
  final Map<String, dynamic> data;
  const StoryCardDialog({super.key, required this.data});

  @override
  Widget build(BuildContext context) {
    final diamonds = List<Map<String, dynamic>>.from(data['diamonds'] ?? []);
    return Dialog(
      backgroundColor: Colors.transparent,
      child: Container(
        padding: const EdgeInsets.all(26),
        decoration: BoxDecoration(
          gradient: const LinearGradient(
            begin: Alignment.topLeft,
            end: Alignment.bottomRight,
            colors: [SnickyColors.darkGreen, SnickyColors.deepGreen],
          ),
          borderRadius: BorderRadius.circular(SnickyRadius.lg),
          border: Border.all(
              color: SnickyColors.roseCopper.withValues(alpha: 0.4)),
        ),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            const Text('🪷', style: TextStyle(fontSize: 34)),
            const SizedBox(height: 8),
            Text(data['couple_name'] as String? ?? 'Our Story',
                textAlign: TextAlign.center,
                style: const TextStyle(
                    fontSize: 20,
                    fontWeight: FontWeight.w800,
                    fontFamily: 'Georgia',
                    color: SnickyColors.blush)),
            const SizedBox(height: 4),
            Text('${data['level']} · ${data['days_together']} days together',
                style: TextStyle(
                    fontSize: 12,
                    color: SnickyColors.blush.withValues(alpha: 0.7))),
            const SizedBox(height: 18),
            Row(
              mainAxisAlignment: MainAxisAlignment.spaceEvenly,
              children: [
                _stat('${data['snicks_completed']}', 'Snicks'),
                _stat('${data['xp']}', 'XP'),
                _stat('${data['streak']}🔥', 'Streak'),
              ],
            ),
            if (diamonds.isNotEmpty) ...[
              const SizedBox(height: 16),
              Wrap(
                spacing: 6,
                children: [
                  for (final d in diamonds)
                    Chip(
                      backgroundColor:
                          SnickyColors.gold.withValues(alpha: 0.18),
                      side: BorderSide(
                          color: SnickyColors.gold.withValues(alpha: 0.4)),
                      label: Text('💎 ${d['title']}',
                          style: const TextStyle(
                              fontSize: 11, color: SnickyColors.blush)),
                    ),
                ],
              ),
            ],
            const SizedBox(height: 18),
            Text('SNICKYLINK',
                style: TextStyle(
                    fontSize: 10,
                    letterSpacing: 3,
                    fontWeight: FontWeight.w700,
                    color: SnickyColors.roseCopper.withValues(alpha: 0.8))),
            const SizedBox(height: 12),
            ElevatedButton.icon(
              onPressed: () {
                Api.post('/analytics/track', {'kind': 'STORY_SHARED'})
                    .catchError((_) => null);
                Navigator.of(context).pop();
                ScaffoldMessenger.of(context).showSnackBar(const SnackBar(
                    content: Text('Story Card ready to share 💌')));
              },
              icon: const Icon(Icons.ios_share, size: 17),
              label: const Text('Share'),
            ),
          ],
        ),
      ),
    );
  }

  Widget _stat(String value, String label) => Column(
        children: [
          Text(value,
              style: const TextStyle(
                  fontSize: 22,
                  fontWeight: FontWeight.w800,
                  color: SnickyColors.roseCopper)),
          Text(label,
              style: TextStyle(
                  fontSize: 11,
                  color: SnickyColors.blush.withValues(alpha: 0.7))),
        ],
      );
}

/// Notification preferences + quiet hours (spec section 14).
class NotificationPrefsSheet extends StatefulWidget {
  final Map<String, dynamic> prefs;
  const NotificationPrefsSheet({super.key, required this.prefs});

  @override
  State<NotificationPrefsSheet> createState() =>
      _NotificationPrefsSheetState();
}

class _NotificationPrefsSheetState extends State<NotificationPrefsSheet> {
  late Map<String, dynamic> p;

  @override
  void initState() {
    super.initState();
    p = Map<String, dynamic>.from(widget.prefs);
  }

  Future<void> _save(String key, dynamic value) async {
    setState(() => p[key] = value);
    try {
      await Api.patch('/notifications/preferences', {key: value});
    } catch (_) {}
  }

  @override
  Widget build(BuildContext context) {
    final quietOn = p['quiet_start_hour'] != null;
    return Padding(
      padding: EdgeInsets.only(
          bottom: MediaQuery.of(context).viewInsets.bottom),
      child: ListView(
        shrinkWrap: true,
        padding: const EdgeInsets.fromLTRB(20, 18, 20, 30),
        children: [
          const Text('Notifications',
              style: TextStyle(
                  fontSize: 18,
                  fontWeight: FontWeight.w800,
                  fontFamily: 'Georgia')),
          const SizedBox(height: 8),
          for (final (key, label) in const [
            ('snick_available', 'Snick available'),
            ('snick_ending_soon', 'Window ending soon'),
            ('partner_activity', 'Partner activity'),
            ('confirmations', 'Confirmation requests'),
            ('milestones', 'Milestones & diamonds'),
            ('messages', 'Messages'),
          ])
            SwitchListTile(
              dense: true,
              title: Text(label,
                  style: const TextStyle(
                      fontSize: 14, fontWeight: FontWeight.w600)),
              activeThumbColor: SnickyColors.terracotta,
              value: p[key] as bool? ?? true,
              onChanged: (v) => _save(key, v),
            ),
          const Divider(),
          SwitchListTile(
            dense: true,
            title: const Text('Quiet hours',
                style: TextStyle(fontSize: 14, fontWeight: FontWeight.w600)),
            subtitle: Text(
                quietOn
                    ? 'From ${p['quiet_start_hour']}:00 to ${p['quiet_end_hour']}:00'
                    : 'Off',
                style: const TextStyle(fontSize: 11.5)),
            activeThumbColor: SnickyColors.terracotta,
            value: quietOn,
            onChanged: (v) async {
              if (v) {
                await _save('quiet_start_hour', 22);
                await _save('quiet_end_hour', 8);
              } else {
                // API accepts explicit hour values only; use sentinel wipe
                await _save('quiet_start_hour', 0);
                await _save('quiet_end_hour', 0);
                setState(() {
                  p['quiet_start_hour'] = null;
                  p['quiet_end_hour'] = null;
                });
              }
            },
          ),
          if (quietOn)
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 14),
              child: Row(
                children: [
                  const Text('From', style: TextStyle(fontSize: 12.5)),
                  const SizedBox(width: 8),
                  DropdownButton<int>(
                    value: p['quiet_start_hour'] as int? ?? 22,
                    items: [
                      for (var h = 0; h < 24; h++)
                        DropdownMenuItem(value: h, child: Text('$h:00'))
                    ],
                    onChanged: (v) => _save('quiet_start_hour', v),
                  ),
                  const SizedBox(width: 16),
                  const Text('to', style: TextStyle(fontSize: 12.5)),
                  const SizedBox(width: 8),
                  DropdownButton<int>(
                    value: p['quiet_end_hour'] as int? ?? 8,
                    items: [
                      for (var h = 0; h < 24; h++)
                        DropdownMenuItem(value: h, child: Text('$h:00'))
                    ],
                    onChanged: (v) => _save('quiet_end_hour', v),
                  ),
                ],
              ),
            ),
        ],
      ),
    );
  }
}

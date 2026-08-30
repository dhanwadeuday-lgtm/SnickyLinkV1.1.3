import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import '../../core/api.dart';
import '../../core/app_state.dart';
import '../../core/theme.dart';
import '../../shared/widgets.dart';
import 'snick_card.dart';
import 'snick_detail.dart';

/// Snicks tab — matches the "Snicks" screenshot: Today's Snicks header,
/// category chips, snick list, weekly/monthly sections, leaderboard preview.
class SnicksScreen extends StatefulWidget {
  const SnicksScreen({super.key});
  @override
  State<SnicksScreen> createState() => SnicksScreenState();
}

class SnicksScreenState extends State<SnicksScreen>
    with AutomaticKeepAliveClientMixin {
  Map<String, dynamic>? _data;
  List<dynamic> _categories = [];
  List<dynamic> _leaderboard = [];
  List<dynamic> _pendingConfirmations = [];
  String? _selectedCategory;
  bool _loading = true;
  String? _error;

  @override
  bool get wantKeepAlive => true;

  @override
  void initState() {
    super.initState();
    refresh();
    context.read<AppState>().events.listen((e) {
      const interesting = {
        'SNICK_VERIFIED', 'SNICK_EXPIRED', 'PARTNER_CONFIRMATION_REQUIRED',
        'PARTNER_CONFIRMED', 'VERIFICATION_FAILED'
      };
      if (interesting.contains(e['kind']) && mounted) refresh();
    });
  }

  Future<void> refresh() async {
    try {
      final results = await Future.wait([
        Api.get('/snicks/today'),
        Api.get('/snicks/categories'),
        Api.get('/leaderboard'),
        Api.get('/snicks/pending/confirmations'),
      ]);
      if (!mounted) return;
      setState(() {
        _data = Map<String, dynamic>.from(results[0]);
        _categories = results[1]['categories'];
        _leaderboard = results[2]['board'];
        _pendingConfirmations = results[3]['pending'];
        _loading = false;
        _error = null;
      });
    } on ApiException catch (e) {
      if (mounted) {
        setState(() {
          _error = e.message;
          _loading = false;
        });
      }
    } catch (_) {
      if (mounted) {
        setState(() {
          _error = 'Could not load Snicks. Check your connection.';
          _loading = false;
        });
      }
    }
  }

  Future<void> _open(Map<String, dynamic> snick) async {
    final changed = await showSnickDetail(context, snick);
    if (changed == true) refresh();
  }

  @override
  Widget build(BuildContext context) {
    super.build(context);
    final theme = Theme.of(context);
    if (_loading) return const LoadingView();
    if (_error != null) return ErrorView(message: _error!, onRetry: refresh);

    final snicks = List<Map<String, dynamic>>.from(_data!['snicks']);
    final weekly = List<Map<String, dynamic>>.from(_data!['weekly'] ?? []);
    final monthly = List<Map<String, dynamic>>.from(_data!['monthly'] ?? []);
    final filtered = _selectedCategory == null
        ? snicks
        : snicks
            .where((s) =>
                s['category'] == _selectedCategory || s['is_mystery'] == true)
            .toList();

    return RefreshIndicator(
      onRefresh: refresh,
      color: SnickyColors.terracotta,
      child: ListView(
        padding: const EdgeInsets.fromLTRB(20, 8, 20, 100),
        children: [
          Row(
            children: [
              Text("Today's Snicks",
                  style: theme.textTheme.titleLarge
                      ?.copyWith(fontWeight: FontWeight.w800)),
              const Spacer(),
              Text(
                  '${snicks.where((s) => s['state'] == 'VERIFIED').length}/${snicks.length} done',
                  style: TextStyle(
                      fontSize: 12.5,
                      fontWeight: FontWeight.w600,
                      color: theme.colorScheme.onSurface
                          .withValues(alpha: 0.55))),
            ],
          ),
          const SizedBox(height: 14),
          // category chips
          SizedBox(
            height: 86,
            child: ListView(
              scrollDirection: Axis.horizontal,
              children: [
                CategoryChip(
                  emoji: '✨',
                  label: 'All',
                  selected: _selectedCategory == null,
                  onTap: () => setState(() => _selectedCategory = null),
                ),
                const SizedBox(width: 12),
                for (final c in _categories) ...[
                  CategoryChip(
                    emoji: c['emoji'],
                    label: (c['name'] as String).split(' ').first,
                    selected: _selectedCategory == c['name'],
                    onTap: () => setState(() => _selectedCategory =
                        _selectedCategory == c['name'] ? null : c['name']),
                  ),
                  const SizedBox(width: 12),
                ],
              ],
            ),
          ),
          // pending partner confirmations banner
          if (_pendingConfirmations.isNotEmpty) ...[
            const SizedBox(height: 6),
            GestureDetector(
              onTap: () => _open(
                  Map<String, dynamic>.from(_pendingConfirmations.first)),
              child: Container(
                padding: const EdgeInsets.all(14),
                decoration: BoxDecoration(
                  color: SnickyColors.gold.withValues(alpha: 0.14),
                  borderRadius: BorderRadius.circular(SnickyRadius.md),
                  border: Border.all(
                      color: SnickyColors.gold.withValues(alpha: 0.4)),
                ),
                child: Row(
                  children: [
                    const Text('💌', style: TextStyle(fontSize: 22)),
                    const SizedBox(width: 10),
                    Expanded(
                      child: Text(
                          'Your partner needs you to confirm '
                          '${_pendingConfirmations.length} Snick${_pendingConfirmations.length > 1 ? 's' : ''}!',
                          style:
                              const TextStyle(fontWeight: FontWeight.w700)),
                    ),
                    const Icon(Icons.chevron_right, size: 20),
                  ],
                ),
              ),
            ),
          ],
          const SizedBox(height: 14),
          for (final s in filtered) ...[
            SnickCard(snick: s, onTap: () => _open(s)),
            const SizedBox(height: 12),
          ],
          if (filtered.isEmpty)
            Padding(
              padding: const EdgeInsets.all(32),
              child: Center(
                  child: Text('No Snicks in this category today 🌿',
                      style: TextStyle(
                          color: theme.colorScheme.onSurface
                              .withValues(alpha: 0.55)))),
            ),
          if (weekly.isNotEmpty) ...[
            const SizedBox(height: 14),
            Text('This Week',
                style: theme.textTheme.titleMedium
                    ?.copyWith(fontWeight: FontWeight.w800)),
            const SizedBox(height: 10),
            for (final s in weekly) ...[
              SnickCard(snick: s, onTap: () => _open(s)),
              const SizedBox(height: 12),
            ],
          ],
          if (monthly.isNotEmpty) ...[
            const SizedBox(height: 6),
            Text('This Month · IRL 💞',
                style: theme.textTheme.titleMedium
                    ?.copyWith(fontWeight: FontWeight.w800)),
            const SizedBox(height: 10),
            for (final s in monthly) ...[
              SnickCard(snick: s, onTap: () => _open(s)),
              const SizedBox(height: 12),
            ],
          ],
          // leaderboard preview
          const SizedBox(height: 14),
          Row(
            children: [
              Text('Leaderboard',
                  style: theme.textTheme.titleMedium
                      ?.copyWith(fontWeight: FontWeight.w800)),
              const Spacer(),
              Container(
                padding:
                    const EdgeInsets.symmetric(horizontal: 12, vertical: 5),
                decoration: BoxDecoration(
                  color: theme.colorScheme.surfaceContainerHighest,
                  borderRadius: BorderRadius.circular(SnickyRadius.pill),
                ),
                child: const Text('This Week',
                    style:
                        TextStyle(fontSize: 11.5, fontWeight: FontWeight.w700)),
              ),
            ],
          ),
          const SizedBox(height: 10),
          Card(
            child: Padding(
              padding: const EdgeInsets.symmetric(vertical: 8),
              child: _leaderboard.isEmpty
                  ? Padding(
                      padding: const EdgeInsets.all(20),
                      child: Center(
                          child: Text(
                              'Complete Snicks to appear on the leaderboard 🔥',
                              style: TextStyle(
                                  fontSize: 13,
                                  color: theme.colorScheme.onSurface
                                      .withValues(alpha: 0.55)))),
                    )
                  : Column(
                      children: [
                        for (final row in _leaderboard.take(5))
                          ListTile(
                            dense: true,
                            leading: Text(
                              row['rank'] == 1
                                  ? '👑'
                                  : row['rank'] == 2
                                      ? '🥈'
                                      : row['rank'] == 3
                                          ? '🥉'
                                          : '${row['rank']}',
                              style: const TextStyle(fontSize: 18),
                            ),
                            title: Text(
                              row['name'],
                              style: TextStyle(
                                fontSize: 14,
                                fontWeight: row['is_me'] == true
                                    ? FontWeight.w800
                                    : FontWeight.w600,
                                color: row['is_me'] == true
                                    ? SnickyColors.terracotta
                                    : null,
                              ),
                            ),
                            trailing: Text('${row['xp']} 🔥',
                                style: const TextStyle(
                                    fontSize: 13,
                                    fontWeight: FontWeight.w700)),
                          ),
                      ],
                    ),
            ),
          ),
        ],
      ),
    );
  }
}

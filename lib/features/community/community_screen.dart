import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import '../../core/api.dart';
import '../../core/app_state.dart';
import '../../core/theme.dart';
import '../../shared/widgets.dart';

/// Community feed — anonymous couple posts, likes, leaderboard.
class CommunityScreen extends StatefulWidget {
  const CommunityScreen({super.key});

  @override
  State<CommunityScreen> createState() => _CommunityScreenState();
}

class _CommunityScreenState extends State<CommunityScreen> {
  List<Map<String, dynamic>> _posts = [];
  List<Map<String, dynamic>> _board = [];
  int? _myRank;
  bool _loading = true;
  String? _error;
  int _tab = 0; // 0 feed, 1 leaderboard

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) => _load());
  }

  Future<void> _load({bool silent = false}) async {
    if (!silent) setState(() => _loading = true);
    try {
      final results = await Future.wait([
        Api.get('/community/posts'),
        Api.get('/leaderboard'),
      ]);
      if (!mounted) return;
      setState(() {
        _posts = List<Map<String, dynamic>>.from(results[0]['posts']);
        _board = List<Map<String, dynamic>>.from(results[1]['board']);
        _myRank = results[1]['my_rank'] as int?;
        _loading = false;
        _error = null;
      });
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _error = e is ApiException ? e.message : 'Could not load community';
        _loading = false;
      });
    }
  }

  Future<void> _toggleLike(Map<String, dynamic> post) async {
    // optimistic update
    setState(() {
      final liked = post['liked'] as bool;
      post['liked'] = !liked;
      post['likes'] = (post['likes'] as int) + (liked ? -1 : 1);
    });
    try {
      await Api.post('/community/posts/${post['id']}/like');
    } catch (_) {
      _load(silent: true); // revert to server truth
    }
  }

  Future<void> _createPost() async {
    final controller = TextEditingController();
    final posted = await showModalBottomSheet<bool>(
      context: context,
      isScrollControlled: true,
      backgroundColor: Theme.of(context).colorScheme.surface,
      shape: const RoundedRectangleBorder(
          borderRadius:
              BorderRadius.vertical(top: Radius.circular(SnickyRadius.lg))),
      builder: (ctx) => Padding(
        padding: EdgeInsets.fromLTRB(
            20, 20, 20, 20 + MediaQuery.of(ctx).viewInsets.bottom),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text('Share with the community',
                style: TextStyle(
                    fontSize: 18,
                    fontWeight: FontWeight.w800,
                    fontFamily: 'Georgia')),
            const SizedBox(height: 4),
            Text('Posted as your couple name — no personal details shared.',
                style: TextStyle(
                    fontSize: 12,
                    color: Theme.of(ctx)
                        .colorScheme
                        .onSurface
                        .withValues(alpha: 0.6))),
            const SizedBox(height: 14),
            TextField(
              controller: controller,
              autofocus: true,
              minLines: 3,
              maxLines: 6,
              maxLength: 400,
              decoration: const InputDecoration(
                  hintText: 'How did your Snick go today?'),
            ),
            const SizedBox(height: 8),
            ElevatedButton(
              onPressed: () async {
                final text = controller.text.trim();
                if (text.isEmpty) return;
                try {
                  await Api.post('/community/posts', {'body': text});
                  if (ctx.mounted) Navigator.pop(ctx, true);
                } catch (e) {
                  if (ctx.mounted) {
                    ScaffoldMessenger.of(ctx).showSnackBar(SnackBar(
                        content: Text(e is ApiException
                            ? e.message
                            : 'Could not post')));
                  }
                }
              },
              child: const Text('Share 💚'),
            ),
          ],
        ),
      ),
    );
    if (posted == true) _load(silent: true);
  }

  @override
  Widget build(BuildContext context) {
    if (_loading) return const LoadingView();
    if (_error != null) return ErrorView(message: _error!, onRetry: _load);

    return Stack(
      children: [
        Column(
          children: [
            const SizedBox(height: 4),
            // ── tab toggle ──
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 16),
              child: Container(
                padding: const EdgeInsets.all(4),
                decoration: BoxDecoration(
                  color: Theme.of(context).colorScheme.surfaceContainerHighest,
                  borderRadius: BorderRadius.circular(SnickyRadius.pill),
                ),
                child: Row(
                  children: [
                    _tabButton('💬 Feed', 0),
                    _tabButton('🏆 Leaderboard', 1),
                  ],
                ),
              ),
            ),
            const SizedBox(height: 12),
            Expanded(
              child: RefreshIndicator(
                color: SnickyColors.terracotta,
                onRefresh: () => _load(silent: true),
                child: _tab == 0 ? _feed() : _leaderboard(),
              ),
            ),
          ],
        ),
        if (_tab == 0)
          Positioned(
            right: 16,
            bottom: 100,
            child: FloatingActionButton(
              onPressed: _createPost,
              backgroundColor: SnickyColors.terracotta,
              child: const Icon(Icons.edit_rounded, color: Colors.white),
            ),
          ),
      ],
    );
  }

  Widget _tabButton(String label, int index) {
    final selected = _tab == index;
    return Expanded(
      child: GestureDetector(
        onTap: () => setState(() => _tab = index),
        child: AnimatedContainer(
          duration: SnickyDurations.fast,
          padding: const EdgeInsets.symmetric(vertical: 10),
          decoration: BoxDecoration(
            color: selected ? SnickyColors.terracotta : Colors.transparent,
            borderRadius: BorderRadius.circular(SnickyRadius.pill),
          ),
          child: Text(label,
              textAlign: TextAlign.center,
              style: TextStyle(
                  fontSize: 13,
                  fontWeight: FontWeight.w700,
                  color: selected
                      ? Colors.white
                      : Theme.of(context)
                          .colorScheme
                          .onSurface
                          .withValues(alpha: 0.7))),
        ),
      ),
    );
  }

  Widget _feed() {
    if (_posts.isEmpty) {
      return ListView(
        children: const [
          SizedBox(height: 120),
          Center(child: Text('🌱', style: TextStyle(fontSize: 44))),
          SizedBox(height: 12),
          Center(child: Text('No posts yet — be the first to share!')),
        ],
      );
    }
    return ListView.builder(
      padding: const EdgeInsets.fromLTRB(16, 4, 16, 160),
      itemCount: _posts.length,
      itemBuilder: (context, i) {
        final p = _posts[i];
        return Container(
          margin: const EdgeInsets.only(bottom: 12),
          padding: const EdgeInsets.all(16),
          decoration: BoxDecoration(
            color: Theme.of(context).colorScheme.surface,
            borderRadius: BorderRadius.circular(SnickyRadius.lg),
            border: Border.all(
                color: Theme.of(context)
                    .colorScheme
                    .outline
                    .withValues(alpha: 0.12)),
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                children: [
                  Container(
                    width: 38,
                    height: 38,
                    decoration: BoxDecoration(
                      shape: BoxShape.circle,
                      color: SnickyColors.midGreen.withValues(alpha: 0.25),
                    ),
                    child: const Center(
                        child: Text('💑', style: TextStyle(fontSize: 18))),
                  ),
                  const SizedBox(width: 10),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(p['couple_nickname'] as String? ?? 'A couple',
                            style: const TextStyle(
                                fontSize: 13.5, fontWeight: FontWeight.w700)),
                        Text(_timeAgo(p['created_at'] as String),
                            style: TextStyle(
                                fontSize: 11,
                                color: Theme.of(context)
                                    .colorScheme
                                    .onSurface
                                    .withValues(alpha: 0.5))),
                      ],
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 12),
              Text(p['body'] as String,
                  style: const TextStyle(fontSize: 14.5, height: 1.4)),
              const SizedBox(height: 12),
              Row(
                children: [
                  GestureDetector(
                    onTap: () => _toggleLike(p),
                    child: Row(
                      children: [
                        Icon(
                          (p['liked'] as bool)
                              ? Icons.favorite
                              : Icons.favorite_border,
                          size: 20,
                          color: (p['liked'] as bool)
                              ? SnickyColors.terracotta
                              : Theme.of(context)
                                  .colorScheme
                                  .onSurface
                                  .withValues(alpha: 0.5),
                        ),
                        const SizedBox(width: 5),
                        Text('${p['likes']}',
                            style: TextStyle(
                                fontSize: 13,
                                fontWeight: FontWeight.w600,
                                color: Theme.of(context)
                                    .colorScheme
                                    .onSurface
                                    .withValues(alpha: 0.7))),
                      ],
                    ),
                  ),
                ],
              ),
            ],
          ),
        );
      },
    );
  }

  Widget _leaderboard() {
    final app = context.read<AppState>();
    final optedIn = app.user?['leaderboard_opt_in'] as bool? ?? true;
    return ListView(
      padding: const EdgeInsets.fromLTRB(16, 4, 16, 160),
      children: [
        Container(
          padding: const EdgeInsets.all(16),
          decoration: BoxDecoration(
            gradient: const LinearGradient(
                colors: [SnickyColors.deepGreen, SnickyColors.midGreen]),
            borderRadius: BorderRadius.circular(SnickyRadius.lg),
          ),
          child: Row(
            children: [
              const Text('🏆', style: TextStyle(fontSize: 30)),
              const SizedBox(width: 12),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    const Text('This week',
                        style: TextStyle(
                            color: Colors.white,
                            fontSize: 15,
                            fontWeight: FontWeight.w800,
                            fontFamily: 'Georgia')),
                    Text(
                      _myRank != null
                          ? 'You two are ranked #$_myRank 🎉'
                          : optedIn
                              ? 'Complete snicks to enter the board!'
                              : 'You\'re hidden — opt in from Profile.',
                      style: TextStyle(
                          color: Colors.white.withValues(alpha: 0.75),
                          fontSize: 12),
                    ),
                  ],
                ),
              ),
            ],
          ),
        ),
        const SizedBox(height: 14),
        if (_board.isEmpty)
          const Padding(
            padding: EdgeInsets.only(top: 60),
            child: Center(
                child: Text(
                    'No couples on the board yet this week.\nBe the first! 💪',
                    textAlign: TextAlign.center)),
          )
        else
          ..._board.map((row) {
            final isMe = row['is_me'] as bool;
            final rank = row['rank'] as int;
            return Container(
              margin: const EdgeInsets.only(bottom: 8),
              padding:
                  const EdgeInsets.symmetric(horizontal: 14, vertical: 12),
              decoration: BoxDecoration(
                color: isMe
                    ? SnickyColors.terracotta.withValues(alpha: 0.15)
                    : Theme.of(context).colorScheme.surface,
                borderRadius: BorderRadius.circular(SnickyRadius.md),
                border: Border.all(
                  color: isMe
                      ? SnickyColors.terracotta.withValues(alpha: 0.5)
                      : Theme.of(context)
                          .colorScheme
                          .outline
                          .withValues(alpha: 0.12),
                ),
              ),
              child: Row(
                children: [
                  SizedBox(
                    width: 34,
                    child: Text(
                      rank <= 3 ? ['🥇', '🥈', '🥉'][rank - 1] : '#$rank',
                      style: const TextStyle(
                          fontSize: 16, fontWeight: FontWeight.w800),
                    ),
                  ),
                  Expanded(
                    child: Text(row['name'] as String,
                        style: TextStyle(
                            fontSize: 14,
                            fontWeight:
                                isMe ? FontWeight.w800 : FontWeight.w600)),
                  ),
                  Text('${row['xp']} XP',
                      style: const TextStyle(
                          fontSize: 13.5,
                          fontWeight: FontWeight.w800,
                          color: SnickyColors.terracotta)),
                ],
              ),
            );
          }),
      ],
    );
  }

  String _timeAgo(String iso) {
    try {
      final dt = DateTime.parse(iso).toLocal();
      final diff = DateTime.now().difference(dt);
      if (diff.inMinutes < 1) return 'just now';
      if (diff.inMinutes < 60) return '${diff.inMinutes}m ago';
      if (diff.inHours < 24) return '${diff.inHours}h ago';
      return '${diff.inDays}d ago';
    } catch (_) {
      return '';
    }
  }
}

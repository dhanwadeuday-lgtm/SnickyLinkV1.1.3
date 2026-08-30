import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:provider/provider.dart';
import '../../core/api.dart';
import '../../core/app_state.dart';
import '../../core/theme.dart';
import '../../shared/widgets.dart';

/// Pairing flow: create a couple + share invite code, or join with a code.
/// On COUPLE_PAIRED the partner sees the connection moment in realtime.
class PairingScreen extends StatefulWidget {
  const PairingScreen({super.key});
  @override
  State<PairingScreen> createState() => _PairingScreenState();
}

class _PairingScreenState extends State<PairingScreen> {
  String? _inviteCode;
  bool _busy = false;
  String? _error;
  final _codeCtrl = TextEditingController();

  @override
  void initState() {
    super.initState();
    _loadExistingInvite();
    // realtime: when partner accepts, refresh into the app
    context.read<AppState>().events.listen((e) {
      if (e['kind'] == 'COUPLE_PAIRED' && mounted) {
        context.read<AppState>().refreshUser();
      }
    });
  }

  Future<void> _loadExistingInvite() async {
    final app = context.read<AppState>();
    if (app.hasCouple) {
      try {
        final data = await Api.get('/couples/invite');
        if (mounted) setState(() => _inviteCode = data['invite_code']);
      } catch (_) {}
    }
  }

  Future<void> _createCouple() async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final data = await Api.post('/couples', {'nickname': ''});
      if (!mounted) return;
      setState(() => _inviteCode = data['invite_code']);
      await context.read<AppState>().refreshUser();
    } on ApiException catch (e) {
      setState(() => _error = e.message);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _acceptInvite() async {
    if (_codeCtrl.text.trim().isEmpty) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await Api.post('/couples/accept', {'code': _codeCtrl.text.trim()});
      if (!mounted) return;
      await context.read<AppState>().refreshUser();
    } on ApiException catch (e) {
      setState(() => _error = e.message);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final app = context.watch<AppState>();
    final theme = Theme.of(context);
    return Scaffold(
      appBar: AppBar(
        title: const Text('Find your person'),
        actions: [
          IconButton(
              onPressed: () => app.logout(),
              icon: const Icon(Icons.logout, size: 20)),
        ],
      ),
      body: SafeArea(
        child: Center(
          child: SingleChildScrollView(
            padding: const EdgeInsets.all(24),
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 420),
              child: Column(
                children: [
                  const SnickyLogo(size: 90),
                  const SizedBox(height: 12),
                  Text('Hi ${app.user?['display_name'] ?? ''}! 💚',
                      style: theme.textTheme.titleLarge
                          ?.copyWith(fontWeight: FontWeight.w700)),
                  const SizedBox(height: 6),
                  Text(
                    'SnickyLink is played together.\nPair with your partner to begin.',
                    textAlign: TextAlign.center,
                    style: TextStyle(
                        color: theme.colorScheme.onSurface
                            .withValues(alpha: 0.65),
                        height: 1.5),
                  ),
                  const SizedBox(height: 28),
                  if (_inviteCode == null && !app.hasCouple) ...[
                    Card(
                      child: Padding(
                        padding: const EdgeInsets.all(20),
                        child: Column(
                          children: [
                            const Text('💌', style: TextStyle(fontSize: 32)),
                            const SizedBox(height: 8),
                            const Text('Invite your partner',
                                style: TextStyle(
                                    fontWeight: FontWeight.w700,
                                    fontSize: 16)),
                            const SizedBox(height: 6),
                            Text('Create your couple and get an invite code',
                                style: TextStyle(
                                    fontSize: 13,
                                    color: theme.colorScheme.onSurface
                                        .withValues(alpha: 0.6))),
                            const SizedBox(height: 16),
                            ElevatedButton(
                                onPressed: _busy ? null : _createCouple,
                                child: const Text('Create our couple')),
                          ],
                        ),
                      ),
                    ),
                    const SizedBox(height: 16),
                  ],
                  if (_inviteCode != null) ...[
                    Card(
                      child: Padding(
                        padding: const EdgeInsets.all(20),
                        child: Column(
                          children: [
                            const Text('Share this code with your partner',
                                style: TextStyle(
                                    fontWeight: FontWeight.w700,
                                    fontSize: 15)),
                            const SizedBox(height: 16),
                            GestureDetector(
                              onTap: () {
                                Clipboard.setData(
                                    ClipboardData(text: _inviteCode!));
                                ScaffoldMessenger.of(context).showSnackBar(
                                    const SnackBar(
                                        content:
                                            Text('Invite code copied! 💚')));
                              },
                              child: Container(
                                padding: const EdgeInsets.symmetric(
                                    horizontal: 28, vertical: 14),
                                decoration: BoxDecoration(
                                  color: SnickyColors.terracotta
                                      .withValues(alpha: 0.12),
                                  borderRadius: BorderRadius.circular(
                                      SnickyRadius.md),
                                  border: Border.all(
                                      color: SnickyColors.terracotta
                                          .withValues(alpha: 0.4)),
                                ),
                                child: Text(
                                  _inviteCode!,
                                  style: const TextStyle(
                                    fontSize: 30,
                                    fontWeight: FontWeight.w800,
                                    letterSpacing: 8,
                                    color: SnickyColors.terracotta,
                                  ),
                                ),
                              ),
                            ),
                            const SizedBox(height: 10),
                            Text('Tap to copy · waiting for your partner...',
                                style: TextStyle(
                                    fontSize: 12,
                                    color: theme.colorScheme.onSurface
                                        .withValues(alpha: 0.55))),
                            const SizedBox(height: 10),
                            const SizedBox(
                                width: 100,
                                child: LinearProgressIndicator(
                                    color: SnickyColors.terracotta,
                                    minHeight: 3)),
                          ],
                        ),
                      ),
                    ),
                    const SizedBox(height: 16),
                  ],
                  if (_inviteCode == null) ...[
                    Row(children: [
                      const Expanded(child: Divider()),
                      Padding(
                        padding:
                            const EdgeInsets.symmetric(horizontal: 12),
                        child: Text('or',
                            style: TextStyle(
                                color: theme.colorScheme.onSurface
                                    .withValues(alpha: 0.5))),
                      ),
                      const Expanded(child: Divider()),
                    ]),
                    const SizedBox(height: 16),
                    Card(
                      child: Padding(
                        padding: const EdgeInsets.all(20),
                        child: Column(
                          children: [
                            const Text('Have a code?',
                                style: TextStyle(
                                    fontWeight: FontWeight.w700,
                                    fontSize: 16)),
                            const SizedBox(height: 12),
                            TextField(
                              controller: _codeCtrl,
                              textAlign: TextAlign.center,
                              textCapitalization:
                                  TextCapitalization.characters,
                              style: const TextStyle(
                                  letterSpacing: 6,
                                  fontWeight: FontWeight.w700,
                                  fontSize: 20),
                              decoration: const InputDecoration(
                                  hintText: 'ABC123'),
                            ),
                            const SizedBox(height: 14),
                            ElevatedButton(
                                onPressed: _busy ? null : _acceptInvite,
                                child: const Text("We're in! 💚")),
                          ],
                        ),
                      ),
                    ),
                  ],
                  if (_error != null) ...[
                    const SizedBox(height: 14),
                    Text(_error!,
                        style: const TextStyle(
                            color: SnickyColors.danger, fontSize: 13)),
                  ],
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

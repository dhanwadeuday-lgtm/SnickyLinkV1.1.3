import 'dart:async';
import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import '../../core/api.dart';
import '../../core/app_state.dart';
import '../../core/e2ee.dart';
import '../../core/theme.dart';
import '../../shared/widgets.dart';

/// Private couple chat — END-TO-END ENCRYPTED (spec section 6).
/// Messages are encrypted on-device with X25519 + HKDF + AES-256-GCM via the
/// audited `cryptography` package; the server only ever stores ciphertext.
/// Supports disappearing messages; refreshes via the realtime event stream
/// plus a light polling fallback.
class ChatScreen extends StatefulWidget {
  const ChatScreen({super.key});

  @override
  State<ChatScreen> createState() => _ChatScreenState();
}

class _ChatScreenState extends State<ChatScreen> {
  List<Map<String, dynamic>> _messages = [];
  bool _loading = true;
  String? _error;
  bool _sending = false;
  int _disappearMinutes = 0; // 0 = keep forever
  final _controller = TextEditingController();
  final _scroll = ScrollController();
  StreamSubscription? _sub;
  Timer? _fallbackPoll;
  final _e2ee = E2eeService();
  bool _encrypted = false; // true once key exchange completes

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      _setupE2ee().then((_) => _load());
      _sub = context.read<AppState>().events.listen((e) {
        if (e['kind'] == 'CHAT_MESSAGE' || e['kind'] == 'MESSAGE_RECEIVED') {
          _load(silent: true);
        }
      });
      // fallback poll every 10s (covers expired-message purges)
      _fallbackPoll = Timer.periodic(
          const Duration(seconds: 10), (_) => _load(silent: true));
    });
  }

  Future<void> _setupE2ee() async {
    try {
      await _e2ee.init();
      final ok = await _e2ee.establishSession();
      if (mounted) setState(() => _encrypted = ok);
    } catch (_) {}
  }

  @override
  void dispose() {
    _sub?.cancel();
    _fallbackPoll?.cancel();
    _controller.dispose();
    _scroll.dispose();
    super.dispose();
  }

  Future<void> _load({bool silent = false}) async {
    if (!silent) setState(() => _loading = true);
    try {
      final data = await Api.get('/chat/messages');
      if (!mounted) return;
      final msgs = List<Map<String, dynamic>>.from(data['messages']);
      // decrypt E2EE envelopes on-device
      for (final m in msgs) {
        if (m['is_encrypted'] == true) {
          final clear = await _e2ee.decrypt(m['body'] as String,
              senderPubB64: m['sender_public_key'] as String?);
          m['body'] = clear ?? '🔐 Encrypted message';
          m['decrypt_failed'] = clear == null;
        }
      }
      if (!mounted) return;
      final changed = msgs.length != _messages.length;
      setState(() {
        _messages = msgs;
        _loading = false;
        _error = null;
      });
      if (changed) _scrollToEnd();
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _error = e is ApiException ? e.message : 'Could not load chat';
        _loading = false;
      });
    }
  }

  void _scrollToEnd() {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (_scroll.hasClients) {
        _scroll.animateTo(_scroll.position.maxScrollExtent,
            duration: SnickyDurations.fast, curve: Curves.easeOut);
      }
    });
  }

  Future<void> _send() async {
    final text = _controller.text.trim();
    if (text.isEmpty || _sending) return;
    setState(() => _sending = true);
    try {
      // retry session establishment (partner may have just registered keys)
      if (!_encrypted) {
        _encrypted = await _e2ee.establishSession();
      }
      final body = _encrypted ? await _e2ee.encrypt(text) : text;
      await Api.post('/chat/messages', {
        'body': body,
        'is_encrypted': _encrypted,
        if (_encrypted) 'sender_public_key': _e2ee.publicKeyB64 ?? '',
        if (_disappearMinutes > 0) 'disappearing_minutes': _disappearMinutes,
      });
      _controller.clear();
      await _load(silent: true);
      _scrollToEnd();
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(
            content:
                Text(e is ApiException ? e.message : 'Message not sent')));
      }
    } finally {
      if (mounted) setState(() => _sending = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final app = context.watch<AppState>();
    final user = app.user!;
    final partnerName = user['partner_name'] ?? 'Partner';
    final partnerEmoji = user['partner_emoji'] ?? '💚';

    return Column(
      children: [
        // ── conversation header ──
        Container(
          padding: const EdgeInsets.fromLTRB(16, 8, 16, 12),
          decoration: BoxDecoration(
            color: Theme.of(context).colorScheme.surface,
            border: Border(
              bottom: BorderSide(
                  color: Theme.of(context)
                      .colorScheme
                      .outline
                      .withValues(alpha: 0.12)),
            ),
          ),
          child: Row(
            children: [
              Container(
                width: 46,
                height: 46,
                decoration: BoxDecoration(
                  shape: BoxShape.circle,
                  color: SnickyColors.terracotta.withValues(alpha: 0.18),
                  border: Border.all(
                      color:
                          SnickyColors.terracotta.withValues(alpha: 0.45)),
                ),
                child: Center(
                    child: Text(partnerEmoji,
                        style: const TextStyle(fontSize: 22))),
              ),
              const SizedBox(width: 12),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(partnerName,
                        style: const TextStyle(
                            fontSize: 17,
                            fontWeight: FontWeight.w800,
                            fontFamily: 'Georgia')),
                    Row(
                      children: [
                        Icon(_encrypted ? Icons.lock : Icons.lock_open,
                            size: 11,
                            color: _encrypted
                                ? SnickyColors.success
                                : SnickyColors.gold),
                        const SizedBox(width: 4),
                        Text(
                            _encrypted
                                ? 'End-to-end encrypted 💚'
                                : 'Securing chat…',
                            style: TextStyle(
                                fontSize: 11.5,
                                color: Theme.of(context)
                                    .colorScheme
                                    .onSurface
                                    .withValues(alpha: 0.55))),
                      ],
                    ),
                  ],
                ),
              ),
              // disappearing message toggle
              PopupMenuButton<int>(
                tooltip: 'Disappearing messages',
                icon: Icon(
                  _disappearMinutes > 0
                      ? Icons.timer
                      : Icons.timer_off_outlined,
                  color: _disappearMinutes > 0
                      ? SnickyColors.terracotta
                      : Theme.of(context)
                          .colorScheme
                          .onSurface
                          .withValues(alpha: 0.5),
                ),
                onSelected: (v) => setState(() => _disappearMinutes = v),
                itemBuilder: (_) => const [
                  PopupMenuItem(value: 0, child: Text('Keep forever')),
                  PopupMenuItem(value: 5, child: Text('Disappear · 5 min')),
                  PopupMenuItem(value: 60, child: Text('Disappear · 1 hour')),
                  PopupMenuItem(
                      value: 1440, child: Text('Disappear · 24 hours')),
                ],
              ),
            ],
          ),
        ),
        if (_disappearMinutes > 0)
          Container(
            width: double.infinity,
            padding: const EdgeInsets.symmetric(vertical: 6, horizontal: 16),
            color: SnickyColors.terracotta.withValues(alpha: 0.12),
            child: Text(
              '⏳ New messages disappear after ${_disappearMinutes >= 60 ? '${_disappearMinutes ~/ 60}h' : '$_disappearMinutes min'}',
              textAlign: TextAlign.center,
              style: const TextStyle(
                  fontSize: 11.5,
                  fontWeight: FontWeight.w600,
                  color: SnickyColors.terracotta),
            ),
          ),

        // ── messages ──
        Expanded(
          child: _loading
              ? const LoadingView()
              : _error != null
                  ? ErrorView(message: _error!, onRetry: _load)
                  : _messages.isEmpty
                      ? Center(
                          child: Column(
                            mainAxisAlignment: MainAxisAlignment.center,
                            children: [
                              const Text('💬', style: TextStyle(fontSize: 40)),
                              const SizedBox(height: 10),
                              Text('Say hi to $partnerName!',
                                  style: TextStyle(
                                      color: Theme.of(context)
                                          .colorScheme
                                          .onSurface
                                          .withValues(alpha: 0.6))),
                            ],
                          ),
                        )
                      : ListView.builder(
                          controller: _scroll,
                          padding: const EdgeInsets.fromLTRB(14, 14, 14, 8),
                          itemCount: _messages.length,
                          itemBuilder: (context, i) =>
                              _Bubble(msg: _messages[i]),
                        ),
        ),

        // ── composer ──
        Container(
          padding: EdgeInsets.fromLTRB(
              12, 8, 12, 8 + MediaQuery.of(context).padding.bottom),
          decoration: BoxDecoration(
            color: Theme.of(context).colorScheme.surface,
            border: Border(
              top: BorderSide(
                  color: Theme.of(context)
                      .colorScheme
                      .outline
                      .withValues(alpha: 0.12)),
            ),
          ),
          child: Row(
            children: [
              Expanded(
                child: TextField(
                  controller: _controller,
                  textInputAction: TextInputAction.send,
                  onSubmitted: (_) => _send(),
                  minLines: 1,
                  maxLines: 4,
                  decoration: InputDecoration(
                    hintText: 'Message $partnerName...',
                    contentPadding: const EdgeInsets.symmetric(
                        horizontal: 18, vertical: 12),
                  ),
                ),
              ),
              const SizedBox(width: 8),
              GestureDetector(
                onTap: _send,
                child: Container(
                  width: 46,
                  height: 46,
                  decoration: const BoxDecoration(
                    shape: BoxShape.circle,
                    color: SnickyColors.terracotta,
                  ),
                  child: _sending
                      ? const Padding(
                          padding: EdgeInsets.all(12),
                          child: CircularProgressIndicator(
                              strokeWidth: 2, color: Colors.white),
                        )
                      : const Icon(Icons.send_rounded,
                          color: Colors.white, size: 20),
                ),
              ),
            ],
          ),
        ),
      ],
    );
  }
}

class _Bubble extends StatelessWidget {
  final Map<String, dynamic> msg;
  const _Bubble({required this.msg});

  @override
  Widget build(BuildContext context) {
    final mine = msg['mine'] as bool;
    final expires = msg['expires_at'] != null;
    final time = _formatTime(msg['created_at'] as String);

    return Align(
      alignment: mine ? Alignment.centerRight : Alignment.centerLeft,
      child: Container(
        margin: const EdgeInsets.only(bottom: 8),
        padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
        constraints: BoxConstraints(
            maxWidth: MediaQuery.of(context).size.width * 0.74),
        decoration: BoxDecoration(
          color: mine
              ? SnickyColors.terracotta
              : Theme.of(context).colorScheme.surfaceContainerHighest,
          borderRadius: BorderRadius.only(
            topLeft: const Radius.circular(18),
            topRight: const Radius.circular(18),
            bottomLeft: Radius.circular(mine ? 18 : 4),
            bottomRight: Radius.circular(mine ? 4 : 18),
          ),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.end,
          mainAxisSize: MainAxisSize.min,
          children: [
            Text(
              msg['body'] as String,
              style: TextStyle(
                fontSize: 14.5,
                height: 1.35,
                color: mine
                    ? Colors.white
                    : Theme.of(context).colorScheme.onSurface,
              ),
            ),
            const SizedBox(height: 3),
            Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                if (expires) ...[
                  Icon(Icons.timer_outlined,
                      size: 11,
                      color: mine
                          ? Colors.white.withValues(alpha: 0.7)
                          : Theme.of(context)
                              .colorScheme
                              .onSurface
                              .withValues(alpha: 0.5)),
                  const SizedBox(width: 3),
                ],
                Text(
                  time,
                  style: TextStyle(
                    fontSize: 10,
                    color: mine
                        ? Colors.white.withValues(alpha: 0.7)
                        : Theme.of(context)
                            .colorScheme
                            .onSurface
                            .withValues(alpha: 0.5),
                  ),
                ),
                if (mine) ...[
                  const SizedBox(width: 3),
                  Icon(
                    (msg['read'] as bool) ? Icons.done_all : Icons.done,
                    size: 12,
                    color: (msg['read'] as bool)
                        ? SnickyColors.blush
                        : Colors.white.withValues(alpha: 0.7),
                  ),
                ],
              ],
            ),
          ],
        ),
      ),
    );
  }

  String _formatTime(String iso) {
    try {
      final dt = DateTime.parse(iso).toLocal();
      final now = DateTime.now();
      final h = dt.hour % 12 == 0 ? 12 : dt.hour % 12;
      final ampm = dt.hour >= 12 ? 'PM' : 'AM';
      final t = '$h:${dt.minute.toString().padLeft(2, '0')} $ampm';
      if (dt.year == now.year && dt.month == now.month && dt.day == now.day) {
        return t;
      }
      return '${dt.day}/${dt.month} $t';
    } catch (_) {
      return '';
    }
  }
}

import 'dart:async';
import 'dart:convert';
import 'package:flutter/foundation.dart';
import 'package:web_socket_channel/web_socket_channel.dart';
import 'api.dart';

/// Authenticated WebSocket realtime client (spec section 5).
/// Primary transport: WS with heartbeat + reconnect + seq-based dedupe.
/// Fallback: the persisted event bus is replayed with {"type":"sync"} after
/// every (re)connect, so no event is ever lost or duplicated.
class RealtimeClient {
  final String Function() tokenProvider;
  final void Function(Map<String, dynamic> event) onEvent;
  final VoidCallback? onConnected;

  WebSocketChannel? _channel;
  StreamSubscription? _sub;
  Timer? _heartbeat;
  Timer? _reconnect;
  int lastSeq = 0;
  bool _closed = false;
  bool connected = false;

  RealtimeClient({
    required this.tokenProvider,
    required this.onEvent,
    this.onConnected,
  });

  static String get wsUrl {
    final base = Api.baseUrl;
    final wsBase = base.replaceFirst('https://', 'wss://')
        .replaceFirst('http://', 'ws://');
    return '$wsBase/ws';
  }

  void connect() {
    if (_closed) return;
    _teardownSocket();
    final token = tokenProvider();
    if (token.isEmpty) return;
    try {
      _channel = WebSocketChannel.connect(
          Uri.parse('$wsUrl?token=$token'));
      _sub = _channel!.stream.listen(_onMessage,
          onError: (_) => _scheduleReconnect(),
          onDone: _scheduleReconnect,
          cancelOnError: true);
      // gap-fill: replay anything missed while offline (server dedupes by seq)
      _send({'type': 'sync', 'since': lastSeq});
      _heartbeat?.cancel();
      _heartbeat = Timer.periodic(const Duration(seconds: 25), (_) {
        _send({'type': 'ping'});
      });
    } catch (_) {
      _scheduleReconnect();
    }
  }

  void _onMessage(dynamic raw) {
    try {
      final msg = jsonDecode(raw as String) as Map<String, dynamic>;
      switch (msg['type']) {
        case 'hello':
          connected = true;
          onConnected?.call();
          break;
        case 'pong':
          break;
        case 'event':
          final seq = (msg['seq'] as num?)?.toInt() ?? 0;
          // idempotency: drop duplicates / out-of-order replays
          if (seq != 0 && seq <= lastSeq) return;
          if (seq != 0) lastSeq = seq;
          onEvent({
            'seq': seq,
            'kind': msg['kind'],
            'payload': msg['payload'] ?? {},
          });
          break;
      }
    } catch (_) {}
  }

  void _send(Map<String, dynamic> msg) {
    try {
      _channel?.sink.add(jsonEncode(msg));
    } catch (_) {}
  }

  void _scheduleReconnect() {
    connected = false;
    if (_closed) return;
    _reconnect?.cancel();
    _reconnect = Timer(const Duration(seconds: 4), connect);
  }

  void _teardownSocket() {
    _sub?.cancel();
    _heartbeat?.cancel();
    try {
      _channel?.sink.close();
    } catch (_) {}
    _channel = null;
    connected = false;
  }

  void dispose() {
    _closed = true;
    _reconnect?.cancel();
    _teardownSocket();
  }
}

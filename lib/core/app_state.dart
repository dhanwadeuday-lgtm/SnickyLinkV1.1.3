import 'dart:async';
import 'package:flutter/material.dart' show ThemeMode;
import 'package:flutter/foundation.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'api.dart';
import 'realtime.dart';
import 'push.dart';
import 'theme.dart' show SnickyMotion;

/// Global app state — session, couple, realtime events, theme, accessibility.
/// Server state is authoritative; this only mirrors it.
///
/// Realtime: WebSocket primary (heartbeat + reconnect + seq dedupe) with a
/// slow polling fallback that only engages while the socket is down.
class AppState extends ChangeNotifier {
  Map<String, dynamic>? user;
  bool booted = false;
  ThemeMode themeMode = ThemeMode.dark;
  bool reducedMotion = false;

  RealtimeClient? _realtime;
  Timer? _fallbackPoll;
  int _lastSeq = 0;
  final _eventController = StreamController<Map<String, dynamic>>.broadcast();
  Stream<Map<String, dynamic>> get events => _eventController.stream;

  int unreadNotifications = 0;

  bool get loggedIn => user != null;
  bool get paired => user?['couple_id'] != null && user?['partner_name'] != null;
  bool get hasCouple => user?['couple_id'] != null;
  bool get realtimeConnected => _realtime?.connected ?? false;

  Future<void> boot() async {
    await Api.loadTokens();
    final p = await SharedPreferences.getInstance();
    themeMode = (p.getString('theme') ?? 'dark') == 'light'
        ? ThemeMode.light
        : ThemeMode.dark;
    reducedMotion = p.getBool('reduced_motion') ?? false;
    SnickyMotion.reducedMotion = reducedMotion;
    if (Api.hasSession) {
      try {
        user = Map<String, dynamic>.from(await Api.get('/users/me'));
        await SnickyPush.initialize();
        _startRealtime();
      } catch (_) {
        await Api.clearTokens();
      }
    }
    booted = true;
    notifyListeners();
  }

  Future<void> toggleTheme() async {
    themeMode = themeMode == ThemeMode.dark ? ThemeMode.light : ThemeMode.dark;
    final p = await SharedPreferences.getInstance();
    await p.setString('theme', themeMode == ThemeMode.light ? 'light' : 'dark');
    notifyListeners();
  }

  Future<void> setReducedMotion(bool value) async {
    reducedMotion = value;
    SnickyMotion.reducedMotion = value;
    final p = await SharedPreferences.getInstance();
    await p.setBool('reduced_motion', value);
    notifyListeners();
  }

  Future<void> onAuthed(Map<String, dynamic> data) async {
    await Api.saveTokens(data['access_token'], data['refresh_token']);
    user = Map<String, dynamic>.from(data['user']);
    await SnickyPush.initialize();
    _startRealtime();
    notifyListeners();
  }

  /// Optimistically update a user field locally, then re-sync from server.
  void setUserField(String key, dynamic value) {
    if (user == null) return;
    user![key] = value;
    notifyListeners();
  }

  Future<void> refreshUser() async {
    if (!Api.hasSession) return;
    try {
      user = Map<String, dynamic>.from(await Api.get('/users/me'));
      notifyListeners();
    } catch (_) {}
  }

  Future<void> logout() async {
    _realtime?.dispose();
    _realtime = null;
    _fallbackPoll?.cancel();
    await Api.clearTokens();
    user = null;
    _lastSeq = 0;
    notifyListeners();
  }

  void _startRealtime() {
    _realtime?.dispose();
    // seed lastSeq so we don't celebrate historical events on login
    _seedSeqThenConnect();
  }

  Future<void> _seedSeqThenConnect() async {
    try {
      final data = await Api.get('/events/since/999999999');
      _lastSeq = data['last_seq'] as int? ?? 0;
    } catch (_) {}
    _realtime = RealtimeClient(
      tokenProvider: () => Api.accessToken ?? '',
      onEvent: _dispatchEvent,
      onConnected: () => notifyListeners(),
    )..lastSeq = _lastSeq;
    _realtime!.connect();
    // fallback poll (slow) — only does work while WS is down
    _fallbackPoll?.cancel();
    _fallbackPoll =
        Timer.periodic(const Duration(seconds: 12), (_) => _pollFallback());
    _refreshNotifications();
  }

  void _dispatchEvent(Map<String, dynamic> e) {
    final seq = (e['seq'] as num?)?.toInt() ?? 0;
    if (seq != 0 && seq <= _lastSeq) return; // idempotency guard
    if (seq != 0) _lastSeq = seq;
    _eventController.add(e);
    _refreshNotifications();
  }

  Future<void> _pollFallback() async {
    if (!Api.hasSession) return;
    if (_realtime?.connected == true) {
      _refreshNotifications();
      return;
    }
    try {
      final data = await Api.get('/events/since/$_lastSeq');
      final events = List<Map<String, dynamic>>.from(data['events']);
      for (final e in events) {
        _dispatchEvent(e);
      }
      final rt = _realtime;
      if (rt != null) rt.lastSeq = _lastSeq;
    } catch (_) {}
  }

  Future<void> _refreshNotifications() async {
    try {
      final n = await Api.get('/notifications');
      final unread = n['unread'] as int;
      if (unread != unreadNotifications) {
        unreadNotifications = unread;
        notifyListeners();
      }
    } catch (_) {}
  }

  @override
  void dispose() {
    _realtime?.dispose();
    _fallbackPoll?.cancel();
    _eventController.close();
    super.dispose();
  }
}

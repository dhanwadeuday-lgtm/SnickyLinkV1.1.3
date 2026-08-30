import 'dart:convert';
import 'package:flutter/foundation.dart';
import 'package:http/http.dart' as http;
import 'package:flutter_secure_storage/flutter_secure_storage.dart';

/// SnickyLink API client — REST + realtime event polling.
/// Backend source of truth: never award XP/completion locally.
class ApiException implements Exception {
  final int status;
  final String message;
  ApiException(this.status, this.message);
  @override
  String toString() => message;
}

class Api {
  /// Production/staging backend URL, injected at build time, e.g.:
  ///   flutter build apk --dart-define=API_BASE_URL=https://api.snickylink.app
  /// Leave unset for local development — see the fallback heuristics below.
  static const String _configuredBaseUrl =
      String.fromEnvironment('API_BASE_URL', defaultValue: '');

  /// Same-host backend: web preview is served on :5060, API on :8000.
  static String get baseUrl {
    if (_configuredBaseUrl.isNotEmpty) return _configuredBaseUrl;

    if (!kReleaseMode) {
      // Dev-only fallbacks. A release build with no API_BASE_URL set is a
      // packaging error, not something to silently default — fail loudly
      // instead of shipping an app that talks to an emulator loopback.
      if (kIsWeb) {
        final host = Uri.base.host;
        final scheme = Uri.base.scheme;
        // sandbox preview URLs look like 5060-xxxx.sandbox... → swap port prefix
        if (host.startsWith('5060-')) {
          return '$scheme://${host.replaceFirst('5060-', '8000-')}';
        }
        return '$scheme://$host:8000';
      }
      return 'http://10.0.2.2:8000'; // Android emulator loopback
    }

    throw StateError(
        'API_BASE_URL was not set for this release build. Rebuild with '
        '--dart-define=API_BASE_URL=https://your-api-domain.com');
  }

  static String? _access;
  static String? _refresh;
  static const _secure = FlutterSecureStorage();

  static Future<void> loadTokens() async {
    // Secure storage can be unavailable on some platforms — degrade
    // gracefully to a logged-out session instead of letting boot() throw.
    try {
      _access = await _secure.read(key: 'access_token');
      _refresh = await _secure.read(key: 'refresh_token');
    } catch (_) {
      _access = null;
      _refresh = null;
    }
  }

  static Future<void> saveTokens(String access, String refresh) async {
    _access = access;
    _refresh = refresh;
    await _secure.write(key: 'access_token', value: access);
    await _secure.write(key: 'refresh_token', value: refresh);
  }

  static Future<void> clearTokens() async {
    _access = null;
    _refresh = null;
    await _secure.delete(key: 'access_token');
    await _secure.delete(key: 'refresh_token');
  }

  static bool get hasSession => _access != null;
  static String? get accessToken => _access;

  static Map<String, String> _headers({bool json = true}) => {
        if (json) 'Content-Type': 'application/json',
        if (_access != null) 'Authorization': 'Bearer $_access',
      };

  static Future<dynamic> _handle(http.Response r) async {
    final body = jsonDecode(utf8.decode(r.bodyBytes));
    if (body is Map && body['success'] == true) return body['data'];
    final msg = (body is Map && body['error'] != null)
        ? body['error']['message'] as String
        : 'Something went wrong';
    throw ApiException(r.statusCode, msg);
  }

  static Future<dynamic> get(String path) async {
    var r = await http.get(Uri.parse('$baseUrl$path'), headers: _headers());
    if (r.statusCode == 401 && _refresh != null && path != '/auth/refresh') {
      final ok = await _tryRefresh();
      if (ok) {
        r = await http.get(Uri.parse('$baseUrl$path'), headers: _headers());
      }
    }
    return _handle(r);
  }

  static Future<dynamic> post(String path, [Map<String, dynamic>? body]) async {
    var r = await http.post(Uri.parse('$baseUrl$path'),
        headers: _headers(), body: jsonEncode(body ?? {}));
    if (r.statusCode == 401 && _refresh != null && !path.startsWith('/auth/')) {
      final ok = await _tryRefresh();
      if (ok) {
        r = await http.post(Uri.parse('$baseUrl$path'),
            headers: _headers(), body: jsonEncode(body ?? {}));
      }
    }
    return _handle(r);
  }

  static Future<dynamic> patch(String path,
      [Map<String, dynamic>? body]) async {
    var r = await http.patch(Uri.parse('$baseUrl$path'),
        headers: _headers(), body: jsonEncode(body ?? {}));
    if (r.statusCode == 401 && _refresh != null) {
      final ok = await _tryRefresh();
      if (ok) {
        r = await http.patch(Uri.parse('$baseUrl$path'),
            headers: _headers(), body: jsonEncode(body ?? {}));
      }
    }
    return _handle(r);
  }

  /// multipart form post (snick submission with optional photo)
  static Future<dynamic> postForm(String path, Map<String, String> fields,
      {List<int>? photoBytes, String? photoName}) async {
    final req = http.MultipartRequest('POST', Uri.parse('$baseUrl$path'));
    req.headers.addAll(_headers(json: false));
    req.fields.addAll(fields);
    if (photoBytes != null) {
      req.files.add(http.MultipartFile.fromBytes('photo', photoBytes,
          filename: photoName ?? 'photo.png'));
    }
    final streamed = await req.send();
    final r = await http.Response.fromStream(streamed);
    return _handle(r);
  }

  static Future<bool> _tryRefresh() async {
    try {
      final r = await http.post(Uri.parse('$baseUrl/auth/refresh'),
          headers: {'Content-Type': 'application/json'},
          body: jsonEncode({'refresh_token': _refresh}));
      final body = jsonDecode(utf8.decode(r.bodyBytes));
      if (body is Map && body['success'] == true) {
        _access = body['data']['access_token'];
        _refresh = body['data']['refresh_token'] as String? ?? _refresh;
        await _secure.write(key: 'access_token', value: _access!);
        if (_refresh != null) {
          await _secure.write(key: 'refresh_token', value: _refresh!);
        }
        return true;
      }
    } catch (_) {}
    await clearTokens();
    return false;
  }
}

import 'dart:async';
import 'package:firebase_core/firebase_core.dart';
import 'package:firebase_messaging/firebase_messaging.dart';
import 'api.dart';

/// Real device push registration. Firebase configuration is supplied by the
/// app's platform config (google-services.json / GoogleService-Info.plist or
/// FirebaseOptions for web). No notification content is stored here.
class SnickyPush {
  static Future<void> initialize() async {
    try {
      if (Firebase.apps.isEmpty) await Firebase.initializeApp();
      final messaging = FirebaseMessaging.instance;
      await messaging.requestPermission(alert: true, badge: true, sound: true);
      final token = await messaging.getToken();
      if (token != null && token.isNotEmpty) {
        await Api.post('/notifications/push_token', {
          'platform': 'android', 'token': token,
        });
      }
      messaging.onTokenRefresh.listen((token) async {
        if (token.isNotEmpty) {
          try {
            await Api.post('/notifications/push_token', {
              'platform': 'android', 'token': token,
            });
          } catch (_) {}
        }
      });
    } catch (_) {
      // Firebase is optional in local/demo builds. In-app notifications remain.
    }
  }
}

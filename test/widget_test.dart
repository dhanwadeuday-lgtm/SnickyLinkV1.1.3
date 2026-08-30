// SnickyLink smoke test — verifies the app boots to the Splash screen
// without a live backend connection (session boot fails gracefully offline).
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:provider/provider.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:snickylink/core/app_state.dart';
import 'package:snickylink/main.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  setUp(() {
    // shared_preferences has no native platform channel in widget tests —
    // seed the mock store so AppState.boot() can complete instead of
    // throwing MissingPluginException.
    SharedPreferences.setMockInitialValues({});

    // flutter_secure_storage also has no platform channel under test; its
    // read() otherwise returns a Future that never completes and hangs boot().
    // Stub the method channel to return an empty (logged-out) store.
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(
      const MethodChannel('plugins.it_nomads.com/flutter_secure_storage'),
      (MethodCall call) async {
        switch (call.method) {
          case 'read':
            return null;
          case 'readAll':
            return <String, String>{};
          case 'containsKey':
            return false;
          default:
            return null;
        }
      },
    );
  });

  tearDown(() {
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(
      const MethodChannel('plugins.it_nomads.com/flutter_secure_storage'),
      null,
    );
  });

  testWidgets('SnickyLink boots to splash then login screen',
      (WidgetTester tester) async {

    await tester.pumpWidget(
      ChangeNotifierProvider(
        create: (_) => AppState(),
        child: const SnickyLinkApp(),
      ),
    );

    // Splash shows immediately (session not booted yet).
    expect(find.byType(SplashScreen), findsOneWidget);

    // After boot() resolves (no stored session -> not logged in),
    // it should land on the Login screen wordmark. Avoid pumpAndSettle here
    // since CountdownText/AppState use periodic timers that never quiesce.
    for (var i = 0; i < 20; i++) {
      await tester.pump(const Duration(milliseconds: 300));
    }
    expect(find.text('Welcome back!'), findsOneWidget);
  });
}

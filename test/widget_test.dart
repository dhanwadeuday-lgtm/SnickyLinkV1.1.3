// SnickyLink smoke test — verifies the app boots to the Splash screen
// without a live backend connection (session boot fails gracefully offline).
import 'package:flutter_test/flutter_test.dart';
import 'package:provider/provider.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:snickylink/core/app_state.dart';
import 'package:snickylink/main.dart';

void main() {
  testWidgets('SnickyLink boots to splash then login screen',
      (WidgetTester tester) async {
    // shared_preferences has no native platform channel in widget tests —
    // seed the mock store so AppState.boot() can complete instead of
    // throwing MissingPluginException.
    SharedPreferences.setMockInitialValues({});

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

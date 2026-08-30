import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import 'core/app_state.dart';
import 'core/theme.dart';
import 'shared/widgets.dart';
import 'features/auth/auth_screens.dart';
import 'features/pairing/pairing_screen.dart';
import 'features/home/home_screen.dart';
import 'features/snicks/snicks_screen.dart';
import 'features/chat/chat_screen.dart';
import 'features/community/community_screen.dart';
import 'features/profile/profile_screen.dart';

void main() {
  runApp(
    ChangeNotifierProvider(
      create: (_) => AppState(),
      child: const SnickyLinkApp(),
    ),
  );
}

/// SNICKYLINK root app — boots session, then routes:
/// Splash -> (Login/Signup) -> (Pairing) -> RootShell (bottom-nav tabs).
/// Server state is authoritative; this widget tree only reacts to it.
class SnickyLinkApp extends StatefulWidget {
  const SnickyLinkApp({super.key});

  @override
  State<SnickyLinkApp> createState() => _SnickyLinkAppState();
}

class _SnickyLinkAppState extends State<SnickyLinkApp> {
  @override
  void initState() {
    super.initState();
    context.read<AppState>().boot();
  }

  @override
  Widget build(BuildContext context) {
    final app = context.watch<AppState>();
    return MaterialApp(
      title: 'SnickyLink',
      debugShowCheckedModeBanner: false,
      themeMode: app.themeMode,
      theme: snickyTheme(Brightness.light),
      darkTheme: snickyTheme(Brightness.dark),
      home: !app.booted
          ? const SplashScreen()
          : !app.loggedIn
              ? const LoginScreen()
              : !app.paired
                  ? const PairingScreen()
                  : const RootShell(),
    );
  }
}

/// Splash — lotus mark while the session boots (rule 8: minimum screen set).
class SplashScreen extends StatelessWidget {
  const SplashScreen({super.key});

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: SnickyColors.blushWhite,
      body: Center(
        child: Column(
          mainAxisAlignment: MainAxisAlignment.center,
          children: [
            const SnickyLogo(size: 140),
            const SizedBox(height: 12),
            _splashWordmark(),
            const SizedBox(height: 40),
            const SizedBox(
              width: 26,
              height: 26,
              child: CircularProgressIndicator(
                strokeWidth: 2.4,
                color: SnickyColors.mutedWine,
              ),
            ),
          ],
        ),
      ),
    );
  }

  /// Splash always renders on a Blush White background, so lock the wordmark
  /// colours to the light-mode variant regardless of system theme.
  Widget _splashWordmark() {
    return Column(
      children: [
        RichText(
          text: const TextSpan(
            style: TextStyle(
              fontSize: 34,
              fontWeight: FontWeight.w800,
              fontFamily: 'Georgia',
              letterSpacing: 1.0,
            ),
            children: [
              TextSpan(
                  text: 'SNICKY',
                  style: TextStyle(color: SnickyColors.mutedWine)),
              TextSpan(
                  text: 'LINK',
                  style: TextStyle(color: SnickyColors.inkWine)),
            ],
          ),
        ),
        const SizedBox(height: 4),
        const Text(
          'CONNECT · PLAY · GROW TOGETHER',
          style: TextStyle(
            fontSize: 9,
            letterSpacing: 2.0,
            fontWeight: FontWeight.w700,
            color: SnickyColors.mutedWine,
          ),
        ),
      ],
    );
  }
}

/// Primary navigation shell — HOME · CHAT · SNICKS · COMMUNITY · PROFILE
/// (rule 9). Wraps every tab with a celebration overlay driven by semantic
/// backend events (rule 7: backend never dictates the animation, only the
/// event — the frontend decides how to celebrate it).
class RootShell extends StatefulWidget {
  const RootShell({super.key});

  @override
  State<RootShell> createState() => _RootShellState();
}

class _RootShellState extends State<RootShell> {
  int _tab = 0;
  bool _celebrate = false;
  String? _celebrationText;
  final _snicksKey = GlobalKey<SnicksScreenState>();

  static const _celebrationEvents = {
    'VERIFICATION_PASSED',
    'BONUS_AWARDED',
    'LEVEL_UP',
    'DIAMOND_UNLOCKED',
    'PARTNER_CONFIRMED',
  };

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      context.read<AppState>().events.listen(_onEvent);
    });
  }

  void _onEvent(Map<String, dynamic> e) {
    final kind = e['kind'] as String?;
    if (kind != null && _celebrationEvents.contains(kind) && mounted) {
      setState(() {
        _celebrationText = _celebrationCopy(kind);
        _celebrate = true;
      });
      Future.delayed(SnickyDurations.celebration, () {
        if (mounted) setState(() => _celebrate = false);
      });
    }
  }

  String _celebrationCopy(String kind) => switch (kind) {
        'LEVEL_UP' => 'Level up! 🎉',
        'DIAMOND_UNLOCKED' => 'Diamond unlocked! 💎',
        'BONUS_AWARDED' => 'Surprise bonus! ✨',
        'PARTNER_CONFIRMED' => 'Confirmed together 💚',
        _ => 'Snick verified! 🎉',
      };

  void _goToSnicks() => setState(() => _tab = 1);

  @override
  Widget build(BuildContext context) {
    final screens = [
      HomeScreen(onGoToSnicks: _goToSnicks),
      SnicksScreen(key: _snicksKey),
      const ChatScreen(),
      const CommunityScreen(),
      const ProfileScreen(),
    ];
    const titles = ['SnickyLink', 'Snicks', 'Chat', 'Community', 'Profile'];

    return Scaffold(
      appBar: AppBar(
        title: _tab == 0
            ? const SnickyWordmark(fontSize: 22, tagline: false)
            : Text(titles[_tab]),
        centerTitle: false,
      ),
      body: SafeArea(
        bottom: false,
        child: CelebrationOverlay(
          celebrate: _celebrate,
          child: Stack(
            children: [
              IndexedStack(index: _tab, children: screens),
              if (_celebrate && _celebrationText != null)
                Positioned(
                  top: 12,
                  left: 20,
                  right: 20,
                  child: _CelebrationBanner(text: _celebrationText!),
                ),
            ],
          ),
        ),
      ),
      bottomNavigationBar: BottomNavigationBar(
        currentIndex: _tab,
        onTap: (i) => setState(() => _tab = i),
        items: const [
          BottomNavigationBarItem(
              icon: Icon(Icons.home_rounded), label: 'Home'),
          BottomNavigationBarItem(
              icon: Icon(Icons.auto_awesome_rounded), label: 'Snicks'),
          BottomNavigationBarItem(
              icon: Icon(Icons.chat_bubble_rounded), label: 'Chat'),
          BottomNavigationBarItem(
              icon: Icon(Icons.groups_rounded), label: 'Community'),
          BottomNavigationBarItem(
              icon: Icon(Icons.favorite_rounded), label: 'Profile'),
        ],
      ),
    );
  }
}

class _CelebrationBanner extends StatelessWidget {
  final String text;
  const _CelebrationBanner({required this.text});

  @override
  Widget build(BuildContext context) {
    return Material(
      color: Colors.transparent,
      child: Container(
        padding: const EdgeInsets.symmetric(horizontal: 18, vertical: 12),
        decoration: BoxDecoration(
          color: SnickyColors.deepGreen,
          borderRadius: BorderRadius.circular(SnickyRadius.pill),
          boxShadow: [
            BoxShadow(
                color: Colors.black.withValues(alpha: 0.25),
                blurRadius: 16,
                offset: const Offset(0, 6)),
          ],
        ),
        child: Text(
          text,
          textAlign: TextAlign.center,
          style: const TextStyle(
              color: Colors.white, fontWeight: FontWeight.w700, fontSize: 14),
        ),
      ),
    );
  }
}

import 'package:flutter/material.dart';

/// SnickyLink design tokens — EXACT brand palette (non-negotiable):
/// Copper #887368 · Light Copper #D29A8C · Warm Cream #EAD5CD ·
/// Deep Forest #1F302E · Deepest Forest #0F1D16 · Secondary Green #2E5E47.
class SnickyColors {
  // Brand (exact spec values)
  static const copper = Color(0xFF887368); // primary
  static const roseCopper = Color(0xFFD29A8C); // accent (Light Copper)
  static const blush = Color(0xFFEAD5CD); // Warm Cream
  static const cream = Color(0xFFEAD5CD); // light background = Warm Cream
  static const deepGreen = Color(0xFF1F302E); // Deep Forest (dark surface)
  static const darkGreen = Color(0xFF0F1D16); // Deepest Forest (dark bg)
  static const midGreen = Color(0xFF2E5E47); // Secondary Green (elevated)

  // Back-compat alias — always the primary copper
  static const terracotta = copper;

  // Semantic (derived from brand family — no blue/purple/neon)
  static const success = Color(0xFF2E5E47); // secondary green as success
  static const danger = Color(0xFFA05A4C); // muted copper-red
  static const gold = Color(0xFFC9A15E); // warm brass for highlights
}

/// Reduced-motion support (accessibility, spec section 23).
/// When enabled, celebration particles & long transitions collapse to
/// simple fades/scales.
class SnickyMotion {
  static bool reducedMotion = false;

  static Duration scaled(Duration d) =>
      reducedMotion ? const Duration(milliseconds: 150) : d;
}

class SnickySpacing {
  static const xs = 4.0;
  static const sm = 8.0;
  static const md = 16.0;
  static const lg = 24.0;
  static const xl = 32.0;
}

class SnickyRadius {
  static const sm = 10.0;
  static const md = 16.0;
  static const lg = 22.0;
  static const pill = 100.0;
}

class SnickyDurations {
  // Timing scale (spec section 19): micro 150-250 · normal 250-400 ·
  // emotional 400-800 · major 800-1200
  static const micro = Duration(milliseconds: 200);
  static const fast = Duration(milliseconds: 250);
  static const medium = Duration(milliseconds: 400);
  static const emotional = Duration(milliseconds: 650);
  static const slow = Duration(milliseconds: 800);
  static const major = Duration(milliseconds: 1100);
  static const celebration = Duration(milliseconds: 1400);
}

ThemeData snickyTheme(Brightness brightness) {
  final dark = brightness == Brightness.dark;

  // LIGHT: bg Warm Cream · primary Copper · accent Light Copper ·
  //        text Deep Forest · secondary Secondary Green
  // DARK:  bg Deepest Forest · surface Deep Forest · elevated Secondary
  //        Green · primary Copper · accent Light Copper · text Warm Cream
  final bg = dark ? SnickyColors.darkGreen : SnickyColors.cream;
  final surface = dark ? SnickyColors.deepGreen : const Color(0xFFF3E7E1);
  final onSurface = dark ? SnickyColors.blush : SnickyColors.deepGreen;
  final subtle = dark
      ? SnickyColors.blush.withValues(alpha: 0.6)
      : SnickyColors.deepGreen.withValues(alpha: 0.6);

  final base = ThemeData(
    useMaterial3: true,
    brightness: brightness,
    scaffoldBackgroundColor: bg,
    colorScheme: ColorScheme(
      brightness: brightness,
      primary: SnickyColors.copper,
      onPrimary: Colors.white,
      secondary: SnickyColors.midGreen,
      onSecondary: Colors.white,
      error: SnickyColors.danger,
      onError: Colors.white,
      surface: surface,
      onSurface: onSurface,
      surfaceContainerHighest:
          dark ? SnickyColors.midGreen.withValues(alpha: 0.35)
               : const Color(0xFFE0C9BF),
      outline: subtle,
    ),
  );

  return base.copyWith(
    textTheme: base.textTheme.apply(
      bodyColor: onSurface,
      displayColor: onSurface,
      fontFamily: 'Georgia',
    ),
    appBarTheme: AppBarTheme(
      backgroundColor: bg,
      foregroundColor: onSurface,
      elevation: 0,
      centerTitle: false,
      titleTextStyle: TextStyle(
        color: onSurface,
        fontSize: 22,
        fontWeight: FontWeight.w700,
        fontFamily: 'Georgia',
      ),
    ),
    cardTheme: CardThemeData(
      color: surface,
      elevation: dark ? 0 : 2,
      shadowColor: Colors.black.withValues(alpha: 0.08),
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(SnickyRadius.lg),
        side: dark
            ? BorderSide(color: SnickyColors.blush.withValues(alpha: 0.08))
            : BorderSide.none,
      ),
      margin: EdgeInsets.zero,
    ),
    elevatedButtonTheme: ElevatedButtonThemeData(
      style: ElevatedButton.styleFrom(
        backgroundColor: SnickyColors.terracotta,
        foregroundColor: Colors.white,
        elevation: 0,
        minimumSize: const Size.fromHeight(52),
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(SnickyRadius.pill),
        ),
        textStyle: const TextStyle(fontSize: 16, fontWeight: FontWeight.w700),
      ),
    ),
    outlinedButtonTheme: OutlinedButtonThemeData(
      style: OutlinedButton.styleFrom(
        foregroundColor: onSurface,
        minimumSize: const Size.fromHeight(52),
        side: BorderSide(color: subtle.withValues(alpha: 0.4)),
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(SnickyRadius.pill),
        ),
      ),
    ),
    inputDecorationTheme: InputDecorationTheme(
      filled: true,
      fillColor: dark
          ? SnickyColors.deepGreen
          : const Color(0xFFF3E7E1),
      hintStyle: TextStyle(color: subtle),
      contentPadding:
          const EdgeInsets.symmetric(horizontal: 20, vertical: 16),
      border: OutlineInputBorder(
        borderRadius: BorderRadius.circular(SnickyRadius.md),
        borderSide: BorderSide(color: subtle.withValues(alpha: 0.3)),
      ),
      enabledBorder: OutlineInputBorder(
        borderRadius: BorderRadius.circular(SnickyRadius.md),
        borderSide: BorderSide(color: subtle.withValues(alpha: 0.25)),
      ),
      focusedBorder: OutlineInputBorder(
        borderRadius: BorderRadius.circular(SnickyRadius.md),
        borderSide: const BorderSide(color: SnickyColors.terracotta, width: 1.5),
      ),
    ),
    bottomNavigationBarTheme: BottomNavigationBarThemeData(
      backgroundColor: surface,
      selectedItemColor: SnickyColors.terracotta,
      unselectedItemColor: subtle,
      type: BottomNavigationBarType.fixed,
      showUnselectedLabels: true,
      selectedLabelStyle:
          const TextStyle(fontSize: 11, fontWeight: FontWeight.w700),
      unselectedLabelStyle: const TextStyle(fontSize: 11),
    ),
    dividerTheme: DividerThemeData(
      color: subtle.withValues(alpha: 0.15),
    ),
    snackBarTheme: SnackBarThemeData(
      backgroundColor: dark ? SnickyColors.midGreen : SnickyColors.deepGreen,
      contentTextStyle: const TextStyle(color: Colors.white),
      behavior: SnackBarBehavior.floating,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(SnickyRadius.md),
      ),
    ),
  );
}

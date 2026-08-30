import 'package:flutter/material.dart';

/// SnickyLink design tokens — "Wine & Peach" brand palette (non-negotiable):
/// Muted Wine #6B2B3C (primary/CTAs) · Deep Wine-Black #3A1620 (secondary /
/// night surface) · Warm Peach #E8B99C (accent / highlights) ·
/// Blush White #FBF4F1 (day background) · Ink Wine #1E0E13 (night background).
class SnickyColors {
  // Brand (exact "Wine & Peach" spec values)
  static const mutedWine = Color(0xFF6B2B3C); // primary — CTAs, brand mark
  static const deepWine = Color(0xFF3A1620); // secondary — night surface
  static const peach = Color(0xFFE8B99C); // accent — highlights, reveal glow
  static const blushWhite = Color(0xFFFBF4F1); // day background
  static const inkWine = Color(0xFF1E0E13); // night background

  // Brand-mark accents (from logo illustration)
  static const leafGreen = Color(0xFF556B2F); // seedling leaves
  static const plum = Color(0xFF6B3B6B); // seed dot / palm accents

  // Semantic aliases mapped onto the new palette (keep old names working
  // across the codebase so screens don't need mass edits).
  static const copper = mutedWine; // primary
  static const terracotta = mutedWine; // primary alias
  static const roseCopper = peach; // accent
  static const blush = blushWhite; // warm light tone
  static const cream = blushWhite; // light background
  static const deepGreen = deepWine; // dark surface
  static const darkGreen = inkWine; // dark background
  static const midGreen = plum; // elevated dark accent

  // Semantic
  static const success = Color(0xFF6B8E23); // olive/leaf green as success
  static const danger = Color(0xFFA0384B); // wine-red for destructive
  static const gold = Color(0xFFE8B99C); // peach for highlights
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
  // DAY:  bg Blush White · surface soft blush · text Ink Wine
  // NIGHT: bg Ink Wine · surface Deep Wine-Black · text Blush White
  final bg = dark ? SnickyColors.inkWine : SnickyColors.blushWhite;
  final surface = dark ? SnickyColors.deepWine : const Color(0xFFF6E9E4);
  final onSurface = dark ? SnickyColors.blushWhite : SnickyColors.inkWine;
  final subtle = dark
      ? SnickyColors.blushWhite.withValues(alpha: 0.6)
      : SnickyColors.inkWine.withValues(alpha: 0.55);

  final base = ThemeData(
    useMaterial3: true,
    brightness: brightness,
    scaffoldBackgroundColor: bg,
    colorScheme: ColorScheme(
      brightness: brightness,
      primary: SnickyColors.mutedWine,
      onPrimary: Colors.white,
      secondary: SnickyColors.peach,
      onSecondary: SnickyColors.inkWine,
      error: SnickyColors.danger,
      onError: Colors.white,
      surface: surface,
      onSurface: onSurface,
      surfaceContainerHighest: dark
          ? SnickyColors.mutedWine.withValues(alpha: 0.30)
          : const Color(0xFFEFD9D0),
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
          ? SnickyColors.deepWine
          : const Color(0xFFF6E9E4),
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

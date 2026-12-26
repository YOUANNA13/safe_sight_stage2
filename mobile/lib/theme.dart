import 'package:flutter/material.dart';

/// The website's design: same colours (dashboard.css, style.css), cards, corners and light/dark themes.
class Brand {
  static const orange = Color(0xFFF59E0B);
  static const yellow = Color(0xFFFACC15); // the sign-in button
  static const ink = Color(0xFF111827);

  /// Each section has its own colour, as on the website.
  static const alerts = Color(0xFFDC2626);
  static const cameras = Color(0xFFCA8A04);
  static const analytics = Color(0xFF0284C7);
  static const workers = Color(0xFF9333EA);
}

@immutable
class Tones extends ThemeExtension<Tones> {
  final Color panel, line, muted, ok, okBg, bad, badBg, warn, warnBg, info, infoBg;
  const Tones({
    required this.panel, required this.line, required this.muted, required this.ok, required this.okBg,
    required this.bad, required this.badBg, required this.warn, required this.warnBg, required this.info,
    required this.infoBg,
  });

  static const light = Tones(
    panel: Color(0xFFFFFFFF), line: Color(0xFFE7E9EE), muted: Color(0xFF6B7280),
    ok: Color(0xFF15803D), okBg: Color(0xFFDCFCE7), bad: Color(0xFFB91C1C), badBg: Color(0xFFFEE2E2),
    warn: Color(0xFFB45309), warnBg: Color(0xFFFEF3C7), info: Color(0xFF1D4ED8), infoBg: Color(0xFFDBEAFE),
  );
  static const dark = Tones(
    panel: Color(0xFF121212), line: Color(0xFF2A2A2A), muted: Color(0xFF949494),
    ok: Color(0xFF4ADE80), okBg: Color(0xFF0B2A17), bad: Color(0xFFF87171), badBg: Color(0xFF2E1212),
    warn: Color(0xFFFBBF24), warnBg: Color(0xFF2E2208), info: Color(0xFF60A5FA), infoBg: Color(0xFF12233F),
  );

  static Tones of(BuildContext context) => Theme.of(context).extension<Tones>()!;

  @override
  Tones copyWith() => this;
  @override
  Tones lerp(Tones? other, double t) => t < 0.5 || other == null ? this : other;
}

ThemeData buildTheme(Brightness brightness) {
  final dark = brightness == Brightness.dark;
  final tones = dark ? Tones.dark : Tones.light;
  final text = dark ? const Color(0xFFECECEC) : Brand.ink;
  final scheme = ColorScheme.fromSeed(seedColor: Brand.orange, brightness: brightness).copyWith(
    primary: dark ? Brand.orange : const Color(0xFFB45309),
    onPrimary: dark ? Brand.ink : Colors.white,
    surface: dark ? Colors.black : const Color(0xFFF6F7F9),
    onSurface: text,
    onSurfaceVariant: tones.muted,
    error: tones.bad,
    outline: tones.line,
    outlineVariant: tones.line,
  );
  final shape = RoundedRectangleBorder(borderRadius: BorderRadius.circular(12));
  return ThemeData(
    colorScheme: scheme,
    scaffoldBackgroundColor: scheme.surface,
    extensions: [tones],
    appBarTheme: AppBarTheme(
      backgroundColor: dark ? const Color(0xFF0A0A0A) : Colors.white,
      surfaceTintColor: Colors.transparent,
      foregroundColor: text,
      titleTextStyle: TextStyle(color: text, fontSize: 20, fontWeight: FontWeight.w800),
      shape: Border(bottom: BorderSide(color: tones.line)),
    ),
    navigationBarTheme: NavigationBarThemeData(
      backgroundColor: dark ? const Color(0xFF0A0A0A) : Colors.white,
      surfaceTintColor: Colors.transparent,
      height: 68,
    ),
    inputDecorationTheme: InputDecorationTheme(
      filled: true,
      fillColor: dark ? const Color(0xFF1C1C1C) : const Color(0xFFF9FAFB),
      border: OutlineInputBorder(borderRadius: BorderRadius.circular(12), borderSide: BorderSide(color: tones.line)),
      enabledBorder:
          OutlineInputBorder(borderRadius: BorderRadius.circular(12), borderSide: BorderSide(color: tones.line)),
    ),
    filledButtonTheme: FilledButtonThemeData(
      style: FilledButton.styleFrom(
        backgroundColor: Brand.yellow,
        foregroundColor: Brand.ink,
        minimumSize: const Size(64, 48),
        shape: shape,
        textStyle: const TextStyle(fontSize: 16, fontWeight: FontWeight.w700),
      ),
    ),
    outlinedButtonTheme: OutlinedButtonThemeData(
      style: OutlinedButton.styleFrom(
        foregroundColor: text,
        side: BorderSide(color: tones.line),
        minimumSize: const Size(64, 48),
        shape: shape,
      ),
    ),
    dividerTheme: DividerThemeData(color: tones.line, space: 1),
    bottomSheetTheme: BottomSheetThemeData(backgroundColor: tones.panel, surfaceTintColor: Colors.transparent),
    dialogTheme: DialogThemeData(backgroundColor: tones.panel, surfaceTintColor: Colors.transparent),
  );
}

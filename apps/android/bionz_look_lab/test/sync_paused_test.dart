import 'package:bionz_look_lab/l10n/generated/app_localizations.dart';
import 'package:bionz_look_lab/models/sync_models.dart';
import 'package:bionz_look_lab/ui/sync_widgets.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

Widget _host(Widget child, {Locale locale = const Locale('en')}) => MaterialApp(
  locale: locale,
  localizationsDelegates: AppLocalizations.localizationsDelegates,
  supportedLocales: AppLocalizations.supportedLocales,
  home: Scaffold(body: child),
);

/// The sync stopped by itself (SyncPause.kt): Home and Gallery say why,
/// next to Start.
void main() {
  test('the snapshot reads why the sync stopped, "" when it does not say', () {
    expect(
      SyncSnapshot.fromMap({'syncPaused': 'androidLimit'}).syncPaused,
      'androidLimit',
    );
    expect(SyncSnapshot.fromMap({}).syncPaused, '');
  });

  Future<void> show(
    WidgetTester tester,
    SyncSnapshot s, {
    Locale locale = const Locale('en'),
    VoidCallback? onStart,
  }) async {
    await tester.pumpWidget(
      _host(
        SyncActivity(snapshot: s, onStartService: onStart ?? () {}),
        locale: locale,
      ),
    );
    await tester.pumpAndSettle();
  }

  testWidgets(
    "Android's daily limit: said in plain words, Start runs it again",
    (tester) async {
      var starts = 0;
      await show(
        tester,
        const SyncSnapshot(syncPaused: 'androidLimit'),
        onStart: () => starts++,
      );
      expect(
        find.text(
          'Android paused the sync for today: it had run in the background '
          'for too long. Tap Start to run it again.',
        ),
        findsOneWidget,
      );
      expect(find.text('Background sync is off.'), findsNothing);
      await tester.tap(find.text('Start'));
      expect(starts, 1);
    },
  );

  testWidgets('in French too', (tester) async {
    await show(
      tester,
      const SyncSnapshot(syncPaused: 'androidLimit'),
      locale: const Locale('fr'),
    );
    expect(
      find.text(
        "Android a mis la synchro en pause pour aujourd'hui : elle avait "
        'tourné trop longtemps en arrière-plan. Touchez Démarrer pour la '
        'relancer.',
      ),
      findsOneWidget,
    );
    expect(find.text('Démarrer'), findsOneWidget);
  });

  testWidgets('no camera for 10 minutes', (tester) async {
    await show(tester, const SyncSnapshot(syncPaused: 'noCamera'));
    expect(
      find.text(
        'No camera for 10 minutes, so the sync stopped to save battery. '
        'Tap Start when the camera is on.',
      ),
      findsOneWidget,
    );

    await show(
      tester,
      const SyncSnapshot(syncPaused: 'noCamera'),
      locale: const Locale('fr'),
    );
    expect(
      find.text(
        'Aucun appareil depuis 10 minutes : la synchro s\'est arrêtée '
        'pour économiser la batterie. Touchez Démarrer quand l\'appareil est '
        'allumé.',
      ),
      findsOneWidget,
    );
  });

  testWidgets("another refusal from Android is not called the daily limit", (
    tester,
  ) async {
    await show(tester, const SyncSnapshot(syncPaused: 'androidRefused'));
    expect(
      find.text(
        'Android did not let the sync run in the background. '
        'Tap Start to run it again.',
      ),
      findsOneWidget,
    );
    expect(find.textContaining('for today'), findsNothing);
  });

  testWidgets('stopped by the user, or an unknown reason: the usual line', (
    tester,
  ) async {
    await show(tester, const SyncSnapshot());
    expect(find.text('Background sync is off.'), findsOneWidget);
    await show(tester, const SyncSnapshot(syncPaused: 'later'));
    expect(find.text('Background sync is off.'), findsOneWidget);
  });

  testWidgets('a running sync never shows an old pause', (tester) async {
    await show(
      tester,
      const SyncSnapshot(
        serviceRunning: true,
        connectionState: 'Connected',
        syncPaused: 'androidLimit',
      ),
    );
    expect(find.textContaining('Android paused'), findsNothing);
  });
}

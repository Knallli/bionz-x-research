import 'package:bionz_look_lab/main.dart';
import 'package:bionz_look_lab/models/sync_models.dart';
import 'package:bionz_look_lab/services/camera_wifi.dart';
import 'package:bionz_look_lab/l10n/l10n.dart';
import 'package:bionz_look_lab/ui/camera_wifi_join.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'support/join_fakes.dart';

const _action = "Connect to the camera's Wi-Fi";

Finder _inPanel(Finder f) =>
    find.descendant(of: find.byType(CameraWifiJoinPanel), matching: f);

Future<void> _openSettings(WidgetTester tester, PlainBridge bridge) async {
  // The round-4 searching dot breathes forever: capture the app still.
  tester.platformDispatcher.accessibilityFeaturesTestValue =
      const FakeAccessibilityFeatures(disableAnimations: true);
  addTearDown(tester.platformDispatcher.clearAccessibilityFeaturesTestValue);
  tester.view.physicalSize = const Size(393, 852) * 2;
  tester.view.devicePixelRatio = 2;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(
    BionzLookLabApp(bridge: bridge, initialLanguage: 'en'),
  );
  await tester.pumpAndSettle();
  await tester.tap(find.byTooltip('Settings'));
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('Settings offers to connect; a tap asks Android through the '
      'bridge', (tester) async {
    final bridge = JoinBridge();
    await _openSettings(tester, bridge);
    expect(find.text('Join the camera Wi-Fi automatically'), findsOneWidget);
    expect(find.textContaining('uses it for photos only'), findsOneWidget);

    await tester.ensureVisible(find.text(_action));
    await tester.tap(find.text(_action));
    await tester.pumpAndSettle();
    expect(bridge.joins, 1);
    expect(bridge.calls, ['join']);
  });

  testWidgets('a name typed but not saved is saved before asking', (
    tester,
  ) async {
    final bridge = JoinBridge();
    await _openSettings(tester, bridge);
    await tester.enterText(find.byType(EditableText).first, 'CAM-2');
    await tester.pump();
    await tester.ensureVisible(find.text(_action));
    await tester.tap(find.text(_action));
    await tester.pumpAndSettle();
    expect(bridge.calls, ['save:CAM-2', 'join']);
    expect(bridge.config.ssid, 'CAM-2');
  });

  testWidgets('every outcome is said in plain words', (tester) async {
    final bridge = JoinBridge();
    await _openSettings(tester, bridge);
    await tester.ensureVisible(find.text(_action));
    await tester.pumpAndSettle();

    final expected = <CameraLinkState, String>{
      CameraLinkState.joining: 'Android asks you to confirm',
      CameraLinkState.connected: 'The internet stays on mobile data',
      CameraLinkState.searching: 'Looking for your camera',
      CameraLinkState.wifiOff: "The phone's Wi-Fi is off",
      CameraLinkState.notFound: 'with WiFiSync switched on',
      CameraLinkState.notJoined: 'Android does not say why',
      CameraLinkState.refused: 'twice in a row',
      CameraLinkState.timeout: 'Move closer to the camera',
      CameraLinkState.badPassword: '8 to 63 characters',
      CameraLinkState.needsPermission: 'Nearby Wi-Fi devices',
      CameraLinkState.lost: 'Tap Connect when the camera is back',
      CameraLinkState.error: 'boom',
    };
    for (final MapEntry(key: state, value: text) in expected.entries) {
      bridge.link(state, detail: state == CameraLinkState.error ? 'boom' : '');
      await tester.pumpAndSettle();
      expect(
        _inPanel(find.textContaining(text)),
        findsOneWidget,
        reason: state.name,
      );
      // Where a saved copy of the network may be in the way, say how to
      // clear it.
      expect(
        _inPanel(find.textContaining('Forget it in Android')),
        state.mayBeSavedNetwork ? findsOneWidget : findsNothing,
        reason: state.name,
      );
    }
  });

  testWidgets('while Android is asked, the button waits', (tester) async {
    final bridge = JoinBridge();
    await _openSettings(tester, bridge);
    bridge.link(CameraLinkState.joining);
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.text('Connecting…'));
    await tester.tap(find.text('Connecting…'));
    await tester.pumpAndSettle();
    expect(bridge.joins, 0);
    expect(find.text(_action), findsNothing);
  });

  testWidgets("with the phone's Wi-Fi off, the button turns it on instead of "
      'asking Android', (tester) async {
    final bridge = JoinBridge();
    await _openSettings(tester, bridge);
    bridge.link(CameraLinkState.wifiOff);
    await tester.pumpAndSettle();

    expect(
      _inPanel(
        find.text(
          "The phone's Wi-Fi is off. Turn it on to join the camera: the app "
          'connects by itself as soon as Wi-Fi is back.',
        ),
      ),
      findsOneWidget,
    );
    expect(_inPanel(find.text(_action)), findsNothing);
    // Neither the password nor a saved network is blamed.
    expect(_inPanel(find.textContaining('password')), findsNothing);
    expect(_inPanel(find.textContaining('Forget it in Android')), findsNothing);

    await tester.ensureVisible(_inPanel(find.text('Turn on Wi-Fi')));
    await tester.tap(_inPanel(find.text('Turn on Wi-Fi')));
    await tester.pumpAndSettle();
    expect(bridge.wifiPanels, 1);
    expect(bridge.joins, 0, reason: 'no request while Wi-Fi is off');

    // Wi-Fi back: the app asks by itself, then the usual button returns.
    bridge.link(CameraLinkState.searching);
    await tester.pumpAndSettle();
    expect(_inPanel(find.text(_action)), findsOneWidget);
    expect(_inPanel(find.text('Turn on Wi-Fi')), findsNothing);
  });

  testWidgets('not joined and refused name the real causes, in French too', (
    tester,
  ) async {
    Future<void> pump(CameraLinkState state, String language) =>
        tester.pumpWidget(
          MaterialApp(
            locale: Locale(language),
            localizationsDelegates: AppLocalizations.localizationsDelegates,
            supportedLocales: AppLocalizations.supportedLocales,
            home: Scaffold(
              body: CameraWifiJoinPanel(
                state: state,
                ssid: 'A6400-5G-SYNC',
                onJoin: () {},
                onTurnOnWifi: () {},
              ),
            ),
          ),
        );

    await pump(CameraLinkState.notJoined, 'en');
    for (final cause in [
      "Android's window was closed",
      'the password is not the one in wifisync.cfg',
      'the camera went to sleep or out of reach',
    ]) {
      expect(find.textContaining(cause), findsOneWidget, reason: cause);
    }
    await pump(CameraLinkState.refused, 'en');
    expect(find.textContaining('its window came back'), findsOneWidget);
    await pump(CameraLinkState.notJoined, 'fr');
    expect(find.textContaining('Android ne dit pas pourquoi'), findsOneWidget);
  });

  testWidgets('a bridge without the call shows no button', (tester) async {
    await _openSettings(tester, PlainBridge());
    expect(find.text(_action), findsNothing);
  });

  test('the snapshot carries the link state', () {
    final snap = SyncSnapshot.fromMap({
      'cameraLink': 'searching',
      'cameraLinkDetail': '',
    });
    expect(CameraLinkState.parse(snap.cameraLink), CameraLinkState.searching);
    expect(const SyncSnapshot().cameraLink, 'idle');
    expect(CameraLinkState.parse('somethingNew'), CameraLinkState.idle);
  });

  testWidgets('the wake-up hint shows for a lost link with files pending only', (
    tester,
  ) async {
    Future<void> pump(CameraLinkState state, int pending) async {
      await tester.pumpWidget(
        MaterialApp(
          locale: const Locale('en'),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: Scaffold(
            body: CameraWifiJoinPanel(
              state: state,
              ssid: 'A6400-5G-SYNC',
              onJoin: () {},
              onTurnOnWifi: () {},
              pendingFiles: pending,
            ),
          ),
        ),
      );
    }

    const hint = 'Press the shutter halfway to wake it';
    await pump(CameraLinkState.searching, 3);
    expect(find.textContaining(hint), findsOneWidget);
    await pump(CameraLinkState.searching, 0);
    expect(find.textContaining(hint), findsNothing);
    await pump(CameraLinkState.connected, 3);
    expect(find.textContaining(hint), findsNothing);
  });
}

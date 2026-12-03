package com.bionz.looklab

import android.app.ForegroundServiceStartNotAllowedException
import android.app.Notification
import android.app.NotificationManager
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Looper
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.Shadows.shadowOf
import org.robolectric.android.controller.ServiceController
import org.robolectric.annotation.Config

/**
 * Android's daily time limit for the service (onTimeout, then refused
 * starts) and the stop after ten minutes without a camera, on the real
 * service. The real limit cannot be waited for: Android's calls are made
 * directly (onTimeout) or played by a refusing [WifiSyncForegroundService.goForeground].
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [36])
class SyncPauseServiceTest {
    private lateinit var context: Context
    private lateinit var notifications: NotificationManager
    private val controllers = mutableListOf<ServiceController<WifiSyncForegroundService>>()

    @Before
    fun setUp() {
        context = RuntimeEnvironment.getApplication()
        notifications = context.getSystemService(NotificationManager::class.java)
        SyncPauseStore.clear(context)
    }

    @After
    fun tearDown() {
        for (c in controllers) {
            c.get().onStartCommand(intent(WifiSyncForegroundService.ACTION_STOP), 0, 99)
            idleUntil { !(WifiSyncForegroundService.getSnapshot(context)["serviceRunning"] as Boolean) }
            c.destroy()
        }
        SyncPauseStore.clear(context)
        context.deleteDatabase("bionz_wifisync.db")
    }

    private fun intent(action: String) =
        Intent(context, WifiSyncForegroundService::class.java).setAction(action)

    private fun newService(): WifiSyncForegroundService {
        val c = Robolectric.buildService(WifiSyncForegroundService::class.java).create()
        controllers += c
        return c.get()
    }

    /** Runs the main thread's queue until [done], for up to 5 s (the worker posts to it). */
    private fun idleUntil(done: () -> Boolean) {
        val deadline = System.nanoTime() + 5_000_000_000L
        while (!done() && System.nanoTime() < deadline) {
            shadowOf(Looper.getMainLooper()).idle()
            Thread.sleep(20)
        }
        shadowOf(Looper.getMainLooper()).idle()
    }

    private fun snapshot() = WifiSyncForegroundService.getSnapshot(context)

    private fun pauseNotice(): Notification? =
        shadowOf(notifications).getNotification(WifiSyncForegroundService.PAUSE_NOTIFICATION_ID)

    private fun Notification.text() = extras.getCharSequence(Notification.EXTRA_TEXT).toString()

    private val timeLimitExhausted = ForegroundServiceStartNotAllowedException(
        "Time limit already exhausted for foreground service type unknown"
    )

    @Test
    fun androidsTimeoutStopsTheServiceAtOnceAndSaysSo() {
        val service = newService()
        service.onStartCommand(intent(WifiSyncForegroundService.ACTION_START), 0, 1)
        assertTrue(snapshot()["serviceRunning"] as Boolean)

        service.onTimeout(1, ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC)

        // Within the call: Android allows only a few seconds.
        val shadow = shadowOf(service)
        assertTrue("stopSelf() called", shadow.isStoppedBySelf)
        assertTrue("out of the foreground", shadow.isForegroundStopped)
        assertFalse(snapshot()["serviceRunning"] as Boolean)
        assertEquals("androidLimit", snapshot()["syncPaused"])
        assertEquals(SyncPause.ANDROID_LIMIT, SyncPauseStore.load(context))
        val notice = pauseNotice()
        assertNotNull("the user is told", notice)
        notice!!
        assertEquals("Android paused the sync for today. Open the app to start it again.", notice.text())
        assertTrue("a swipe clears it", notice.flags and Notification.FLAG_ONGOING_EVENT == 0)

        // The camera link and the locks go without waiting for a file.
        idleUntil { WifiSyncForegroundService.currentCameraNetwork == null }
        assertNull(WifiSyncForegroundService.currentCameraNetwork)
    }

    @Test
    fun aRestartBySystemAfterTheLimitDoesNotCrash() {
        val service = newService()
        service.goForeground = { _, _, _ -> throw timeLimitExhausted }

        // START_STICKY: Android restarts the service with a null intent.
        val result = service.onStartCommand(null, 0, 1)

        assertEquals("no restart loop", Service.START_NOT_STICKY, result)
        assertTrue(shadowOf(service).isStoppedBySelf)
        assertFalse(snapshot()["serviceRunning"] as Boolean)
        assertEquals("androidLimit", snapshot()["syncPaused"])
        assertNotNull(pauseNotice())
    }

    @Test
    fun everyStartFromTheAppSurvivesARefusal() {
        for (action in listOf(
            WifiSyncForegroundService.ACTION_START,
            WifiSyncForegroundService.ACTION_SYNC_NOW,
            WifiSyncForegroundService.ACTION_JOIN_WIFI
        )) {
            SyncPauseStore.clear(context)
            val service = newService()
            service.goForeground = { _, _, _ -> throw timeLimitExhausted }

            val result = service.onStartCommand(intent(action), 0, 1)

            assertEquals(action, Service.START_NOT_STICKY, result)
            assertTrue(action, shadowOf(service).isStoppedBySelf)
            assertFalse(action, snapshot()["serviceRunning"] as Boolean)
            assertEquals(action, SyncPause.ANDROID_LIMIT, SyncPauseStore.load(context))
        }
    }

    @Test
    fun aRefusalWhileSyncingStopsTheSync() {
        val service = newService()
        service.onStartCommand(intent(WifiSyncForegroundService.ACTION_START), 0, 1)
        assertTrue(snapshot()["serviceRunning"] as Boolean)
        service.goForeground = { _, _, _ -> throw timeLimitExhausted }

        // "Connect to the camera's Wi-Fi" asks for the foreground again.
        service.onStartCommand(intent(WifiSyncForegroundService.ACTION_JOIN_WIFI), 0, 2)

        assertTrue(shadowOf(service).isStoppedBySelf)
        assertFalse(snapshot()["serviceRunning"] as Boolean)
        assertEquals("androidLimit", snapshot()["syncPaused"])
    }

    @Test
    fun anotherRefusalIsSaidAsSuch() {
        val service = newService()
        service.goForeground = { _, _, _ ->
            throw ForegroundServiceStartNotAllowedException("startForeground() not allowed")
        }

        service.onStartCommand(null, 0, 1)

        assertEquals("androidRefused", snapshot()["syncPaused"])
        assertEquals(
            "Android did not let the sync run in the background. Open the app to start it again.",
            pauseNotice()!!.text()
        )
    }

    @Test
    fun noCameraForTheWholeDelayStopsTheSync() {
        val service = newService()
        // No wait: the first miss is the last.
        service.cameraGiveUpMs = 0L
        service.onStartCommand(intent(WifiSyncForegroundService.ACTION_START), 0, 1)

        val shadow = shadowOf(service)
        idleUntil { shadow.isStoppedBySelf }

        assertTrue("the service stopped itself", shadow.isStoppedBySelf)
        assertTrue("out of the foreground", shadow.isForegroundStopped)
        assertFalse(snapshot()["serviceRunning"] as Boolean)
        assertEquals("noCamera", snapshot()["syncPaused"])
        assertEquals(
            "No camera for 10 minutes, so the sync stopped to save battery. Open the app to start it again.",
            pauseNotice()!!.text()
        )
    }

    @Test
    fun theCameraMissingForLessThanTheDelayKeepsTheSync() {
        val service = newService()
        service.onStartCommand(intent(WifiSyncForegroundService.ACTION_START), 0, 1)

        // The worker looks for the camera and finds none (no network here).
        Thread.sleep(300)
        shadowOf(Looper.getMainLooper()).idle()

        assertFalse(shadowOf(service).isStoppedBySelf)
        assertTrue(snapshot()["serviceRunning"] as Boolean)
        assertEquals("", snapshot()["syncPaused"])
        assertNull(pauseNotice())
    }

    @Test
    fun theNextStartClearsThePause() {
        val first = newService()
        first.onStartCommand(intent(WifiSyncForegroundService.ACTION_START), 0, 1)
        first.onTimeout(1, ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC)
        assertNotNull(pauseNotice())

        // The user opens the app and taps Start: Android allows it again.
        val again = newService()
        again.onStartCommand(intent(WifiSyncForegroundService.ACTION_START), 0, 1)

        assertTrue(snapshot()["serviceRunning"] as Boolean)
        assertEquals("", snapshot()["syncPaused"])
        assertNull(SyncPauseStore.load(context))
        assertNull("the notice is gone", pauseNotice())
    }

    @Test
    fun aPauseIsSaidWhenTheAppOpensInALaterProcess() {
        // Saved by a process that is gone; nothing in memory says it.
        SyncPauseStore.save(context, SyncPause.ANDROID_LIMIT)

        assertEquals("androidLimit", snapshot()["syncPaused"])
    }

    @Test
    fun aPauseOlderThanADayIsNoLongerSaid() {
        val now = 10L * SyncPauseStore.SHOWN_FOR_MS
        SyncPauseStore.save(context, SyncPause.ANDROID_LIMIT, atMs = now - SyncPauseStore.SHOWN_FOR_MS)
        assertNull(SyncPauseStore.load(context, nowMs = now))
        SyncPauseStore.save(context, SyncPause.ANDROID_LIMIT, atMs = now - SyncPauseStore.SHOWN_FOR_MS + 1)
        assertEquals(SyncPause.ANDROID_LIMIT, SyncPauseStore.load(context, nowMs = now))
    }
}

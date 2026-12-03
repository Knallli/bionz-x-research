package com.bionz.looklab

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** When the sync stops by itself, and what it says (SyncPause.kt). */
class SyncPauseTest {

    private class FakeClock(var ms: Long = 1_000L) {
        fun now() = ms
    }

    @Test
    fun theSyncGivesUpOnlyAfterTenMinutesWithoutTheCamera() {
        val clock = FakeClock()
        val absence = CameraAbsence(clock::now)

        assertFalse("the first miss starts the count", absence.missing())
        clock.ms += CameraAbsence.GIVE_UP_MS - 1
        assertFalse(absence.missing())
        clock.ms += 1
        assertTrue("ten minutes after the first miss", absence.missing())
        assertEquals(10 * 60_000L, CameraAbsence.GIVE_UP_MS)
    }

    @Test
    fun anAnswerFromTheCameraStartsTheCountAgain() {
        val clock = FakeClock()
        val absence = CameraAbsence(clock::now, giveUpMs = 1_000L)

        absence.missing()
        clock.ms += 900L
        absence.seen()
        clock.ms += 900L
        assertFalse("missing again since only now", absence.missing())
        clock.ms += 999L
        assertFalse(absence.missing())
        clock.ms += 1L
        assertTrue(absence.missing())
    }

    @Test
    fun androidsTimeLimitMessageIsTheDailyLimit() {
        // As logged on the phone (a service of two types) and as in Android's guide.
        assertEquals(
            SyncPause.ANDROID_LIMIT,
            SyncPause.ofRefusal("Time limit already exhausted for foreground service type unknown")
        )
        assertEquals(
            SyncPause.ANDROID_LIMIT,
            SyncPause.ofRefusal("Time limit already exhausted for foreground service type dataSync")
        )
    }

    @Test
    fun anotherRefusalIsNotCalledTheDailyLimit() {
        assertEquals(
            SyncPause.ANDROID_REFUSED,
            SyncPause.ofRefusal("startForegroundService() not allowed due to mAllowStartForeground false")
        )
        assertEquals(SyncPause.ANDROID_REFUSED, SyncPause.ofRefusal(null))
    }

    @Test
    fun wireNamesAreTheOnesTheAppReads() {
        assertEquals(
            listOf("androidLimit", "androidRefused", "noCamera"),
            SyncPause.entries.map { it.wire }
        )
        for (pause in SyncPause.entries) assertEquals(pause, SyncPause.fromWire(pause.wire))
        assertNull(SyncPause.fromWire(""))
        assertNull(SyncPause.fromWire(null))
    }

    @Test
    fun theNoticeFollowsTheAppsLanguageThenThePhones() {
        assertTrue(SyncPause.french(appLanguage = "fr", phoneLanguage = "en"))
        assertFalse(SyncPause.french(appLanguage = "en", phoneLanguage = "fr"))
        assertTrue(SyncPause.french(appLanguage = null, phoneLanguage = "fr"))
        assertFalse(SyncPause.french(appLanguage = null, phoneLanguage = "de"))
    }

    @Test
    fun everyNoticeSaysToOpenTheApp() {
        assertEquals(
            "Android a mis la synchro en pause pour aujourd'hui. Ouvrez l'app pour la relancer.",
            SyncPause.ANDROID_LIMIT.notice(french = true)
        )
        assertEquals(
            "Android paused the sync for today. Open the app to start it again.",
            SyncPause.ANDROID_LIMIT.notice(french = false)
        )
        for (pause in SyncPause.entries) {
            assertTrue(pause.notice(french = false).endsWith("Open the app to start it again."))
            assertTrue(pause.notice(french = true).endsWith("Ouvrez l'app pour la relancer."))
        }
    }
}

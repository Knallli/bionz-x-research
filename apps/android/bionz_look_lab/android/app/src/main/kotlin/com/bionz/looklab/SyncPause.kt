package com.bionz.looklab

import android.content.Context

// When the sync stops by itself (WifiSyncForegroundService), and what the
// user is told. The rules are plain Kotlin, unit tested on the JVM
// (SyncPauseTest); the service and its tests do the Android part.

/** Why the sync stopped by itself. Sent to Dart as `syncPaused`; kept until the next start. */
enum class SyncPause(val wire: String) {
    /**
     * Android's time limit for the service's dataSync type: 6 hours in 24 on
     * Android 15 and later, reset when the app comes to the foreground.
     * Android called onTimeout, or refused a start with "Time limit already
     * exhausted".
     */
    ANDROID_LIMIT("androidLimit"),

    /** Android refused the foreground for another reason (a start from the background). */
    ANDROID_REFUSED("androidRefused"),

    /** No camera for [CameraAbsence.GIVE_UP_MS]: the sync stopped rather than search on. */
    NO_CAMERA("noCamera");

    /** The notification's text, in the app's language. */
    fun notice(french: Boolean): String = when (this) {
        ANDROID_LIMIT -> if (french) {
            "Android a mis la synchro en pause pour aujourd'hui. Ouvrez l'app pour la relancer."
        } else {
            "Android paused the sync for today. Open the app to start it again."
        }
        ANDROID_REFUSED -> if (french) {
            "Android n'a pas laissé la synchro tourner en arrière-plan. Ouvrez l'app pour la relancer."
        } else {
            "Android did not let the sync run in the background. Open the app to start it again."
        }
        NO_CAMERA -> if (french) {
            "Aucun appareil depuis 10 minutes\u00a0: la synchro s'est arrêtée pour économiser la batterie. " +
                "Ouvrez l'app pour la relancer."
        } else {
            "No camera for 10 minutes, so the sync stopped to save battery. Open the app to start it again."
        }
    }

    companion object {
        fun fromWire(wire: String?): SyncPause? = entries.firstOrNull { it.wire == wire }

        /** The app's own language choice (Settings), else the phone's. */
        fun french(appLanguage: String?, phoneLanguage: String): Boolean =
            (appLanguage ?: phoneLanguage) == "fr"

        /**
         * A refused foreground start: Android's daily limit when its message
         * says so ("Time limit already exhausted for foreground service type
         * dataSync"), another refusal otherwise.
         */
        fun ofRefusal(message: String?): SyncPause =
            if (message?.contains("time limit", ignoreCase = true) == true) ANDROID_LIMIT else ANDROID_REFUSED
    }
}

/**
 * How long the camera has been missing in one sync run. The worker calls
 * [missing] each time it finds no camera (no camera network, or no answer)
 * and [seen] each time the camera answers. Worker thread only.
 */
class CameraAbsence(private val now: () -> Long, private val giveUpMs: Long = GIVE_UP_MS) {
    private var since = NEVER

    fun seen() {
        since = NEVER
    }

    /** Notes that the camera is missing; true once it has been missing for [giveUpMs]. */
    fun missing(): Boolean {
        val t = now()
        if (since == NEVER) since = t
        return t - since >= giveUpMs
    }

    companion object {
        /**
         * Ten minutes: about ten requests for the camera network (the link
         * asks again about once a minute), and under 3 % of Android's
         * 6 hours a day for the service.
         */
        const val GIVE_UP_MS = 10 * 60_000L
        private const val NEVER = Long.MIN_VALUE
    }
}

/** The last pause, kept across processes so the app can say it when it opens. */
object SyncPauseStore {
    private const val PREFS = "bionz_sync_pause"
    private const val KEY_REASON = "reason"
    private const val KEY_AT = "at"

    /** Older than this, a pause is no longer worth saying. */
    const val SHOWN_FOR_MS = 24 * 60 * 60_000L

    fun save(context: Context, pause: SyncPause, atMs: Long = System.currentTimeMillis()) {
        prefs(context).edit().putString(KEY_REASON, pause.wire).putLong(KEY_AT, atMs).apply()
    }

    fun clear(context: Context) {
        prefs(context).edit().remove(KEY_REASON).remove(KEY_AT).apply()
    }

    fun load(context: Context, nowMs: Long = System.currentTimeMillis()): SyncPause? {
        val p = prefs(context)
        val pause = SyncPause.fromWire(p.getString(KEY_REASON, null)) ?: return null
        val at = p.getLong(KEY_AT, 0L)
        return if (nowMs - at in 0 until SHOWN_FOR_MS) pause else null
    }

    private fun prefs(context: Context) = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
}

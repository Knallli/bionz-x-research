package com.bionz.looklab

import android.net.ConnectivityManager
import android.net.Network
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.shadows.ShadowNetwork

/**
 * The camera Wi-Fi link's state machine, with fakes for Android's request,
 * the clock, the approvals, the scan and the phone's Wi-Fi switch: first
 * join, refusal, camera not there, camera lost and back, quick refusals,
 * timeouts, stop, and the phone's Wi-Fi off then back.
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [36])
class CameraLinkTest {
    private val ssid = "A6400-5G-SYNC"
    private val psk = "a6400-wifisync"
    private val bssid = "02:11:22:33:44:55"

    private class FakeRequester : LinkRequester {
        val requests = mutableListOf<LinkSpec>()
        val released = mutableListOf<ConnectivityManager.NetworkCallback>()
        var callback: ConnectivityManager.NetworkCallback? = null
        var failWith: Throwable? = null

        override fun request(spec: LinkSpec, callback: ConnectivityManager.NetworkCallback) {
            failWith?.let { throw it }
            requests += spec
            this.callback = callback
        }

        override fun release(callback: ConnectivityManager.NetworkCallback) {
            released += callback
            if (this.callback === callback) this.callback = null
        }
    }

    private class FakeClock : LinkClock {
        var now = 0L
        private val tasks = mutableListOf<Pair<Long, () -> Unit>>()

        override fun now() = now

        override fun schedule(delayMs: Long, task: () -> Unit): () -> Unit {
            val entry = (now + delayMs) to task
            tasks += entry
            return { tasks.remove(entry) }
        }

        fun advance(ms: Long) {
            val until = now + ms
            while (true) {
                val next = tasks.filter { it.first <= until }.minByOrNull { it.first } ?: break
                tasks.remove(next)
                now = next.first
                next.second()
            }
            now = until
        }

        val pending get() = tasks.size
    }

    private class FakeApprovals : LinkApprovals {
        var ssid: String? = null
        var bssid: String? = null
        override fun isApproved(ssid: String) = this.ssid == ssid
        override fun approvedBssid(ssid: String) = if (isApproved(ssid)) bssid else null
        override fun markApproved(ssid: String, bssid: String?) {
            this.ssid = ssid
            this.bssid = bssid ?: this.bssid
        }

        override fun forget() {
            ssid = null
            bssid = null
        }
    }

    private val requester = FakeRequester()
    private val clock = FakeClock()
    private val approvals = FakeApprovals()
    private var scan: Map<String, Set<String>>? = null
    private var wifi = true
    private val logs = mutableListOf<String>()
    private val statuses = mutableListOf<LinkStatus>()
    private var bound: Network? = null

    private fun link(sdk: Int = 36) = CameraLink(
        requester = requester,
        clock = clock,
        approvals = approvals,
        visibleAccessPoints = { scan },
        wifiOn = { wifi },
        sdkInt = sdk,
        log = { logs += it },
        listener = object : LinkListener {
            override fun onNetwork(network: Network?) {
                bound = network
            }

            override fun onStatus(status: LinkStatus, detail: String) {
                statuses += status
            }
        }
    )

    private fun net(id: Int): Network = ShadowNetwork.newInstance(id)

    @Test
    fun firstJoinConnectsBindsAndRemembersTheApproval() {
        val link = link()
        scan = mapOf(ssid to setOf(bssid))
        link.start(ssid, psk, userAsked = true, autoReconnect = true)
        assertEquals(LinkStatus.JOINING, link.status)
        assertEquals(ssid, requester.requests.single().ssid)
        assertNull("Android 13+: by name only", requester.requests.single().bssid)

        val n = net(101)
        requester.callback!!.onAvailable(n)
        assertEquals(LinkStatus.CONNECTED, link.status)
        assertEquals(n, bound)
        assertTrue(approvals.isApproved(ssid))
        assertEquals(bssid, approvals.bssid)
    }

    @Test
    fun refusedFirstWindowSaysSoAndDoesNotAskAgain() {
        val link = link()
        scan = mapOf(ssid to setOf(bssid)) // the camera is there
        link.start(ssid, psk, userAsked = true, autoReconnect = true)
        clock.advance(2_000)
        requester.callback!!.onUnavailable()

        assertEquals(LinkStatus.NOT_JOINED, link.status)
        assertEquals(1, requester.released.size)
        clock.advance(10 * 60_000)
        assertEquals("no second window", 1, requester.requests.size)
    }

    @Test
    fun cameraNotInTheScanIsNotFound() {
        val link = link()
        scan = mapOf("HomeWifi" to setOf("aa:bb:cc:dd:ee:ff"))
        link.start(ssid, psk, userAsked = true, autoReconnect = true)
        clock.advance(30_000)
        requester.callback!!.onUnavailable()
        assertEquals(LinkStatus.NOT_FOUND, link.status)
    }

    @Test
    fun unreadableScanGivesTheCombinedReason() {
        assertEquals(LinkStatus.NOT_JOINED, CameraLink.classifyUnavailable(ssid, null))
        assertEquals(LinkStatus.NOT_JOINED, CameraLink.classifyUnavailable(ssid, emptyMap()))
        assertEquals(
            LinkStatus.NOT_FOUND,
            CameraLink.classifyUnavailable(ssid, mapOf("Other" to setOf(bssid)))
        )
    }

    @Test
    fun cameraLostThenBackReconnectsSilentlyWithBackoff() {
        val link = link()
        link.start(ssid, psk, userAsked = true, autoReconnect = true)
        val first = net(1)
        requester.callback!!.onAvailable(first)

        // Camera asleep or WiFiSync OFF.
        requester.callback!!.onLost(first)
        assertEquals(LinkStatus.SEARCHING, link.status)
        assertNull(bound)
        assertEquals("the old request is released", 1, requester.released.size)
        assertEquals(1, requester.requests.size)

        // First retry after 5 s: Android scans 3 times, finds nothing.
        clock.advance(5_000)
        assertEquals(2, requester.requests.size)
        clock.advance(30_000)
        requester.callback!!.onUnavailable()
        assertEquals(LinkStatus.SEARCHING, link.status)

        // Next pause doubles (10 s); camera back on the third try.
        clock.advance(9_999)
        assertEquals(2, requester.requests.size)
        clock.advance(1)
        assertEquals(3, requester.requests.size)
        val again = net(2)
        requester.callback!!.onAvailable(again)
        assertEquals(LinkStatus.CONNECTED, link.status)
        assertEquals(again, bound)

        // One SEARCHING line for the whole wait, no error in between.
        assertEquals(
            listOf(LinkStatus.JOINING, LinkStatus.CONNECTED, LinkStatus.SEARCHING, LinkStatus.CONNECTED),
            statuses
        )
    }

    @Test
    fun backoffStopsGrowingAtFifteenSeconds() {
        val link = link()
        approvals.markApproved(ssid, null)
        link.start(ssid, psk, userAsked = false, autoReconnect = true)
        repeat(8) {
            clock.advance(30_000)
            requester.callback?.onUnavailable()
            clock.advance(CameraLink.MAX_BACKOFF_MS)
        }
        assertEquals(LinkStatus.SEARCHING, link.status)
        assertTrue(requester.requests.size >= 8)
    }

    @Test
    fun lostThenBackWithinTenSecondsIsRequestedAgainInsideTheCap() {
        val link = link()
        link.start(ssid, psk, userAsked = true, autoReconnect = true)
        val first = net(1)
        requester.callback!!.onAvailable(first)
        requester.callback!!.onLost(first)
        clock.advance(CameraLink.FIRST_BACKOFF_MS)
        assertEquals(2, requester.requests.size)
        val again = net(2)
        requester.callback!!.onAvailable(again)
        assertEquals(LinkStatus.CONNECTED, link.status)
        assertEquals(again, bound)
    }

    @Test
    fun onUnavailableAsksAgainWithinTheCapEvenAfterManyFailures() {
        val link = link()
        approvals.markApproved(ssid, null)
        link.start(ssid, psk, userAsked = false, autoReconnect = true)
        repeat(6) { i ->
            clock.advance(30_000) // Android's three scans
            requester.callback!!.onUnavailable()
            val before = requester.requests.size
            clock.advance(CameraLink.MAX_BACKOFF_MS)
            assertEquals("re-request $i inside the cap", before + 1, requester.requests.size)
        }
        assertEquals(15_000L, CameraLink.MAX_BACKOFF_MS)
        assertEquals("one SEARCHING line, none per retry", 1, logs.count { it.startsWith("Looking for") })
    }

    @Test
    fun twoQuickRefusalsWhileSearchingStopAskingAndForgetTheApproval() {
        val link = link()
        approvals.markApproved(ssid, null)
        link.start(ssid, psk, userAsked = false, autoReconnect = true)
        clock.advance(1_000)
        requester.callback!!.onUnavailable() // window shown again, refused
        assertEquals(LinkStatus.SEARCHING, link.status)
        clock.advance(CameraLink.FIRST_BACKOFF_MS)
        clock.advance(1_000)
        requester.callback!!.onUnavailable()

        assertEquals(LinkStatus.REFUSED, link.status)
        assertFalse(approvals.isApproved(ssid))
        clock.advance(10 * 60_000)
        assertEquals(2, requester.requests.size)
    }

    @Test
    fun aRestartWithoutApprovalWaitsForTheUser() {
        val link = link()
        link.start(ssid, psk, userAsked = false, autoReconnect = true)
        assertEquals(LinkStatus.IDLE, link.status)
        assertTrue(requester.requests.isEmpty())
    }

    @Test
    fun noAnswerInTimeIsATimeout() {
        val link = link()
        link.start(ssid, psk, userAsked = true, autoReconnect = true)
        clock.advance(CameraLink.ATTEMPT_TIMEOUT_MS)
        assertEquals(LinkStatus.TIMEOUT, link.status)
        assertEquals(1, requester.released.size)
    }

    @Test
    fun aPasswordAndroidCannotUseIsNeverRequested() {
        val link = link()
        link.start(ssid, "short", userAsked = true, autoReconnect = true)
        assertEquals(LinkStatus.BAD_PASSWORD, link.status)
        assertTrue(requester.requests.isEmpty())
        assertFalse(CameraLink.isUsablePassphrase("x".repeat(64)))
        assertFalse(CameraLink.isUsablePassphrase("caméra-wifi"))
        assertTrue(CameraLink.isUsablePassphrase(psk))
    }

    @Test
    fun missingPermissionIsReported() {
        val link = link()
        requester.failWith = SecurityException("NEARBY_WIFI_DEVICES")
        link.start(ssid, psk, userAsked = true, autoReconnect = true)
        assertEquals(LinkStatus.NEEDS_PERMISSION, link.status)
    }

    @Test
    fun stopReleasesTheRequestAndThePendingRetry() {
        val link = link()
        link.start(ssid, psk, userAsked = true, autoReconnect = true)
        val n = net(7)
        requester.callback!!.onAvailable(n)
        requester.callback!!.onLost(n)
        assertEquals(1, clock.pending)

        link.stop()
        assertEquals(LinkStatus.IDLE, link.status)
        assertEquals(0, clock.pending)
        clock.advance(10 * 60_000)
        assertEquals(1, requester.requests.size)

        // A stop while connected releases the held request.
        link.start(ssid, psk, userAsked = true, autoReconnect = true)
        val held = requester.callback!!
        held.onAvailable(net(8))
        link.stop()
        assertTrue(requester.released.contains(held))
        assertNull(bound)
    }

    @Test
    fun withoutAutoReconnectALossAsksForATap() {
        val link = link()
        link.start(ssid, psk, userAsked = true, autoReconnect = false)
        val n = net(3)
        requester.callback!!.onAvailable(n)
        requester.callback!!.onLost(n)
        assertEquals(LinkStatus.LOST, link.status)
        clock.advance(10 * 60_000)
        assertEquals(1, requester.requests.size)
    }

    @Test
    fun android12AsksAgainByTheApprovedAccessPointOnlyWhenItIsInView() {
        val link = link(sdk = 31)
        scan = mapOf(ssid to setOf(bssid))
        link.start(ssid, psk, userAsked = true, autoReconnect = true)
        val n = net(4)
        requester.callback!!.onAvailable(n)
        assertEquals(bssid, approvals.bssid)

        requester.callback!!.onLost(n)
        scan = emptyMap()
        clock.advance(CameraLink.FIRST_BACKOFF_MS)
        assertEquals("not in view: no request, no window", 1, requester.requests.size)
        assertEquals(LinkStatus.SEARCHING, link.status)

        scan = mapOf(ssid to setOf(bssid))
        clock.advance(2 * CameraLink.FIRST_BACKOFF_MS)
        assertEquals(2, requester.requests.size)
        assertEquals(bssid, requester.requests.last().bssid)
    }

    @Test
    fun android12WithoutAKnownAccessPointDoesNotRetryOnItsOwn() {
        val link = link(sdk = 30)
        scan = null // no location permission: BSSID unknown
        link.start(ssid, psk, userAsked = true, autoReconnect = true)
        val n = net(5)
        requester.callback!!.onAvailable(n)
        requester.callback!!.onLost(n)
        assertEquals(LinkStatus.LOST, link.status)
        clock.advance(10 * 60_000)
        assertEquals(1, requester.requests.size)
    }

    // The phone's Wi-Fi off (seen on a Samsung phone): Android answered
    // every request at once with onUnavailable ("Request with wifi network
    // specifier when wifi is off. Rejecting"), and the app said the window
    // was closed or the password was wrong.

    @Test
    fun withThePhonesWifiOffATapAsksAndroidNothingAndSaysSo() {
        val link = link()
        wifi = false
        repeat(10) { link.start(ssid, psk, userAsked = true, autoReconnect = true) }
        assertEquals(LinkStatus.WIFI_OFF, link.status)
        assertTrue("no request while Wi-Fi is off", requester.requests.isEmpty())
        assertEquals("no retry planned while Wi-Fi is off", 0, clock.pending)
        clock.advance(10 * 60_000)
        assertTrue(requester.requests.isEmpty())
        assertTrue(logs.any { it.startsWith("Phone Wi-Fi is off") })
    }

    @Test
    fun wifiBackAsksAgainByItselfTheWayTheUserAsked() {
        val link = link()
        wifi = false
        link.start(ssid, psk, userAsked = true, autoReconnect = true)

        wifi = true
        link.onWifiChanged(true)
        link.onWifiChanged(true) // the sticky broadcast, then the real one
        clock.advance(CameraLink.WIFI_BACK_DELAY_MS - 1)
        assertTrue(requester.requests.isEmpty())
        clock.advance(1)
        assertEquals("one request, not one per broadcast", 1, requester.requests.size)
        assertEquals("a tap: Android may show its window", LinkStatus.JOINING, link.status)

        requester.callback!!.onAvailable(net(11))
        assertEquals(LinkStatus.CONNECTED, link.status)
    }

    @Test
    fun androidTurningDownRequestsWhileWifiIsOffIsNotARefusal() {
        // The log's case: approved before, and every request turned down at
        // once. Before the fix, two of them meant REFUSED and the approval
        // was forgotten.
        val link = link()
        approvals.markApproved(ssid, bssid)
        link.start(ssid, psk, userAsked = false, autoReconnect = true)
        assertEquals(1, requester.requests.size)
        wifi = false // switched off as the request went out
        requester.callback!!.onUnavailable()

        assertEquals(LinkStatus.WIFI_OFF, link.status)
        assertTrue("the approval stays", approvals.isApproved(ssid))
        clock.advance(10 * 60_000)
        assertEquals("no retry while Wi-Fi is off", 1, requester.requests.size)
        assertFalse(statuses.contains(LinkStatus.REFUSED))
        assertFalse(statuses.contains(LinkStatus.NOT_JOINED))
    }

    @Test
    fun wifiSwitchedOffWhileConnectedWaitsThenRejoinsWithoutAWindow() {
        val link = link()
        link.start(ssid, psk, userAsked = true, autoReconnect = true)
        val held = requester.callback!!
        held.onAvailable(net(12))

        wifi = false
        link.onWifiChanged(false)
        assertEquals(LinkStatus.WIFI_OFF, link.status)
        assertNull(bound)
        assertTrue("the request is let go", requester.released.contains(held))
        clock.advance(10 * 60_000)
        assertEquals(1, requester.requests.size)

        wifi = true
        link.onWifiChanged(true)
        clock.advance(CameraLink.WIFI_BACK_DELAY_MS)
        assertEquals(2, requester.requests.size)
        assertEquals("silent, like after any loss", LinkStatus.SEARCHING, link.status)
    }

    @Test
    fun wifiOffWhileSearchingCancelsThePlannedRetry() {
        val link = link()
        link.start(ssid, psk, userAsked = true, autoReconnect = true)
        val n = net(13)
        requester.callback!!.onAvailable(n)
        requester.callback!!.onLost(n)
        assertEquals(LinkStatus.SEARCHING, link.status)
        assertEquals(1, clock.pending)

        wifi = false
        link.onWifiChanged(false)
        assertEquals(LinkStatus.WIFI_OFF, link.status)
        assertEquals(0, clock.pending)
        clock.advance(10 * 60_000)
        assertEquals(1, requester.requests.size)
    }

    @Test
    fun aLossWithWifiAlreadyOffGoesStraightToWaiting() {
        val link = link()
        link.start(ssid, psk, userAsked = true, autoReconnect = true)
        val n = net(14)
        requester.callback!!.onAvailable(n)
        wifi = false
        requester.callback!!.onLost(n)
        assertEquals(LinkStatus.WIFI_OFF, link.status)
        assertEquals(0, clock.pending)
        assertFalse(statuses.contains(LinkStatus.SEARCHING))
    }

    @Test
    fun android11LeavesTheRequestUnansweredWhileWifiIsOffNotATimeout() {
        // Android 10 and 11 park a request while Wi-Fi is off: no answer,
        // so the app's own timeout fires.
        val link = link(sdk = 30)
        link.start(ssid, psk, userAsked = true, autoReconnect = true)
        wifi = false
        clock.advance(CameraLink.ATTEMPT_TIMEOUT_MS)
        assertEquals(LinkStatus.WIFI_OFF, link.status)
        assertFalse(statuses.contains(LinkStatus.TIMEOUT))
    }

    @Test
    fun wifiBackWithoutAnApprovalAndNoTapWaitsForTheUser() {
        // Android 12: connected, then Wi-Fi off; without a known access point
        // a silent request could bring Android's window up with nobody there.
        val link = link(sdk = 31)
        scan = null
        link.start(ssid, psk, userAsked = true, autoReconnect = true)
        requester.callback!!.onAvailable(net(15))
        wifi = false
        link.onWifiChanged(false)
        wifi = true
        link.onWifiChanged(true)
        clock.advance(CameraLink.WIFI_BACK_DELAY_MS)
        assertEquals(LinkStatus.LOST, link.status)
        assertEquals(1, requester.requests.size)
    }

    @Test
    fun wifiOffAgainBeforeTheRetryCancelsIt() {
        val link = link()
        wifi = false
        link.start(ssid, psk, userAsked = true, autoReconnect = true)
        wifi = true
        link.onWifiChanged(true)
        wifi = false
        link.onWifiChanged(false)
        clock.advance(10 * 60_000)
        assertTrue(requester.requests.isEmpty())
        assertEquals(LinkStatus.WIFI_OFF, link.status)
    }

    @Test
    fun afterWifiIsBackFailuresUseTheNormalBackoff() {
        val link = link()
        approvals.markApproved(ssid, null)
        wifi = false
        link.start(ssid, psk, userAsked = false, autoReconnect = true)
        wifi = true
        link.onWifiChanged(true)
        clock.advance(CameraLink.WIFI_BACK_DELAY_MS)
        assertEquals(1, requester.requests.size)

        // The camera is not there: Android's three scans, then no.
        clock.advance(30_000)
        requester.callback!!.onUnavailable()
        clock.advance(CameraLink.FIRST_BACKOFF_MS - 1)
        assertEquals("not before the first pause", 1, requester.requests.size)
        clock.advance(1)
        assertEquals(2, requester.requests.size)
        clock.advance(30_000)
        requester.callback!!.onUnavailable()
        clock.advance(2 * CameraLink.FIRST_BACKOFF_MS - 1)
        assertEquals("the pause doubles", 2, requester.requests.size)
        clock.advance(1)
        assertEquals(3, requester.requests.size)
    }

    @Test
    fun wifiChangesWithoutALinkDoNothing() {
        val link = link()
        link.onWifiChanged(false)
        link.onWifiChanged(true)
        clock.advance(10 * 60_000)
        assertEquals(LinkStatus.IDLE, link.status)
        assertTrue(requester.requests.isEmpty())

        // Stopped while waiting for Wi-Fi: nothing comes back.
        wifi = false
        link.start(ssid, psk, userAsked = true, autoReconnect = true)
        link.stop()
        wifi = true
        link.onWifiChanged(true)
        clock.advance(10 * 60_000)
        assertTrue(requester.requests.isEmpty())
    }

    @Test
    fun thePasswordNeverReachesTheLog() {
        val link = link()
        link.start(ssid, psk, userAsked = true, autoReconnect = true)
        requester.callback!!.onUnavailable()
        link.start(ssid, psk, userAsked = true, autoReconnect = true)
        requester.callback!!.onAvailable(net(9))
        link.stop()
        assertTrue(logs.isNotEmpty())
        assertTrue(logs.none { it.contains(psk) })
        assertFalse(requester.requests.first().toString().contains(psk))
    }
}

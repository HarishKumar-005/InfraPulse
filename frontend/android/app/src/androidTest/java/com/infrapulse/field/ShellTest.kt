package com.infrapulse.field

import androidx.test.core.app.ActivityScenario
import androidx.test.ext.junit.runners.AndroidJUnit4
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

@RunWith(AndroidJUnit4::class)
class ShellTest {
    @Test fun bundledReactAndBridge() {
        ActivityScenario.launch(MainActivity::class.java).use { scenario ->
            var ready = false
            for (i in 0..45) {
                val latch = CountDownLatch(1)
                scenario.onActivity { activity ->
                    val view=activity.bridge.webView
                    assertFalse(view.settings.allowFileAccess)
                    assertFalse(view.settings.allowContentAccess)
                    val host = activity.bridge.config.hostname
                    assertTrue(host.startsWith("field."))
                    assertNull(activity.bridge.config.serverUrl)
                    assertFalse(android.webkit.CookieManager.getInstance().acceptThirdPartyCookies(view))
                    view.evaluateJavascript("""
                        location.origin === 'https://$host' &&
                        document.querySelector('#root')?.childElementCount > 0 &&
                        document.body.innerText.length > 20 &&
                        !!window.Capacitor?.isPluginAvailable('FieldCapture')
                    """) {
                        ready=it=="true"
                        latch.countDown()
                    }
                }
                latch.await(2,TimeUnit.SECONDS)
                if (ready) break
                Thread.sleep(1000)
            }
            assertTrue("Local React application and bridge must both load",ready)
            // Verify the configured origin serves the exact local preview bytes only once.
            val bytes = byteArrayOf(2, 7, 11)
            val expiry = android.os.SystemClock.elapsedRealtime() + 120000
            val meta = org.json.JSONObject().put("created", android.os.SystemClock.elapsedRealtime())
                .put("until", expiry).put("deadline", System.currentTimeMillis() + 120000)
                .put("google", false).put("envelope", org.json.JSONObject()
                    .put("capture_id", java.util.UUID.randomUUID().toString()))
            val handle = DraftStore.expose(Pending(meta, bytes)).getString("handle")!!
            scenario.onActivity { activity ->
                activity.bridge.webView.evaluateJavascript("""
                    (async () => {
                        const url = '/_field/$handle'
                        const first = await fetch(url, {cache:'no-store'})
                        const data = new Uint8Array(await first.arrayBuffer())
                        const second = await fetch(url, {cache:'no-store'})
                        window.previewTestPassed = first.ok && data.join() === '2,7,11' && second.status === 404
                    })()
                """, null)
            }
            var preview = false
            for (attempt in 0..30) {
                val latch = CountDownLatch(1)
                scenario.onActivity { activity ->
                    activity.bridge.webView.evaluateJavascript("window.previewTestPassed === true") {
                        preview = it == "true"
                        latch.countDown()
                    }
                }
                latch.await(2, TimeUnit.SECONDS)
                if (preview) break
                Thread.sleep(500)
            }
            assertTrue("WebView must read the private preview exactly once", preview)
        }
    }

    @Test fun interruptionWithoutSessionClosesCamera() {
        FieldCameraActivity.current=null
        ActivityScenario.launch(FieldCameraActivity::class.java).use { scenario ->
            assertEquals(androidx.lifecycle.Lifecycle.State.DESTROYED,scenario.state)
        }
    }
}

package com.infrapulse.field

import android.Manifest
import android.app.Activity
import android.content.Intent
import android.view.View
import android.view.ViewGroup
import android.widget.Button
import androidx.test.core.app.ActivityScenario
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import java.util.UUID

/** Run with a virtual rear camera and foreground emulator location updates. */
@RunWith(AndroidJUnit4::class)
class CameraTest {
    private fun shutter(v: View): Button? {
        if (v is Button && v.text=="Take photo") return v
        if (v is ViewGroup) for (index in 0 until v.childCount) {
            shutter(v.getChildAt(index))?.let { return it }
        }
        return null
    }

    @Test fun liveVirtualCamera() {
        val harness=InstrumentationRegistry.getInstrumentation()
        val context=harness.targetContext
        for (permission in listOf(Manifest.permission.CAMERA,Manifest.permission.ACCESS_COARSE_LOCATION,
            Manifest.permission.ACCESS_FINE_LOCATION)) {
            harness.uiAutomation.grantRuntimePermission(context.packageName,permission)
        }
        val scope=JSONObject()
        for (field in listOf("user_id","project_id","work_package_id","requirement_id")) {
            scope.put(field,UUID.randomUUID().toString())
        }
        val policy=JSONObject().put("google",false).put("samples",3).put("age_ms",10000)
            .put("maximum_m",25).put("interval_ms",800).put("timeout_ms",60000)
        val ticket=JSONObject().put("policy",policy).put("session_id",UUID.randomUUID().toString())
            .put("max_bytes",10485760).put("challenge","a".repeat(43))
        val job=Job(scope,ticket,System.currentTimeMillis()+120000)
        FieldCameraActivity.current=job
        try {
            ActivityScenario.launchActivityForResult<FieldCameraActivity>(
                Intent(context,FieldCameraActivity::class.java)).use { scenario ->
                var clicked=false
                for (n in 0 until 70) {
                    if (scenario.state==androidx.lifecycle.Lifecycle.State.DESTROYED) break
                    scenario.onActivity { a ->
                        val button=shutter(a.window.decorView)
                        if (button?.isEnabled==true) { button.performClick(); clicked=true }
                    }
                    if (clicked) break
                    Thread.sleep(1000)
                }
                assertTrue("Fresh fixes and camera must enable shutter",clicked)
                assertEquals(Activity.RESULT_OK,scenario.result.resultCode)
                val draft=DraftStore.find(context,job.id)!!
                assertEquals(3,draft.envelope.getJSONObject("fix").getInt("samples"))
                assertEquals(CaptureProtocol.hex(draft.bytes),draft.envelope.getString("image_sha256"))
                assertTrue(draft.bytes.size>1000)
            }
        } finally {
            FieldCameraActivity.current=null
            DraftStore.discard(context,job.id)
        }
    }
}

package com.infrapulse.field

import android.os.SystemClock
import androidx.test.platform.app.InstrumentationRegistry
import androidx.test.ext.junit.runners.AndroidJUnit4
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.json.JSONObject
import java.util.UUID

@RunWith(AndroidJUnit4::class)
class DraftTest {
    @Test fun accountIsolationAndCorruptFileCleanup() {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val scope = JSONObject()
        val envelope = JSONObject()
        for (key in listOf("project_id", "work_package_id", "requirement_id")) {
            scope.put(key, UUID.randomUUID().toString())
            envelope.put(key, scope.getString(key))
        }
        val id = UUID.randomUUID().toString()
        val bytes = "draft isolation test".toByteArray()
        val owner = UUID.randomUUID().toString()
        scope.put("user_id", owner)
        envelope.put("capture_id", id).put("image_sha256", CaptureProtocol.hex(bytes))
        val meta = JSONObject().put("user_id", owner).put("envelope", envelope)
            .put("created", SystemClock.elapsedRealtime()).put("until", SystemClock.elapsedRealtime()+120000)
            .put("deadline", System.currentTimeMillis()+120000).put("google", false)
        val file = java.io.File(context.noBackupFilesDir, "pending/$id")
        try {
            DraftStore.save(context, Pending(meta, bytes))
            assertEquals(id, DraftStore.find(context, scope=scope)?.id)
            scope.put("user_id", UUID.randomUUID().toString())
            assertNull(DraftStore.find(context, scope=scope))
            assertTrue(file.exists())
            file.writeBytes(byteArrayOf(1, 2, 3))
            assertNull(DraftStore.find(context, id))
            assertFalse(file.exists())
        } finally {
            DraftStore.discard(context, id)
        }
    }

    @Test fun encryptedResumeOneReadAndDiscard() {
        val context=InstrumentationRegistry.getInstrumentation().targetContext
        val id=UUID.randomUUID().toString()
        val bytes="synthetic bytes".toByteArray()
        val meta=JSONObject().put("envelope",JSONObject().put("capture_id",id)
            .put("image_sha256",CaptureProtocol.hex(bytes)))
            .put("created",SystemClock.elapsedRealtime()).put("until",SystemClock.elapsedRealtime()+30000)
            .put("deadline",System.currentTimeMillis()+30000).put("google",false)
        try {
            DraftStore.save(context,Pending(meta,bytes))
            val restored=DraftStore.find(context,id)!!
            assertArrayEquals(bytes,restored.bytes)
            val handle=DraftStore.expose(restored).getString("handle")!!
            assertArrayEquals(bytes,DraftStore.consume(handle).data.readBytes())
            assertEquals(404,DraftStore.consume(handle).statusCode)
        } finally { DraftStore.discard(context,id) }
        assertNull(DraftStore.find(context,id))
    }
}

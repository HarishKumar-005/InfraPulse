package com.infrapulse.field

import android.Manifest
import android.app.Activity
import android.content.Intent
import android.content.pm.PackageManager
import android.hardware.Sensor
import android.hardware.SensorManager
import android.os.Handler
import android.os.Looper
import androidx.activity.result.ActivityResult
import com.getcapacitor.*
import com.getcapacitor.annotation.*
import com.google.android.play.core.integrity.IntegrityManagerFactory
import com.google.android.play.core.integrity.StandardIntegrityManager.*
import org.json.JSONObject
import java.time.Instant
import java.util.concurrent.TimeUnit
import com.google.android.gms.tasks.Tasks

@CapacitorPlugin(name="FieldCapture", permissions=[
    Permission(alias="camera",strings=[Manifest.permission.CAMERA]),
    Permission(alias="location",strings=[Manifest.permission.ACCESS_FINE_LOCATION,Manifest.permission.ACCESS_COARSE_LOCATION])
])
class FieldCapturePlugin : Plugin() {
    private val main = Handler(Looper.getMainLooper())
    private val manager by lazy { IntegrityManagerFactory.createStandard(context.applicationContext) }
    @Volatile private var provider: StandardIntegrityTokenProvider? = null

    override fun load() {
        DraftStore.worker.execute {
            context.cacheDir.listFiles()?.filter { it.name.startsWith("field-") && it.extension=="jpg" }
                ?.forEach { if (FieldCameraActivity.current == null) it.delete() }
            DraftStore.find(context)
        }
    }

    @PluginMethod fun capabilities(call: PluginCall) {
        call.resolve(JSObject().apply {
            put("camera",context.packageManager.hasSystemFeature(PackageManager.FEATURE_CAMERA))
            put("rotation",context.getSystemService(SensorManager::class.java).getDefaultSensor(Sensor.TYPE_ROTATION_VECTOR)!=null)
            put("google",BuildConfig.INTEGRITY_PROJECT_NUMBER>0)
        })
    }

    private fun scope(s: JSONObject): JSONObject {
        val result=JSONObject()
        for (k in listOf("project_id","work_package_id","requirement_id","user_id"))
            result.put(k,CaptureProtocol.uuid(s.getString(k)))
        return result
    }

    @PluginMethod fun capture(call: PluginCall) {
        if (FieldCameraActivity.current!=null) return call.reject("Camera busy.","BUSY")
        try {
            val t: JSONObject=call.getObject("ticket") ?: error("ticket")
            val p=t.getJSONObject("policy")
            val expiry=Instant.parse(t.getString("expires_at")).toEpochMilli()
            require(expiry-System.currentTimeMillis() in 1..910000)
            require(t.getString("challenge").matches(Regex("[A-Za-z0-9_-]{43}")))
            CaptureProtocol.uuid(t.getString("session_id"))
            require(t.getLong("max_bytes") in 1..10485760)
            require(p.getInt("samples") in 1..8 && p.getLong("timeout_ms") in 3000..60000)
            require(p.getInt("interval_ms") in 200..3000 && p.getInt("age_ms") in 1000..60000)
            require(p.getInt("maximum_m") in 1..100)
            if (p.getBoolean("google")) prepare()
            FieldCameraActivity.current=Job(scope(call.getObject("scope")!!),t,expiry)
            requestPermissionForAliases(arrayOf("camera","location"),call,"permissionsReady")
        } catch (_: Exception) {
            FieldCameraActivity.current=null
            call.reject("Check your clock and start a new session.","INVALID_SESSION")
        }
    }

    @PermissionCallback private fun permissionsReady(call: PluginCall) {
        val cameraGranted = context.checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED
        val locationGranted = context.checkSelfPermission(Manifest.permission.ACCESS_COARSE_LOCATION) == PackageManager.PERMISSION_GRANTED
        if (!cameraGranted || !locationGranted) {
            FieldCameraActivity.current = null
            val act = activity
            val cameraBlocked = !cameraGranted && act != null &&
                !androidx.core.app.ActivityCompat.shouldShowRequestPermissionRationale(act, Manifest.permission.CAMERA)
            val locationBlocked = !locationGranted && act != null &&
                !androidx.core.app.ActivityCompat.shouldShowRequestPermissionRationale(act, Manifest.permission.ACCESS_COARSE_LOCATION)
            val message = when {
                !cameraGranted && !locationGranted ->
                    if (cameraBlocked || locationBlocked)
                        "Camera and location permissions are blocked. Open Android Settings > Apps > InfraPulse > Permissions to allow Camera and precise Location."
                    else
                        "Camera and precise location permissions are required for on-site capture. Tap Start capture session to allow both."
                !cameraGranted ->
                    if (cameraBlocked)
                        "Camera permission is blocked. Open Android Settings > Apps > InfraPulse > Permissions to allow Camera."
                    else
                        "Camera permission is required for on-site capture. Tap Start capture session to allow Camera access."
                else ->
                    if (locationBlocked)
                        "Location permission is blocked. Open Android Settings > Apps > InfraPulse > Permissions to allow precise Location."
                    else
                        "Precise location permission is required for geofenced capture. Tap Start capture session to allow Location access."
            }
            return call.reject(message, "PERMISSION_DENIED")
        }
        if (FieldCameraActivity.current==null) return call.reject("Capture cancelled.","CANCELLED")
        startActivityForResult(call,Intent(context,FieldCameraActivity::class.java),"finished")
    }

    @ActivityCallback private fun finished(call: PluginCall?,result: ActivityResult) {
        FieldCameraActivity.current=null
        if (call==null) return
        val id=result.data?.getStringExtra("id")
        if (result.resultCode!=Activity.RESULT_OK || id==null) {
            return call.reject(result.data?.getStringExtra("reason") ?: "Camera cancelled.","CANCELLED")
        }
        work(call) {
            val pending=DraftStore.find(context,id) ?: error("expired")
            main.postDelayed({ DraftStore.worker.execute { DraftStore.find(context) } },
                (pending.metadata.getLong("deadline")-System.currentTimeMillis()).coerceAtLeast(0)+1)
            DraftStore.expose(pending)
        }
    }

    @PluginMethod fun cancel(call: PluginCall) {
        FieldCameraActivity.current?.apply { cancelled=true; abort?.invoke() }
        FieldCameraActivity.current=null
        call.resolve()
    }

    @PluginMethod fun restore(call: PluginCall) = work(call) {
        val pending=DraftStore.find(context,scope=scope(call.data))
        if (pending==null) JSObject().apply { put("empty",true) } else DraftStore.expose(pending)
    }

    @PluginMethod fun discard(call: PluginCall) = work(call) {
        DraftStore.discard(context,call.getString("id")!!)
        JSObject()
    }

    private fun work(call: PluginCall, block: () -> JSObject) {
        DraftStore.worker.execute {
            try { call.resolve(block()) }
            catch (_: Exception) { call.reject("Pending photo unavailable. Recapture.","DRAFT_UNAVAILABLE") }
        }
    }

    private fun warmup() = manager.prepareIntegrityToken(PrepareIntegrityTokenRequest.builder()
        .setCloudProjectNumber(BuildConfig.INTEGRITY_PROJECT_NUMBER).build())

    private fun prepare() {
        if (BuildConfig.INTEGRITY_PROJECT_NUMBER>0 && provider==null)
            runCatching { warmup().addOnSuccessListener { provider=it } }
    }

    @PluginMethod fun attest(call: PluginCall) = work(call) {
        val id=CaptureProtocol.uuid(call.getString("id")!!)
        val pending=DraftStore.find(context,id) ?: error("expired")
        val response=JSObject()
        response.put("status","NOT_CONFIGURED")
        if (pending.metadata.getBoolean("google") && BuildConfig.INTEGRITY_PROJECT_NUMBER>0) {
            val request=StandardIntegrityTokenRequest.builder()
                .setRequestHash(CaptureProtocol.digest(pending.envelope)).build()
            try {
                val source=provider ?: Tasks.await(warmup(),12,TimeUnit.SECONDS).also { provider=it }
                val token=Tasks.await(source.request(request),12,TimeUnit.SECONDS).token()
                require(token.isNotBlank() && token.length<=32768)
                response.put("status","RECEIVED")
                response.put("token",token)
            } catch (_: Exception) {
                provider=null
                response.put("status","UNAVAILABLE")
            }
        }
        response
    }
}

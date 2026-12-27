package com.infrapulse.field

import android.Manifest
import android.annotation.SuppressLint
import android.content.Intent
import android.content.pm.PackageManager.PERMISSION_GRANTED
import android.graphics.Color
import android.hardware.*
import android.location.Location
import android.location.LocationManager
import android.os.*
import android.view.Gravity
import android.view.WindowManager
import android.widget.*
import androidx.appcompat.app.AppCompatActivity
import androidx.camera.core.*
import androidx.camera.core.resolutionselector.ResolutionSelector
import androidx.camera.core.resolutionselector.ResolutionStrategy
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.view.PreviewView
import androidx.core.content.ContextCompat
import androidx.core.location.LocationManagerCompat
import com.google.android.gms.location.*
import com.google.android.gms.tasks.CancellationTokenSource
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.util.UUID
import kotlin.math.ceil
import kotlin.math.roundToInt

internal data class Job(val scope: JSONObject,val ticket: JSONObject,val deadline: Long) {
    val policy = ticket.getJSONObject("policy")
    val id = UUID.randomUUID().toString()
    @Volatile var cancelled = false
    @Volatile var abort: (() -> Unit)? = null
}

class FieldCameraActivity : AppCompatActivity(), SensorEventListener {
    companion object { @Volatile internal var current: Job? = null }
    private lateinit var job: Job
    private lateinit var message: TextView
    private lateinit var shutter: Button
    private lateinit var view: PreviewView
    private lateinit var sensors: SensorManager
    private var photo: ImageCapture? = null
    private val handler = Handler(Looper.getMainLooper())
    private val cancellation = CancellationTokenSource()
    private var latest: Location? = null
    private var count = 0
    private var mock = false
    private var orientation: JSONObject? = null
    private var active = true
    private var shooting = false
    private var precise = false
    private val timeout = Runnable { fail("Location timed out. Move outdoors and retry.") }
    private fun elapsed() = SystemClock.elapsedRealtime()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        job = current ?: return finish()
        if (job.cancelled || savedInstanceState!=null) return finish()
        job.abort = { runOnUiThread { fail("Capture cancelled.") } }
        window.addFlags(WindowManager.LayoutParams.FLAG_SECURE)
        sensors = getSystemService(SensorManager::class.java)
        view = PreviewView(this)
        message = TextView(this).apply {
            text = "Waiting for fresh location…"
            textSize = 16f
            setTextColor(Color.WHITE)
            gravity = Gravity.CENTER
            setPadding(24,24,24,24)
            accessibilityLiveRegion = android.view.View.ACCESSIBILITY_LIVE_REGION_POLITE
        }
        shutter = Button(this).apply {
            text = "Take photo"
            isEnabled = false
            setOnClickListener { take() }
        }
        setContentView(LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(Color.rgb(23,47,61))
            setPadding(24,84,24,96)
            addView(message)
            addView(view,LinearLayout.LayoutParams(-1,0,1f))
            addView(shutter)
            addView(Button(context).apply { text = "Cancel"; setOnClickListener { fail("Capture cancelled.") } })
        })
        val precision=CaptureProtocol.precision(checkSelfPermission(Manifest.permission.ACCESS_FINE_LOCATION)==PERMISSION_GRANTED,
            checkSelfPermission(Manifest.permission.ACCESS_COARSE_LOCATION)==PERMISSION_GRANTED)
        precise=precision=="PRECISE"
        if (precision=="DENIED") return fail("Allow location access and retry.")
        if (!LocationManagerCompat.isLocationEnabled(getSystemService(LocationManager::class.java)))
            return fail("Turn on location services and retry.")
        handler.postDelayed({ fail("Session expired. Take a new photo.") }, (job.deadline-System.currentTimeMillis()).coerceAtLeast(0))
        val provider=ProcessCameraProvider.getInstance(this)
        provider.addListener({
            if (!active) return@addListener
            try {
                val preview=Preview.Builder().build().apply { setSurfaceProvider(view.surfaceProvider) }
                val selector=ResolutionSelector.Builder().setResolutionStrategy(ResolutionStrategy(
                    android.util.Size(1920,1080),ResolutionStrategy.FALLBACK_RULE_CLOSEST_LOWER_THEN_HIGHER)).build()
                val capture=ImageCapture.Builder().setResolutionSelector(selector).build()
                provider.get().bindToLifecycle(this,CameraSelector.DEFAULT_BACK_CAMERA,preview,capture)
                photo=capture
                shutter.isEnabled=latest!=null
            } catch (_: Exception) { fail("Camera unavailable. Check camera permission.") }
        },ContextCompat.getMainExecutor(this))
        collect()
    }

    private fun collect() {
        count=0
        latest=null
        shutter.isEnabled=false
        handler.removeCallbacks(timeout)
        handler.postDelayed(timeout,job.policy.getLong("timeout_ms"))
        sample()
    }

    @SuppressLint("MissingPermission")
    private fun sample() {
        if (!active || shooting) return
        val request=CurrentLocationRequest.Builder().setMaxUpdateAgeMillis(0)
            .setDurationMillis(job.policy.getLong("timeout_ms"))
            .setPriority(Priority.PRIORITY_HIGH_ACCURACY).build()
        try {
            LocationServices.getFusedLocationProviderClient(this)
                .getCurrentLocation(request,cancellation.token)
                .addOnSuccessListener { fix ->
                    if (!active || shooting) return@addOnSuccessListener
                    if (fix==null || !fix.hasAccuracy() || !fix.accuracy.isFinite() || fix.accuracy<=0)
                        return@addOnSuccessListener fail("No usable location. Check GPS and retry outdoors.")
                    if (Build.VERSION.SDK_INT>=31 && fix.isMock) mock=true
                    if (fix.elapsedRealtimeNanos > (latest?.elapsedRealtimeNanos ?: 0L) &&
                        CaptureProtocol.fresh(elapsed()-fix.elapsedRealtimeNanos/1000000,job.policy.getInt("age_ms"))) {
                        latest=fix
                        count++
                    }
                    val needed=job.policy.getInt("samples")
                    val hint=when {
                        mock -> "Mock location signal"
                        !precise -> "Approximate only"
                        fix.accuracy>job.policy.getInt("maximum_m") -> "Location insufficient"
                        else -> "Precise permission"
                    }
                    message.text="$hint · ±${ceil(fix.accuracy).toInt()} m · $count/$needed"
                    if (count<needed) handler.postDelayed({ sample() },job.policy.getLong("interval_ms"))
                    else {
                        handler.removeCallbacks(timeout)
                        shutter.isEnabled=photo!=null
                    }
                }.addOnFailureListener { fail("Location provider unavailable. Check Google Play services.") }
        } catch (_: SecurityException) { fail("Allow location permission and retry.") }
    }

    private fun take() {
        if (shooting || !active) return
        val loc=latest ?: return
        if (!CaptureProtocol.fresh(elapsed()-loc.elapsedRealtimeNanos/1000000,job.policy.getInt("age_ms"))) {
            message.text="Refreshing stale location. Tap again when ready."
            return collect()
        }
        shooting=true
        shutter.isEnabled=false
        message.text="Capturing…"
        val sensor=sensors.getDefaultSensor(Sensor.TYPE_ROTATION_VECTOR)
        if (sensor!=null && sensors.registerListener(this,sensor,SensorManager.SENSOR_DELAY_GAME))
            handler.postDelayed({ expose(loc) },180)
        else expose(loc)
    }

    override fun onAccuracyChanged(sensor: Sensor?,accuracy: Int) = Unit
    override fun onSensorChanged(event: SensorEvent) {
        sensors.unregisterListener(this)
        if (event.values.size>=3 && event.values.all { it.isFinite() }) {
            orientation=JSONObject().put("source","ROTATION_VECTOR").put("time_ms",event.timestamp/1000000)
                .put("values", JSONArray(event.values.take(4).map { (it*10000).roundToInt() }))
        }
    }

    private fun expose(loc: Location) {
        if (!active) return
        sensors.unregisterListener(this)
        val capture=photo ?: return fail("Camera unavailable.")
        val start=System.currentTimeMillis()
        val mono=elapsed()
        val file=File(cacheDir,"field-${job.id}.jpg")
        capture.targetRotation=view.display.rotation
        capture.takePicture(ImageCapture.OutputFileOptions.Builder(file).build(),DraftStore.worker,
            object: ImageCapture.OnImageSavedCallback {
                override fun onError(exc: ImageCaptureException) {
                    file.delete()
                    runOnUiThread { fail("Camera write failed. Check free storage and retry.") }
                }
                override fun onImageSaved(output: ImageCapture.OutputFileResults) {
                    val end=System.currentTimeMillis()
                    val finishTime=elapsed()
                    try {
                        require(file.length() in 1..job.ticket.getLong("max_bytes") && !job.cancelled)
                        val bytes=file.readBytes()
                        file.delete()
                        val fix=JSONObject().put("lat_e7",(loc.latitude*1e7).roundToInt())
                            .put("lon_e7",(loc.longitude*1e7).roundToInt())
                            .put("accuracy_mm",ceil(loc.accuracy*1000.0).toInt())
                            .put("time_ms",loc.time).put("elapsed_ms",loc.elapsedRealtimeNanos/1000000)
                            .put("source","FUSED").put("precision",if (precise) "PRECISE" else "APPROXIMATE")
                            .put("samples",count).put("mock",CaptureProtocol.mock(Build.VERSION.SDK_INT,mock))
                        val envelope=JSONObject().put("v",1).put("capture_id",job.id)
                            .put("session_id",job.ticket.getString("session_id"))
                            .put("challenge",job.ticket.getString("challenge"))
                            .put("channel","NATIVE_ANDROID").put("image_sha256",CaptureProtocol.hex(bytes))
                            .put("start_ms",start).put("end_ms",end).put("start_elapsed_ms",mono)
                            .put("end_elapsed_ms",finishTime).put("orientation",orientation ?: JSONObject.NULL)
                            .put("fix",fix)
                        for (k in listOf("project_id","work_package_id","requirement_id")) envelope.put(k,job.scope.getString(k))
                        val meta=JSONObject().put("envelope",envelope).put("deadline",job.deadline)
                            .put("created",mono).put("until",mono+(job.deadline-start))
                            .put("google",job.policy.getBoolean("google")).put("user_id",job.scope.getString("user_id"))
                        DraftStore.save(applicationContext,Pending(meta,bytes))
                        runOnUiThread {
                            if (!active || job.cancelled) DraftStore.worker.execute { DraftStore.discard(applicationContext,job.id) }
                            else {
                                setResult(RESULT_OK,Intent().putExtra("id",job.id))
                                active=false
                                finish()
                            }
                        }
                    } catch (_: Exception) {
                        runOnUiThread { fail("Photo could not be secured. Check storage and session time.") }
                    } finally { file.delete() }
                }
            })
    }

    private fun fail(reason: String) {
        if (!active) return
        active=false
        job.cancelled=true
        setResult(RESULT_CANCELED,Intent().putExtra("reason",reason))
        finish()
    }

    override fun onStop() {
        if (::job.isInitialized && active) fail("Capture interrupted. Start again.")
        if (::job.isInitialized) job.abort=null
        cancellation.cancel()
        if (::sensors.isInitialized) sensors.unregisterListener(this)
        handler.removeCallbacksAndMessages(null)
        super.onStop()
    }
}

package com.infrapulse.field

import android.content.Context
import android.os.SystemClock
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.webkit.WebResourceResponse
import com.getcapacitor.JSObject
import org.json.JSONObject
import java.io.ByteArrayInputStream
import java.io.DataInputStream
import java.io.DataOutputStream
import java.io.File
import java.security.KeyStore
import java.time.Instant
import java.util.UUID
import java.util.concurrent.Executors
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

internal data class Pending(val metadata: JSONObject, val bytes: ByteArray) {
    val envelope get() = metadata.getJSONObject("envelope")
    val id get() = CaptureProtocol.uuid(envelope.getString("capture_id"))
    fun expired(): Boolean = System.currentTimeMillis() >= metadata.getLong("deadline") ||
        SystemClock.elapsedRealtime() !in metadata.getLong("created") until metadata.getLong("until")
}

/** All disk and Keystore work runs on the single worker. Only an opaque one-read handle crosses WebView. */
internal object DraftStore {
    val worker = Executors.newSingleThreadExecutor()
    private const val ALIAS = "field.pending.v1"
    private const val LIMIT = 10485760
    private var preview: Pair<String,Pending>? = null
    private fun directory(c: Context) = File(c.noBackupFilesDir,"pending").apply { mkdirs() }
    private fun key(): SecretKey {
        val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (store.getKey(ALIAS,null) as? SecretKey)?.let { return it }
        return KeyGenerator.getInstance("AES","AndroidKeyStore").run {
            init(KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).setKeySize(256).build())
            generateKey()
        }
    }

    fun save(c: Context, pending: Pending) {
        require(!pending.expired() && pending.bytes.size in 1..LIMIT)
        val dir = directory(c)
        val file = File(dir,pending.id)
        val tmp = File(dir,pending.id + ".part")
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.ENCRYPT_MODE,key())
        val meta = pending.metadata.toString().toByteArray()
        cipher.updateAAD((pending.id + ":" + meta.size).toByteArray())
        try {
            DataOutputStream(tmp.outputStream()).use {
                it.write(cipher.iv)
                it.writeInt(meta.size)
                it.write(cipher.update(meta) ?: byteArrayOf())
                it.write(cipher.doFinal(pending.bytes))
            }
            check(tmp.renameTo(file))
        } finally { tmp.delete() }
    }

    private fun read(file: File): Pending {
        require(file.length() in 32L..(LIMIT+32768L))
        return DataInputStream(file.inputStream()).use { input ->
            val iv = ByteArray(12).also { input.readFully(it) }
            val size = input.readInt()
            require(size in 1..16384)
            val cipher = Cipher.getInstance("AES/GCM/NoPadding")
            cipher.init(Cipher.DECRYPT_MODE,key(),GCMParameterSpec(128,iv))
            cipher.updateAAD((file.name + ":" + size).toByteArray())
            val raw = cipher.doFinal(input.readBytes())
            val p = Pending(JSONObject(String(raw,0,size,Charsets.UTF_8)),raw.copyOfRange(size,raw.size))
            require(p.id == file.name && CaptureProtocol.hex(p.bytes)==p.envelope.getString("image_sha256"))
            p
        }
    }

    fun find(c: Context, id: String? = null, scope: JSONObject? = null): Pending? {
        var found: Pending? = null
        directory(c).listFiles()?.forEach { file ->
            val p = runCatching { read(file) }.getOrNull()
            when {
                p == null || p.expired() -> file.delete()
                id == p.id || (scope != null && matches(scope,p)) -> found = p
            }
        }
        return found
    }

    private fun matches(s: JSONObject, p: Pending) =
        p.metadata.getString("user_id")==s.getString("user_id") &&
        listOf("project_id","work_package_id","requirement_id").all { p.envelope.getString(it)==s.getString(it) }

    @Synchronized fun discard(c: Context, id: String) {
        File(directory(c),CaptureProtocol.uuid(id)).delete()
        if (preview?.second?.id == id) preview = null
    }

    @Synchronized fun expose(p: Pending): JSObject {
        require(!p.expired())
        val handle = UUID.randomUUID().toString()
        preview = Pair(handle,p)
        return JSObject().apply {
            put("handle",handle)
            put("envelope",p.envelope)
            put("google",p.metadata.getBoolean("google"))
            put("expires_at",Instant.ofEpochMilli(p.metadata.getLong("deadline")).toString())
        }
    }

    @JvmStatic @Synchronized fun consume(handle: String): WebResourceResponse {
        val entry = preview
        if (entry==null || entry.first!=handle || entry.second.expired())
            return WebResourceResponse("text/plain","UTF-8",404,"Expired",emptyMap(),null)
        preview = null
        return WebResourceResponse("image/jpeg",null,200,"OK",mapOf("Cache-Control" to "no-store"),
            ByteArrayInputStream(entry.second.bytes))
    }
}

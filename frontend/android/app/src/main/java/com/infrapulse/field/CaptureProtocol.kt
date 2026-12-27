package com.infrapulse.field

import org.json.JSONArray
import org.json.JSONObject
import java.security.MessageDigest
import java.util.Base64
import java.util.UUID

/** V1 only permits ASCII strings, integral numbers, booleans, arrays, objects and null. */
internal object CaptureProtocol {
    fun uuid(value: String): String = value.also { require(UUID.fromString(it).toString() == it) }

    fun canonical(value: Any): String = when (value) {
        is JSONObject -> value.keys().asSequence().sorted().joinToString(",", "{", "}") {
            canonical(it) + ":" + canonical(value.get(it))
        }
        is JSONArray -> (0 until value.length()).joinToString(",", "[", "]") { canonical(value.get(it)) }
        is String -> {
            require(value.matches(Regex("[A-Za-z0-9_-]+")))
            "\"" + value + "\""
        }
        is Int, is Long, is Boolean -> value.toString()
        else -> { require(value === JSONObject.NULL); "null" }
    }

    fun sha(bytes: ByteArray): ByteArray = MessageDigest.getInstance("SHA-256").digest(bytes)
    fun hex(bytes: ByteArray) = sha(bytes).joinToString("") { "%02x".format(it) }
    fun digest(envelope: JSONObject): String = Base64.getUrlEncoder().withoutPadding()
        .encodeToString(sha(canonical(envelope).toByteArray(Charsets.UTF_8)))

    fun fresh(age: Long, maximum: Int) = age in 0..maximum.toLong()
    fun precision(fine: Boolean, coarse: Boolean) = when {
        fine -> "PRECISE"
        coarse -> "APPROXIMATE"
        else -> "DENIED"
    }
    fun mock(api: Int, signal: Boolean): Any = if (api >= 31) signal else JSONObject.NULL
}

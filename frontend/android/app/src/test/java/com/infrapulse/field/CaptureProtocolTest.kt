package com.infrapulse.field

import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test

class CaptureProtocolTest {
    @Test fun permissionAndMockAvailability() {
        assertEquals("DENIED",CaptureProtocol.precision(false,false))
        assertEquals("APPROXIMATE",CaptureProtocol.precision(false,true))
        assertEquals("PRECISE",CaptureProtocol.precision(true,true))
        assertSame(JSONObject.NULL,CaptureProtocol.mock(30,false))
        assertEquals(true,CaptureProtocol.mock(31,true))
    }

    @Test fun ageBoundaries() {
        assertFalse(CaptureProtocol.fresh(-1,10000))
        assertTrue(CaptureProtocol.fresh(10000,10000))
        assertFalse(CaptureProtocol.fresh(10001,10000))
    }

    @Test fun hashesBytesAndSortsNestedObjects() {
        assertEquals("ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
            CaptureProtocol.hex("abc".toByteArray()))
        val source=JSONObject("""{"v":1,"fix":{"mock":null,"lat_e7":-1},"a":[true,3]}""")
        assertEquals("""{"a":[true,3],"fix":{"lat_e7":-1,"mock":null},"v":1}""",
            CaptureProtocol.canonical(source))
        assertEquals(43,CaptureProtocol.digest(source).length)
        // Independent vector from Python json.dumps(sort_keys=True, separators=(",", ":")).
        assertEquals("OSeJ32fVmzVA5cawOkWH65A2_95LWnzMN24w3EEWJLw",CaptureProtocol.digest(source))
        assertNotEquals(CaptureProtocol.digest(source),CaptureProtocol.digest(source.put("v",2)))
    }

    @Test(expected=IllegalArgumentException::class)
    fun rejectsPath() { CaptureProtocol.uuid("../evidence") }
}

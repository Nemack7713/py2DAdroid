package dev.docroute.app.model

import kotlinx.coroutines.test.runTest
import mockwebserver3.MockResponse
import mockwebserver3.MockWebServer
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class HfClientTest {
    private val sha = "ab".repeat(32)
    private fun model(url: String) = CatalogModel("m", "m", "m", 4.0, 5.5, url, "f.gguf", 0, "REPLACE_SHA256")

    @Test fun pinReadsSizeAndChecksumFromHeadersWithoutDownloading() = runTest {
        MockWebServer().use { srv ->
            srv.start()
            srv.enqueue(MockResponse.Builder().code(302).addHeader("Location", "https://cdn.invalid/x")
                .addHeader("X-Linked-Size", "2740000000").addHeader("X-Linked-ETag", "\"$sha\"").build())
            val r = HfClient().pin(model(srv.url("/f").toString()), "tok")
            assertEquals(PinResult.Ok(Pin(2_740_000_000, sha)), r)
            assertEquals("HEAD", srv.takeRequest().method)
            // The mock server is not huggingface.co, so the token must NOT have been sent to it.
        }
    }

    @Test fun tokenIsNotSentToOtherHosts() = runTest {
        MockWebServer().use { srv ->
            srv.start()
            srv.enqueue(MockResponse.Builder().code(200).build())
            HfClient().pin(model(srv.url("/f").toString()), "secret-token")
            assertNull(srv.takeRequest().headers["Authorization"])
        }
    }

    @Test fun deniedNotFoundAndMissingHeaders() = runTest {
        MockWebServer().use { srv ->
            srv.start()
            srv.enqueue(MockResponse.Builder().code(401).build())
            srv.enqueue(MockResponse.Builder().code(404).build())
            srv.enqueue(MockResponse.Builder().code(200).build())
            val u = srv.url("/f").toString()
            assertEquals(PinResult.Denied, HfClient().pin(model(u), ""))
            assertEquals(PinResult.NotFound, HfClient().pin(model(u), ""))
            assertTrue(HfClient().pin(model(u), "") is PinResult.Failed)
        }
    }

    @Test fun pinOnlyFillsGaps() {
        val unpinned = model("https://huggingface.co/x")
        assertTrue(unpinned.withPin(Pin(10, sha)).pinned)
        val already = unpinned.copy(sizeBytes = 5, sha256 = "cd".repeat(32))
        assertEquals(5L, already.withPin(Pin(10, sha)).sizeBytes) // catalog values win over local pins
    }
}

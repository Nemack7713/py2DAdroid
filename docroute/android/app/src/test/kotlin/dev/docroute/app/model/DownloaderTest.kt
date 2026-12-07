package dev.docroute.app.model

import kotlinx.coroutines.test.runTest
import okhttp3.OkHttpClient
import mockwebserver3.MockResponse
import mockwebserver3.MockWebServer
import okio.Buffer
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File
import java.security.MessageDigest

class DownloaderTest {
    @get:Rule val tmp = TemporaryFolder()
    private val data = ByteArray(10_000) { (it % 251).toByte() }
    private val sha = MessageDigest.getInstance("SHA-256").digest(data).joinToString("") { "%02x".format(it) }
    private val dl = Downloader(OkHttpClient())

    @Test fun resumesFromPartWithRange() = runTest {
        MockWebServer().use { srv ->
            srv.start()
            srv.enqueue(MockResponse.Builder().code(206).body(Buffer().write(data, 4000, 6000)).build())
            val dest = File(tmp.root, "m.gguf")
            File(tmp.root, "m.gguf.part").writeBytes(data.copyOfRange(0, 4000))
            val r = dl.download(srv.url("/m").toString(), dest, data.size.toLong(), sha)
            assertTrue(r is DownloadResult.Done)
            assertEquals("bytes=4000-", srv.takeRequest().headers["Range"])
            assertTrue(dest.readBytes().contentEquals(data))
        }
    }

    @Test fun badChecksumDiscardsPartAndIsNotRetryable() = runTest {
        MockWebServer().use { srv ->
            srv.start()
            srv.enqueue(MockResponse.Builder().code(200).body(Buffer().write(ByteArray(10_000) { 7 })).build())
            val dest = File(tmp.root, "m.gguf")
            val r = dl.download(srv.url("/m").toString(), dest, data.size.toLong(), sha)
            assertTrue(r is DownloadResult.Failed && !r.retryable)
            assertFalse(dest.exists()); assertFalse(File(tmp.root, "m.gguf.part").exists())
        }
    }

    @Test fun serverIgnoringRangeRestartsCleanly() = runTest {
        MockWebServer().use { srv ->
            srv.start()
            srv.enqueue(MockResponse.Builder().code(200).body(Buffer().write(data)).build())
            File(tmp.root, "m.gguf.part").writeBytes(data.copyOfRange(0, 3000))
            val r = dl.download(srv.url("/m").toString(), File(tmp.root, "m.gguf"), data.size.toLong(), sha)
            assertTrue(r is DownloadResult.Done)
        }
    }

    @Test fun serverErrorIsRetryable_notFoundIsNot() = runTest {
        MockWebServer().use { srv ->
            srv.start()
            srv.enqueue(MockResponse.Builder().code(503).build()); srv.enqueue(MockResponse.Builder().code(404).build())
            val a = dl.download(srv.url("/a").toString(), File(tmp.root, "a"), 10, sha)
            val b = dl.download(srv.url("/b").toString(), File(tmp.root, "b"), 10, sha)
            assertTrue((a as DownloadResult.Failed).retryable); assertFalse((b as DownloadResult.Failed).retryable)
        }
    }
}

package dev.docroute.app.model

import android.app.ActivityManager
import android.content.Context
import android.os.StatFs
import android.system.Os
import android.system.OsConstants

data class DeviceInfo(val ramGb: Double, val freeBytes: Long, val pageSizeBytes: Long, val abi: String)

object DeviceProbe {
    fun read(context: Context): DeviceInfo {
        val mi = ActivityManager.MemoryInfo()
        (context.getSystemService(Context.ACTIVITY_SERVICE) as ActivityManager).getMemoryInfo(mi)
        return DeviceInfo(
            ramGb = mi.totalMem / 1e9,   // decimal GB, same unit as the catalog arithmetic
            freeBytes = StatFs(context.filesDir.path).availableBytes,
            pageSizeBytes = Os.sysconf(OsConstants._SC_PAGE_SIZE),
            abi = android.os.Build.SUPPORTED_ABIS.firstOrNull() ?: "?",
        )
    }
}

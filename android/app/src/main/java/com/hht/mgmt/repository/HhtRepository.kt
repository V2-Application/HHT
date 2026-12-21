package com.hht.mgmt.repository

import android.content.Context
import com.google.gson.Gson
import com.hht.mgmt.api.RetrofitClient
import com.hht.mgmt.db.HhtDatabase
import com.hht.mgmt.model.*
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

sealed class Result<out T> {
    data class Success<T>(val data: T) : Result<T>()
    data class Error(val message: String, val code: Int = 0) : Result<Nothing>()
    object Loading : Result<Nothing>()
}

class HhtRepository(private val context: Context) {

    private val api   = RetrofitClient.getInstance(context)
    private val db    = HhtDatabase.getInstance(context)
    private val queue = db.offlineQueueDao()
    private val gson  = Gson()

    // ── Auth ─────────────────────────────────────────────────────────────
    suspend fun login(username: String, password: String): Result<LoginData> =
        safeCall { api.login(LoginRequest(username, password)) }

    // ── Sections ─────────────────────────────────────────────────────────
    suspend fun getSections(): Result<List<Section>> =
        safeCall { api.getSections() }

    // ── Employees ────────────────────────────────────────────────────────
    suspend fun getEmployees(sectionId: String? = null): Result<List<Employee>> =
        safeCall { api.getEmployees(sectionId) }

    // ── Devices ──────────────────────────────────────────────────────────
    suspend fun getAvailableDevices(sectionId: String? = null): Result<List<Device>> =
        safeCall { api.getDevices("AVAILABLE", sectionId) }

    suspend fun scanDevice(barcode: String): Result<Device> =
        safeCall { api.scanDevice(barcode) }

    suspend fun lookupDevice(deviceNo: String): Result<Device> =
        safeCall { api.lookupDevice(deviceNo) }

    // ── Allocations ───────────────────────────────────────────────────────
    suspend fun createAllocation(req: AllocationRequest): Result<AllocationResult> =
        safeCall { api.createAllocation(req) }

    suspend fun getAllocations(date: String? = null): Result<List<Allocation>> =
        safeCall { api.getAllocations(date) }

    suspend fun getAllocationDevices(allocationId: String): Result<List<Device>> =
        safeCall { api.getAllocationDevices(allocationId) }

    // ── Issue HHT ────────────────────────────────────────────────────────
    suspend fun issueHht(req: IssueRequest): Result<IssueResult> {
        return try {
            safeCall { api.issueHht(req) }
        } catch (e: Exception) {
            // offline: queue for later sync
            queue.insert(OfflineOp(type = "ISSUE", payload = gson.toJson(req)))
            Result.Success(
                IssueResult(
                    docNo = "OFFLINE-QUEUED", transactionId = "OFFLINE",
                    deviceNo = "", employeeName = "", empCode = "",
                    issueTime = System.currentTimeMillis().toString(), shift = req.shift
                )
            )
        }
    }

    // ── Return HHT ───────────────────────────────────────────────────────
    suspend fun returnHht(req: ReturnRequest): Result<ReturnResult> {
        return try {
            safeCall { api.returnHht(req) }
        } catch (e: Exception) {
            queue.insert(OfflineOp(type = "RETURN", payload = gson.toJson(req)))
            Result.Error("Queued for sync when online")
        }
    }

    // ── TL Returns ───────────────────────────────────────────────────────
    suspend fun tlReturn(req: TlReturnRequest): Result<TlReturnResult> =
        safeCall { api.tlReturn(req) }

    suspend fun tlReturnOverview(date: String? = null, shift: String? = null): Result<List<TlReturnOverview>> =
        safeCall { api.tlReturnOverview(date, shift) }

    // ── Transactions ─────────────────────────────────────────────────────
    suspend fun getTransactions(
        date: String? = null, sectionId: String? = null, status: String? = null
    ): Result<List<Transaction>> =
        safeCall { api.getTransactions(date, sectionId, status) }

    // ── Dashboards ───────────────────────────────────────────────────────
    suspend fun infraDashboard(date: String? = null): Result<InfraDashboard> =
        safeCall { api.infraDashboard(date) }

    suspend fun tlDashboard(date: String? = null): Result<TlDashboard> =
        safeCall { api.tlDashboard(date) }

    // ── Alerts ───────────────────────────────────────────────────────────
    suspend fun getAlerts(type: String? = null, resolved: Int = 0): Result<List<Alert>> =
        safeCall { api.getAlerts(type, resolved) }

    suspend fun alertSummary(): Result<AlertSummary> =
        safeCall { api.alertSummary() }

    suspend fun resolveAlert(alertId: String): Result<Unit> =
        safeCall { api.resolveAlert(alertId) }

    suspend fun generateAlerts(): Result<Map<String, Int>> =
        safeCall { api.generateAlerts() }

    // ── Offline Sync ─────────────────────────────────────────────────────
    suspend fun syncOfflineQueue(): Int {
        val pending = queue.getPendingSync()
        var synced  = 0
        for (op in pending) {
            try {
                val ok = when (op.type) {
                    "ISSUE"  -> { val r = gson.fromJson(op.payload, IssueRequest::class.java);  api.issueHht(r).isSuccessful }
                    "RETURN" -> { val r = gson.fromJson(op.payload, ReturnRequest::class.java); api.returnHht(r).isSuccessful }
                    "TL_RETURN" -> { val r = gson.fromJson(op.payload, TlReturnRequest::class.java); api.tlReturn(r).isSuccessful }
                    else -> false
                }
                if (ok) { queue.markSynced(op.id); synced++ }
            } catch (_: Exception) { }
        }
        return synced
    }

    fun getPendingCount() = queue.pendingCount()

    // ── Helper ───────────────────────────────────────────────────────────
    private suspend fun <T> safeCall(
        call: suspend () -> retrofit2.Response<ApiResponse<T>>
    ): Result<T> = withContext(Dispatchers.IO) {
        try {
            val response = call()
            if (response.isSuccessful) {
                val body = response.body()
                if (body?.success == true && body.data != null)
                    Result.Success(body.data)
                else
                    Result.Error(body?.message ?: "Unknown error", response.code())
            } else {
                Result.Error("Server error ${response.code()}", response.code())
            }
        } catch (e: java.net.ConnectException) {
            Result.Error("No connection to server")
        } catch (e: java.net.SocketTimeoutException) {
            Result.Error("Request timed out")
        } catch (e: Exception) {
            Result.Error(e.message ?: "Unexpected error")
        }
    }
}

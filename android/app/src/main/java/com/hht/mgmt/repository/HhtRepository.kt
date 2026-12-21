package com.hht.mgmt.repository

import android.content.Context
import com.google.gson.Gson
import com.google.gson.JsonParser
import com.hht.mgmt.api.RetrofitClient
import com.hht.mgmt.db.HhtDatabase
import com.hht.mgmt.model.*
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import retrofit2.Response
import java.io.IOException
import java.net.ConnectException
import java.net.SocketTimeoutException
import java.net.UnknownHostException

sealed class Result<out T> {
    data class Success<T>(val data: T) : Result<T>()
    data class Error(val message: String, val code: Int = 0) : Result<Nothing>()
    /** The server could not be reached; the operation was stored in the offline queue. */
    data class Queued(val message: String) : Result<Nothing>()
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
    // Network failure (server unreachable / timeout) → queued offline and Result.Queued.
    // Server answered with an error (e.g. "already issued") → Result.Error, nothing queued.
    suspend fun issueHht(req: IssueRequest): Result<IssueResult> =
        safeCall(onNetworkFailure = { queueOffline("ISSUE", req) }) { api.issueHht(req) }

    // ── Return HHT ───────────────────────────────────────────────────────
    suspend fun returnHht(req: ReturnRequest): Result<ReturnResult> =
        safeCall(onNetworkFailure = { queueOffline("RETURN", req) }) { api.returnHht(req) }

    private suspend fun queueOffline(type: String, payload: Any): Result.Queued {
        queue.insert(OfflineOp(type = type, payload = gson.toJson(payload)))
        return Result.Queued(OFFLINE_QUEUED_MESSAGE)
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
    /**
     * Replays queued ops in order. Returns the number synced.
     *  - 2xx + success=true        → marked synced
     *  - 2xx + success=false / 4xx → business rejection, marked failed (never retried)
     *  - 401                       → session expired; stop, retry after the next login
     *  - 5xx                       → left pending, retried next time
     *  - IOException (offline)     → stop, retried when connectivity returns
     */
    suspend fun syncOfflineQueue(): Int = syncMutex.withLock {
        withContext(Dispatchers.IO) {
            var synced = 0
            for (op in queue.getPendingSync()) {
                val response: Response<*> = try {
                    when (op.type) {
                        "ISSUE"     -> api.issueHht(gson.fromJson(op.payload, IssueRequest::class.java))
                        "RETURN"    -> api.returnHht(gson.fromJson(op.payload, ReturnRequest::class.java))
                        "TL_RETURN" -> api.tlReturn(gson.fromJson(op.payload, TlReturnRequest::class.java))
                        else -> {
                            queue.markFailed(op.id, "Unknown offline op type ${op.type}")
                            continue
                        }
                    }
                } catch (e: CancellationException) {
                    throw e
                } catch (e: IOException) {
                    break                       // still offline — keep everything pending
                } catch (e: Exception) {
                    // Corrupt payload / unparsable response: retrying will not help
                    queue.markFailed(op.id, e.message ?: e.javaClass.simpleName)
                    continue
                }

                val code = response.code()
                val body = response.body() as? ApiResponse<*>
                when {
                    response.isSuccessful && body?.success == true -> {
                        queue.markSynced(op.id); synced++
                    }
                    response.isSuccessful ->
                        queue.markFailed(op.id, body?.message ?: "Rejected by server")
                    code == 401 -> break        // token expired; sync again after re-login
                    code in 400..499 ->
                        queue.markFailed(op.id, errorMessage(response))
                    else -> { /* 5xx: transient, leave pending */ }
                }
            }
            synced
        }
    }

    fun getPendingCount() = queue.pendingCount()

    // ── Helper ───────────────────────────────────────────────────────────
    /**
     * Executes a Retrofit call and maps it to [Result].
     * Network failures (IOException: ConnectException, SocketTimeoutException,
     * UnknownHostException, …) go to [onNetworkFailure] (default: Result.Error), so callers can queue
     * the request offline; server errors always become [Result.Error] with the server message.
     */
    private suspend fun <T> safeCall(
        onNetworkFailure: suspend (IOException) -> Result<T> = { e -> Result.Error(networkMessage(e)) },
        call: suspend () -> Response<ApiResponse<T>>
    ): Result<T> = withContext(Dispatchers.IO) {
        try {
            val response = call()
            if (response.isSuccessful) {
                val body = response.body()
                if (body?.success == true && body.data != null)
                    Result.Success(body.data)
                else
                    Result.Error(body?.message ?: "Unknown error", response.code())
            } else if (response.code() == 401) {
                // RetrofitClient's interceptor has already cleared the session (non-login calls)
                Result.Error(errorMessage(response, "Session expired – please log in again"), 401)
            } else {
                Result.Error(errorMessage(response), response.code())
            }
        } catch (e: CancellationException) {
            throw e
        } catch (e: IOException) {
            onNetworkFailure(e)
        } catch (e: Exception) {
            Result.Error(e.message ?: "Unexpected error")
        }
    }

    private fun networkMessage(e: IOException): String = when (e) {
        is ConnectException       -> "No connection to server"
        is SocketTimeoutException -> "Request timed out"
        is UnknownHostException   -> "Server not reachable"
        else                      -> e.message ?: "Network error"
    }

    /** Reads {"success":false,"message":...} from an error body, falling back to a generic text. */
    private fun errorMessage(response: Response<*>, fallback: String? = null): String {
        val msg = try {
            response.errorBody()?.string()?.let { raw ->
                val obj = JsonParser.parseString(raw).asJsonObject
                val m = obj.get("message") ?: obj.get("msg")
                if (m != null && !m.isJsonNull) m.asString else null
            }
        } catch (ignored: Exception) { null }
        return msg?.takeIf { it.isNotBlank() } ?: fallback ?: "Server error ${response.code()}"
    }

    companion object {
        const val OFFLINE_QUEUED_MESSAGE = "Saved offline – will sync when connected"
        private val syncMutex = Mutex()
    }
}

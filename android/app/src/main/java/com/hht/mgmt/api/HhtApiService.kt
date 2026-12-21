package com.hht.mgmt.api

import com.hht.mgmt.model.*
import retrofit2.Response
import retrofit2.http.*

interface HhtApiService {

    // ── Auth ──────────────────────────────────────────────────────────────
    @POST("api/auth/login")
    suspend fun login(@Body req: LoginRequest): Response<ApiResponse<LoginData>>

    @GET("api/auth/me")
    suspend fun me(): Response<ApiResponse<User>>

    // ── Sections ──────────────────────────────────────────────────────────
    @GET("api/sections")
    suspend fun getSections(): Response<ApiResponse<List<Section>>>

    // ── Employees ─────────────────────────────────────────────────────────
    @GET("api/employees")
    suspend fun getEmployees(
        @Query("section_id") sectionId: String? = null
    ): Response<ApiResponse<List<Employee>>>

    // ── Devices ───────────────────────────────────────────────────────────
    @GET("api/devices")
    suspend fun getDevices(
        @Query("status")     status: String? = null,
        @Query("section_id") sectionId: String? = null
    ): Response<ApiResponse<List<Device>>>

    @GET("api/devices/scan/{barcode}")
    suspend fun scanDevice(@Path("barcode") barcode: String): Response<ApiResponse<Device>>

    @GET("api/devices/lookup/{device_no}")
    suspend fun lookupDevice(@Path("device_no") deviceNo: String): Response<ApiResponse<Device>>

    // ── Allocations ───────────────────────────────────────────────────────
    @POST("api/allocations")
    suspend fun createAllocation(@Body req: AllocationRequest): Response<ApiResponse<AllocationResult>>

    @GET("api/allocations")
    suspend fun getAllocations(
        @Query("date") date: String? = null
    ): Response<ApiResponse<List<Allocation>>>

    @GET("api/allocations/{id}/devices")
    suspend fun getAllocationDevices(
        @Path("id") allocationId: String
    ): Response<ApiResponse<List<Device>>>

    // ── Transactions ──────────────────────────────────────────────────────
    @POST("api/transactions/issue")
    suspend fun issueHht(@Body req: IssueRequest): Response<ApiResponse<IssueResult>>

    @POST("api/transactions/return")
    suspend fun returnHht(@Body req: ReturnRequest): Response<ApiResponse<ReturnResult>>

    @GET("api/transactions")
    suspend fun getTransactions(
        @Query("date")       date: String?      = null,
        @Query("section_id") sectionId: String? = null,
        @Query("status")     status: String?    = null
    ): Response<ApiResponse<List<Transaction>>>

    // ── TL Returns (to Infra Manager) ────────────────────────────────────
    @POST("api/tl-returns")
    suspend fun tlReturn(@Body req: TlReturnRequest): Response<ApiResponse<TlReturnResult>>

    @GET("api/tl-returns/overview")
    suspend fun tlReturnOverview(
        @Query("date")  date: String?  = null,
        @Query("shift") shift: String? = null
    ): Response<ApiResponse<List<TlReturnOverview>>>

    // ── Dashboard ─────────────────────────────────────────────────────────
    @GET("api/dashboard/infra")
    suspend fun infraDashboard(@Query("date") date: String? = null): Response<ApiResponse<InfraDashboard>>

    @GET("api/dashboard/tl")
    suspend fun tlDashboard(@Query("date") date: String? = null): Response<ApiResponse<TlDashboard>>

    // ── Alerts ────────────────────────────────────────────────────────────
    @GET("api/alerts")
    suspend fun getAlerts(
        @Query("type")     type: String?  = null,
        @Query("resolved") resolved: Int  = 0
    ): Response<ApiResponse<List<Alert>>>

    @PATCH("api/alerts/{id}/resolve")
    suspend fun resolveAlert(@Path("id") alertId: String): Response<ApiResponse<Unit>>

    @GET("api/alerts/summary")
    suspend fun alertSummary(): Response<ApiResponse<AlertSummary>>

    @POST("api/alerts/generate")
    suspend fun generateAlerts(): Response<ApiResponse<Map<String, Int>>>
}

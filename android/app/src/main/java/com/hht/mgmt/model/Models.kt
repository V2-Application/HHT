package com.hht.mgmt.model

import androidx.room.Entity
import androidx.room.PrimaryKey
import com.google.gson.annotations.SerializedName

// ── Auth ─────────────────────────────────────────────────────────────────────
data class LoginRequest(val username: String, val password: String)

data class User(
    val id: String,
    val username: String,
    val role: String,       // INFRA_MANAGER | TEAM_LEAD
    val name: String,
    @SerializedName("section_id")   val sectionId: String?,
    @SerializedName("section_name") val sectionName: String?
)

data class LoginData(val token: String, val user: User)

// ── Common API wrapper ────────────────────────────────────────────────────────
data class ApiResponse<T>(
    val success: Boolean,
    val message: String,
    val data: T? = null
)

// ── Master Data ───────────────────────────────────────────────────────────────
data class Section(
    val id: String,
    val name: String,
    val floor: String?,
    @SerializedName("team_lead_id")   val teamLeadId: String?,
    @SerializedName("tl_name")        val tlName: String?
)

data class Employee(
    val id: String,
    @SerializedName("emp_code") val empCode: String,
    val name: String,
    @SerializedName("section_id") val sectionId: String
)

data class Device(
    val id: String,
    @SerializedName("device_no") val deviceNo: String,
    val barcode: String,
    val status: String,   // AVAILABLE | ISSUED (out of store) | REPAIR | FAULTY | LOST
    val location: String? = null  // STORE | TL_POOL | WITH_EMPLOYEE (computed by backend)
)

// ── Allocation ────────────────────────────────────────────────────────────────
data class AllocationRequest(
    @SerializedName("section_id")    val sectionId: String,
    @SerializedName("team_lead_id")  val teamLeadId: String,
    val shift: String,
    val qty: Int,
    @SerializedName("device_ids")    val deviceIds: List<String>
)

data class AllocationResult(
    @SerializedName("doc_no")        val docNo: String,
    @SerializedName("allocation_id") val allocationId: String,
    @SerializedName("tl_name")       val tlName: String,
    val section: String,
    val shift: String,
    val qty: Int,
    @SerializedName("allocated_at")  val allocatedAt: String
)

data class Allocation(
    val id: String,
    @SerializedName("doc_no")        val docNo: String,
    val date: String,
    val shift: String,
    @SerializedName("section_id")    val sectionId: String,
    @SerializedName("section_name")  val sectionName: String,
    @SerializedName("team_lead_id")  val teamLeadId: String,
    @SerializedName("tl_name")       val tlName: String,
    val qty: Int,
    val status: String
)

// ── Transaction (TL → Employee) ───────────────────────────────────────────────
data class IssueRequest(
    @SerializedName("device_id")   val deviceId: String,
    @SerializedName("employee_id") val employeeId: String,
    @SerializedName("section_id")  val sectionId: String,
    val shift: String
)

data class IssueResult(
    @SerializedName("doc_no")         val docNo: String,
    @SerializedName("transaction_id") val transactionId: String,
    @SerializedName("device_no")      val deviceNo: String,
    @SerializedName("employee_name")  val employeeName: String,
    @SerializedName("emp_code")       val empCode: String,
    @SerializedName("issue_time")     val issueTime: String,
    val shift: String
)

data class ReturnRequest(
    @SerializedName("device_no") val deviceNo: String,
    val condition: String = "OK",
    val remarks: String = ""
)

data class ReturnResult(
    @SerializedName("doc_no")         val docNo: String,
    @SerializedName("transaction_id") val transactionId: String,
    @SerializedName("device_no")      val deviceNo: String,
    @SerializedName("employee_name")  val employeeName: String,
    @SerializedName("section_id")     val sectionId: String,
    @SerializedName("issue_time")     val issueTime: String,
    @SerializedName("return_time")    val returnTime: String,
    val duration: String,
    val condition: String
)

data class Transaction(
    val id: String,
    @SerializedName("doc_no")        val docNo: String,
    val date: String,
    val shift: String,
    @SerializedName("device_no")     val deviceNo: String,
    @SerializedName("emp_name")      val empName: String,
    @SerializedName("emp_code")      val empCode: String,
    @SerializedName("section_name")  val sectionName: String,
    @SerializedName("issue_time")    val issueTime: String,
    @SerializedName("return_time")   val returnTime: String?,
    val status: String    // ISSUED | RETURNED | MISSING
)

// ── TL Return to Infra ────────────────────────────────────────────────────────
data class TlReturnRequest(
    @SerializedName("device_no") val deviceNo: String,
    val condition: String = "OK",
    val shift: String = "MO"
)

data class TlReturnResult(
    @SerializedName("doc_no")      val docNo: String,
    @SerializedName("device_no")   val deviceNo: String,
    @SerializedName("tl_name")     val tlName: String,
    val condition: String,
    @SerializedName("return_time") val returnTime: String,
    @SerializedName("received_by") val receivedBy: String
)

data class TlReturnOverview(
    @SerializedName("allocation_id") val allocationId: String,
    @SerializedName("tl_name")       val tlName: String,
    @SerializedName("section_name")  val sectionName: String,
    val shift: String,
    val qty: Int,
    val returned: Int,
    val pending: Int,
    val status: String   // DONE | 1 LEFT | ALERT
)

// ── Dashboard ─────────────────────────────────────────────────────────────────
data class InfraDashboard(
    @SerializedName("total_devices")    val totalDevices: Int,
    val available: Int,
    @SerializedName("in_repair")        val inRepair: Int,
    val faulty: Int,
    @SerializedName("issued_today")     val issuedToday: Int,
    @SerializedName("returned_today")   val returnedToday: Int,
    @SerializedName("missing_today")    val missingToday: Int,
    @SerializedName("utilisation_pct")  val utilisationPct: Float,
    @SerializedName("return_rate_pct")  val returnRatePct: Float,
    @SerializedName("by_section")       val bySection: List<SectionStat>
)

data class SectionStat(val name: String, val issued: Int, val returned: Int)

data class TlDashboard(
    val allocated: Int,
    val issued: Int,
    val returned: Int,
    val missing: Int,
    val free: Int
)

// ── Alerts ────────────────────────────────────────────────────────────────────
data class Alert(
    val id: String,
    val type: String,   // CRITICAL | WARNING | INFO
    val title: String,
    val message: String,
    @SerializedName("entity_id")  val entityId: String?,
    @SerializedName("section_id") val sectionId: String?,
    val resolved: Int,
    @SerializedName("created_at") val createdAt: String
)

data class AlertSummary(
    val critical: Int,
    val warning: Int,
    val info: Int,
    val resolved: Int,
    @SerializedName("total_unread") val totalUnread: Int
)

// ── Offline Queue (Room entity) ───────────────────────────────────────────────
@Entity(tableName = "offline_queue")
data class OfflineOp(
    @PrimaryKey(autoGenerate = true) val id: Int = 0,
    val type: String,          // ISSUE | RETURN | TL_RETURN | ALLOCATION
    val payload: String,       // JSON string
    val createdAt: Long = System.currentTimeMillis(),
    val synced: Boolean = false,
    /** true when the server rejected the op with a 4xx (e.g. "already issued"); never retried. */
    val failed: Boolean = false,
    /** Server / client message explaining why the op failed permanently. */
    val error: String? = null
)

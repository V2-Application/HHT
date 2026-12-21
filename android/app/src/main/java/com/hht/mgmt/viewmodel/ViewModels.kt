package com.hht.mgmt.viewmodel

import android.app.Application
import androidx.lifecycle.*
import com.hht.mgmt.model.*
import com.hht.mgmt.repository.HhtRepository
import com.hht.mgmt.repository.Result
import com.hht.mgmt.util.SessionManager
import kotlinx.coroutines.launch

// ── Base ─────────────────────────────────────────────────────────────────────
abstract class BaseViewModel(app: Application) : AndroidViewModel(app) {
    protected val repo    = HhtRepository(app)
    protected val session = SessionManager(app)
}

// ─────────────────────────────────────────────────────────────────────────────
// LOGIN
// ─────────────────────────────────────────────────────────────────────────────
class LoginViewModel(app: Application) : BaseViewModel(app) {

    private val _loginState = MutableLiveData<Result<LoginData>>()
    val loginState: LiveData<Result<LoginData>> = _loginState

    fun login(username: String, password: String) {
        _loginState.value = Result.Loading
        viewModelScope.launch {
            val result = repo.login(username, password)
            if (result is Result.Success) {
                session.saveSession(result.data.token, result.data.user)
            }
            _loginState.value = result
        }
    }
}

// ─────────────────────────────────────────────────────────────────────────────
// INFRA MANAGER HOME + DASHBOARD
// ─────────────────────────────────────────────────────────────────────────────
class InfraHomeViewModel(app: Application) : BaseViewModel(app) {

    private val _dashboard = MutableLiveData<Result<InfraDashboard>>()
    val dashboard: LiveData<Result<InfraDashboard>> = _dashboard

    private val _alertSummary = MutableLiveData<AlertSummary?>()
    val alertSummary: LiveData<AlertSummary?> = _alertSummary

    fun load() {
        _dashboard.value = Result.Loading
        viewModelScope.launch {
            _dashboard.value = repo.infraDashboard()
            val r = repo.alertSummary()
            if (r is Result.Success) _alertSummary.value = r.data
        }
    }

    val pendingSync = repo.getPendingCount().asLiveData()

    fun sync() = viewModelScope.launch { repo.syncOfflineQueue() }
}

// ─────────────────────────────────────────────────────────────────────────────
// ALLOCATION (Infra Manager → TL)
// ─────────────────────────────────────────────────────────────────────────────
class AllocationViewModel(app: Application) : BaseViewModel(app) {

    private val _sections  = MutableLiveData<List<Section>>()
    val sections: LiveData<List<Section>> = _sections

    private val _teamLeads = MutableLiveData<List<User>>()
    // In practice team leads come from sections.team_lead_id; we derive from sections

    private val _availableDevices = MutableLiveData<List<Device>>()
    val availableDevices: LiveData<List<Device>> = _availableDevices

    // Nullable "one-shot" result: the fragment calls allocResultHandled() after acting on it,
    // so returning to this screen does not replay the old result (re-navigation loop).
    private val _allocResult = MutableLiveData<Result<AllocationResult>?>()
    val allocResult: LiveData<Result<AllocationResult>?> = _allocResult

    fun allocResultHandled() { _allocResult.value = null }

    fun loadSections() = viewModelScope.launch {
        val r = repo.getSections()
        if (r is Result.Success) _sections.value = r.data
    }

    fun loadAvailableDevices() = viewModelScope.launch {
        val r = repo.getAvailableDevices()
        if (r is Result.Success) _availableDevices.value = r.data
    }

    fun allocate(sectionId: String, tlId: String, shift: String, qty: Int, deviceIds: List<String>) {
        _allocResult.value = Result.Loading
        viewModelScope.launch {
            _allocResult.value = repo.createAllocation(
                AllocationRequest(sectionId, tlId, shift, qty, deviceIds)
            )
        }
    }
}

// ─────────────────────────────────────────────────────────────────────────────
// TL RETURN FROM INFRA MANAGER
// ─────────────────────────────────────────────────────────────────────────────
class TlReturnViewModel(app: Application) : BaseViewModel(app) {

    private val _deviceInfo   = MutableLiveData<Result<Device>>()
    val deviceInfo: LiveData<Result<Device>> = _deviceInfo

    private val _returnResult = MutableLiveData<Result<TlReturnResult>?>()
    val returnResult: LiveData<Result<TlReturnResult>?> = _returnResult

    fun returnResultHandled() { _returnResult.value = null }

    private val _overview = MutableLiveData<Result<List<TlReturnOverview>>>()
    val overview: LiveData<Result<List<TlReturnOverview>>> = _overview

    fun lookupDevice(deviceNo: String) = viewModelScope.launch {
        _deviceInfo.value = Result.Loading
        _deviceInfo.value = repo.lookupDevice(deviceNo)
    }

    fun scanDevice(barcode: String) = viewModelScope.launch {
        _deviceInfo.value = Result.Loading
        _deviceInfo.value = repo.scanDevice(barcode)
    }

    fun confirmReturn(deviceNo: String, condition: String, shift: String) {
        _returnResult.value = Result.Loading
        viewModelScope.launch {
            _returnResult.value = repo.tlReturn(TlReturnRequest(deviceNo, condition, shift))
        }
    }

    fun loadOverview() = viewModelScope.launch {
        _overview.value = Result.Loading
        _overview.value = repo.tlReturnOverview()
    }
}

// ─────────────────────────────────────────────────────────────────────────────
// TEAM LEAD HOME
// ─────────────────────────────────────────────────────────────────────────────
class TlHomeViewModel(app: Application) : BaseViewModel(app) {

    private val _dashboard = MutableLiveData<Result<TlDashboard>>()
    val dashboard: LiveData<Result<TlDashboard>> = _dashboard

    private val _alertSummary = MutableLiveData<AlertSummary?>()
    val alertSummary: LiveData<AlertSummary?> = _alertSummary

    val pendingSync = repo.getPendingCount().asLiveData()

    fun load() {
        _dashboard.value = Result.Loading
        viewModelScope.launch {
            _dashboard.value = repo.tlDashboard()
            val r = repo.alertSummary()
            if (r is Result.Success) _alertSummary.value = r.data
        }
    }
}

// ─────────────────────────────────────────────────────────────────────────────
// ISSUE HHT (Team Lead → Employee)
// ─────────────────────────────────────────────────────────────────────────────
class IssueViewModel(app: Application) : BaseViewModel(app) {

    private val _employees = MutableLiveData<List<Employee>>()
    val employees: LiveData<List<Employee>> = _employees

    private val _devices   = MutableLiveData<List<Device>>()
    val devices: LiveData<List<Device>> = _devices

    private val _scannedDevice = MutableLiveData<Result<Device>?>()
    val scannedDevice: LiveData<Result<Device>?> = _scannedDevice

    // Success → navigate to confirm screen; Queued → "saved offline" (no doc number yet);
    // Error → server/network message. Reset via issueResultHandled() once consumed.
    private val _issueResult = MutableLiveData<Result<IssueResult>?>()
    val issueResult: LiveData<Result<IssueResult>?> = _issueResult

    fun issueResultHandled() { _issueResult.value = null }

    val sectionId get() = session.getSectionId()

    fun loadData() = viewModelScope.launch {
        val empR = repo.getEmployees(sectionId)
        if (empR is Result.Success) _employees.value = empR.data

        val devR = repo.getAvailableDevices(sectionId)
        if (devR is Result.Success) _devices.value = devR.data
    }

    fun scanBarcode(barcode: String) = viewModelScope.launch {
        _scannedDevice.value = repo.scanDevice(barcode)
    }

    fun lookupDevice(deviceNo: String) = viewModelScope.launch {
        _scannedDevice.value = repo.lookupDevice(deviceNo)
    }

    fun clearScanned() { _scannedDevice.value = null }

    fun confirmIssue(deviceId: String, employeeId: String, shift: String) {
        _issueResult.value = Result.Loading
        viewModelScope.launch {
            _issueResult.value = repo.issueHht(
                IssueRequest(deviceId, employeeId, sectionId, shift)
            )
        }
    }
}

// ─────────────────────────────────────────────────────────────────────────────
// RETURN HHT (Employee → Team Lead)
// ─────────────────────────────────────────────────────────────────────────────
class ReturnViewModel(app: Application) : BaseViewModel(app) {

    private val _txInfo = MutableLiveData<Transaction?>()
    val txInfo: LiveData<Transaction?> = _txInfo

    // Success / Queued (saved offline) / Error; reset via returnResultHandled() once consumed.
    private val _returnResult = MutableLiveData<Result<ReturnResult>?>()
    val returnResult: LiveData<Result<ReturnResult>?> = _returnResult

    fun returnResultHandled() { _returnResult.value = null }

    fun clearTxInfo() { _txInfo.value = null }

    fun lookupDevice(deviceNo: String) = viewModelScope.launch {
        val txList = repo.getTransactions(status = "ISSUED")
        if (txList is Result.Success) {
            _txInfo.value = txList.data.firstOrNull {
                it.deviceNo.equals(deviceNo, ignoreCase = true)
            }
        }
    }

    fun confirmReturn(deviceNo: String, condition: String, remarks: String = "") {
        _returnResult.value = Result.Loading
        viewModelScope.launch {
            _returnResult.value = repo.returnHht(ReturnRequest(deviceNo, condition, remarks))
        }
    }
}

// ─────────────────────────────────────────────────────────────────────────────
// CURRENT STATUS / TRANSACTION LIST
// ─────────────────────────────────────────────────────────────────────────────
class StatusViewModel(app: Application) : BaseViewModel(app) {

    private val _transactions = MutableLiveData<Result<List<Transaction>>>()
    val transactions: LiveData<Result<List<Transaction>>> = _transactions

    private var currentFilter = "ALL"

    fun load(filter: String = "ALL") {
        currentFilter = filter
        _transactions.value = Result.Loading
        viewModelScope.launch {
            _transactions.value = repo.getTransactions(
                status = if (filter == "ALL") null else filter
            )
        }
    }

    fun refresh() = load(currentFilter)
}

// ─────────────────────────────────────────────────────────────────────────────
// ALERTS
// ─────────────────────────────────────────────────────────────────────────────
class AlertsViewModel(app: Application) : BaseViewModel(app) {

    private val _alerts  = MutableLiveData<Result<List<Alert>>>()
    val alerts: LiveData<Result<List<Alert>>> = _alerts

    private val _summary = MutableLiveData<AlertSummary?>()
    val summary: LiveData<AlertSummary?> = _summary

    fun load(type: String? = null, resolved: Int = 0) {
        _alerts.value = Result.Loading
        viewModelScope.launch {
            _alerts.value = repo.getAlerts(type, resolved)
            val sr = repo.alertSummary()
            if (sr is Result.Success) _summary.value = sr.data
        }
    }

    fun resolve(alertId: String) = viewModelScope.launch {
        repo.resolveAlert(alertId)
        load()
    }

    fun generateAlerts() = viewModelScope.launch { repo.generateAlerts() }
}

// ─────────────────────────────────────────────────────────────────────────────
// FACTORY
// ─────────────────────────────────────────────────────────────────────────────
class VmFactory(private val app: Application) : ViewModelProvider.Factory {
    @Suppress("UNCHECKED_CAST")
    override fun <T : ViewModel> create(cls: Class<T>): T = when (cls) {
        LoginViewModel::class.java      -> LoginViewModel(app)      as T
        InfraHomeViewModel::class.java  -> InfraHomeViewModel(app)  as T
        AllocationViewModel::class.java -> AllocationViewModel(app) as T
        TlReturnViewModel::class.java   -> TlReturnViewModel(app)   as T
        TlHomeViewModel::class.java     -> TlHomeViewModel(app)     as T
        IssueViewModel::class.java      -> IssueViewModel(app)      as T
        ReturnViewModel::class.java     -> ReturnViewModel(app)     as T
        StatusViewModel::class.java     -> StatusViewModel(app)     as T
        AlertsViewModel::class.java     -> AlertsViewModel(app)     as T
        else -> throw IllegalArgumentException("Unknown VM: $cls")
    }
}

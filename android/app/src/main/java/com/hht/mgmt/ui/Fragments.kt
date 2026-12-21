// ═══════════════════════════════════════════════════════════════════════════
// FILE: ui/login/LoginFragment.kt   (Screen 1 & 10)
// ═══════════════════════════════════════════════════════════════════════════
package com.hht.mgmt.ui.login

import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.Toast
import androidx.fragment.app.Fragment
import androidx.fragment.app.viewModels
import androidx.navigation.fragment.findNavController
import com.hht.mgmt.R
import com.hht.mgmt.databinding.FragmentLoginBinding
import com.hht.mgmt.repository.Result
import com.hht.mgmt.util.SessionManager
import com.hht.mgmt.viewmodel.LoginViewModel
import com.hht.mgmt.viewmodel.VmFactory

class LoginFragment : Fragment() {
    private var _b: FragmentLoginBinding? = null
    private val b get() = _b!!
    private val vm: LoginViewModel by viewModels { VmFactory(requireActivity().application) }

    override fun onCreateView(i: LayoutInflater, c: ViewGroup?, s: Bundle?): View {
        _b = FragmentLoginBinding.inflate(i, c, false); return b.root
    }

    override fun onViewCreated(v: View, s: Bundle?) {
        super.onViewCreated(v, s)
        // Auto-login if session exists
        val session = SessionManager(requireContext())
        if (session.isLoggedIn()) navigateHome(session.isInfraManager())

        b.btnLogin.setOnClickListener {
            val user = b.etUsername.text.toString().trim()
            val pass = b.etPassword.text.toString().trim()
            if (user.isEmpty() || pass.isEmpty()) {
                Toast.makeText(context, "Enter username and password", Toast.LENGTH_SHORT).show()
                return@setOnClickListener
            }
            vm.login(user, pass)
        }

        vm.loginState.observe(viewLifecycleOwner) { result ->
            when (result) {
                is Result.Loading -> { b.progressBar.visibility = View.VISIBLE; b.btnLogin.isEnabled = false }
                is Result.Success -> {
                    b.progressBar.visibility = View.GONE; b.btnLogin.isEnabled = true
                    navigateHome(result.data.user.role == "INFRA_MANAGER")
                }
                is Result.Error -> {
                    b.progressBar.visibility = View.GONE; b.btnLogin.isEnabled = true
                    Toast.makeText(context, result.message, Toast.LENGTH_LONG).show()
                }
            }
        }
    }

    private fun navigateHome(isInfra: Boolean) {
        if (isInfra) findNavController().navigate(R.id.action_login_to_infra_home)
        else         findNavController().navigate(R.id.action_login_to_tl_home)
    }

    override fun onDestroyView() { super.onDestroyView(); _b = null }
}


// ═══════════════════════════════════════════════════════════════════════════
// FILE: ui/home/InfraHomeFragment.kt   (Screen 2)
// ═══════════════════════════════════════════════════════════════════════════
package com.hht.mgmt.ui.home

import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import androidx.fragment.app.Fragment
import androidx.fragment.app.viewModels
import androidx.navigation.fragment.findNavController
import com.hht.mgmt.R
import com.hht.mgmt.databinding.FragmentInfraHomeBinding
import com.hht.mgmt.repository.Result
import com.hht.mgmt.util.SessionManager
import com.hht.mgmt.viewmodel.InfraHomeViewModel
import com.hht.mgmt.viewmodel.VmFactory

class InfraHomeFragment : Fragment() {
    private var _b: FragmentInfraHomeBinding? = null
    private val b get() = _b!!
    private val vm: InfraHomeViewModel by viewModels { VmFactory(requireActivity().application) }

    override fun onCreateView(i: LayoutInflater, c: ViewGroup?, s: Bundle?) =
        FragmentInfraHomeBinding.inflate(i, c, false).also { _b = it }.root

    override fun onViewCreated(v: View, s: Bundle?) {
        super.onViewCreated(v, s)
        val session = SessionManager(requireContext())
        b.tvUserName.text = session.getUser()?.name ?: ""
        b.tvDate.text = java.text.SimpleDateFormat("dd MMM yyyy", java.util.Locale.getDefault())
            .format(java.util.Date()) + " · Morning Shift"

        vm.load()

        vm.dashboard.observe(viewLifecycleOwner) { r ->
            if (r is Result.Success) {
                b.tvTotalHhts.text = r.data.totalDevices.toString()
                b.tvAvailable.text = r.data.available.toString()
                b.tvInRepair.text  = r.data.inRepair.toString()
                b.tvFaulty.text    = r.data.faulty.toString()
                b.tvAllocateCount.text = r.data.available.toString()
                b.tvReturnCount.text   = r.data.issuedToday.toString()
            }
        }

        vm.alertSummary.observe(viewLifecycleOwner) { summary ->
            val total = (summary?.critical ?: 0) + (summary?.warning ?: 0)
            b.tvAlertCount.text = total.toString()
            b.tvAlertDesc.text  = "${summary?.critical ?: 0} critical · ${summary?.warning ?: 0} warnings"
        }

        vm.pendingSync.observe(viewLifecycleOwner) { count ->
            b.syncBadge.visibility = if (count > 0) View.VISIBLE else View.GONE
            b.syncBadge.text = count.toString()
        }

        // Navigation
        b.cardAllocate.setOnClickListener { findNavController().navigate(R.id.action_infra_home_to_allocation) }
        b.cardReturn.setOnClickListener   { findNavController().navigate(R.id.action_infra_home_to_tl_return) }
        b.cardInventory.setOnClickListener{ findNavController().navigate(R.id.action_infra_home_to_status) }
        b.cardAlerts.setOnClickListener   { findNavController().navigate(R.id.action_infra_home_to_alerts) }
        b.btnSync.setOnClickListener      { vm.sync() }

        b.swipeRefresh.setOnRefreshListener { vm.load(); b.swipeRefresh.isRefreshing = false }
    }

    override fun onDestroyView() { super.onDestroyView(); _b = null }
}


// ═══════════════════════════════════════════════════════════════════════════
// FILE: ui/issue/AllocationFragment.kt   (Screen 3-4: Infra allocate to TL)
// ═══════════════════════════════════════════════════════════════════════════
package com.hht.mgmt.ui.issue

import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.*
import androidx.fragment.app.Fragment
import androidx.fragment.app.viewModels
import androidx.navigation.fragment.findNavController
import com.hht.mgmt.R
import com.hht.mgmt.databinding.FragmentAllocationBinding
import com.hht.mgmt.model.Device
import com.hht.mgmt.model.Section
import com.hht.mgmt.repository.Result
import com.hht.mgmt.viewmodel.AllocationViewModel
import com.hht.mgmt.viewmodel.VmFactory

class AllocationFragment : Fragment() {
    private var _b: FragmentAllocationBinding? = null
    private val b get() = _b!!
    private val vm: AllocationViewModel by viewModels { VmFactory(requireActivity().application) }

    private var sections: List<Section> = emptyList()
    private var availableDevices: List<Device> = emptyList()
    private var selectedSection: Section? = null
    private var selectedShift = "MO"

    override fun onCreateView(i: LayoutInflater, c: ViewGroup?, s: Bundle?) =
        FragmentAllocationBinding.inflate(i, c, false).also { _b = it }.root

    override fun onViewCreated(v: View, s: Bundle?) {
        super.onViewCreated(v, s)

        vm.loadSections()
        vm.loadAvailableDevices()

        // Section spinner
        vm.sections.observe(viewLifecycleOwner) { list ->
            sections = list
            val names = list.map { it.name }
            b.spinnerSection.adapter = ArrayAdapter(requireContext(),
                android.R.layout.simple_spinner_dropdown_item, names)
            b.spinnerSection.onItemSelectedListener = object : AdapterView.OnItemSelectedListener {
                override fun onItemSelected(p: AdapterView<*>?, v: View?, pos: Int, id: Long) {
                    selectedSection = sections[pos]
                    b.tvTlName.text = selectedSection?.tlName ?: ""
                }
                override fun onNothingSelected(p: AdapterView<*>?) {}
            }
        }

        vm.availableDevices.observe(viewLifecycleOwner) { list ->
            availableDevices = list
            b.tvAvailableCount.text = "Available: ${list.size}"
        }

        // Shift buttons
        listOf(b.btnMo, b.btnAf, b.btnNt).forEach { btn ->
            btn.setOnClickListener {
                selectedShift = btn.tag as String
                updateShiftUI()
            }
        }
        updateShiftUI()

        // Quantity stepper
        var qty = 1
        b.tvQty.text = qty.toString()
        b.btnMinus.setOnClickListener { if (qty > 1) { qty--; b.tvQty.text = qty.toString() } }
        b.btnPlus.setOnClickListener  { qty++; b.tvQty.text = qty.toString() }

        // Confirm
        b.btnConfirmAlloc.setOnClickListener {
            val sec = selectedSection
            if (sec == null) { Toast.makeText(context, "Select a section", Toast.LENGTH_SHORT).show(); return@setOnClickListener }
            if (sec.teamLeadId == null) { Toast.makeText(context, "Section has no team lead", Toast.LENGTH_SHORT).show(); return@setOnClickListener }
            val devIds = availableDevices.take(qty).map { it.id }
            if (devIds.size < qty) { Toast.makeText(context, "Not enough devices available", Toast.LENGTH_SHORT).show(); return@setOnClickListener }
            vm.allocate(sec.id, sec.teamLeadId, selectedShift, qty, devIds)
        }

        vm.allocResult.observe(viewLifecycleOwner) { r ->
            when (r) {
                is Result.Loading -> b.progressBar.visibility = View.VISIBLE
                is Result.Success -> {
                    b.progressBar.visibility = View.GONE
                    val bundle = Bundle().apply {
                        putString("doc_no", r.data.docNo)
                        putString("tl_name", r.data.tlName)
                        putString("section", r.data.section)
                        putString("shift", r.data.shift)
                        putInt("qty", r.data.qty)
                        putString("time", r.data.allocatedAt)
                    }
                    findNavController().navigate(R.id.action_allocation_to_alloc_confirm, bundle)
                }
                is Result.Error -> { b.progressBar.visibility = View.GONE; Toast.makeText(context, r.message, Toast.LENGTH_LONG).show() }
            }
        }

        b.btnBack.setOnClickListener { findNavController().popBackStack() }
    }

    private fun updateShiftUI() {
        val active = when (selectedShift) {
            "MO" -> b.btnMo; "AF" -> b.btnAf; else -> b.btnNt
        }
        listOf(b.btnMo, b.btnAf, b.btnNt).forEach { it.isSelected = (it == active) }
    }

    override fun onDestroyView() { super.onDestroyView(); _b = null }
}


// ═══════════════════════════════════════════════════════════════════════════
// FILE: ui/issue/AllocConfirmFragment.kt   (Screen 4)
// ═══════════════════════════════════════════════════════════════════════════
package com.hht.mgmt.ui.issue

import android.os.Bundle
import android.view.*
import androidx.fragment.app.Fragment
import androidx.navigation.fragment.findNavController
import com.hht.mgmt.R
import com.hht.mgmt.databinding.FragmentAllocConfirmBinding

class AllocConfirmFragment : Fragment() {
    private var _b: FragmentAllocConfirmBinding? = null
    private val b get() = _b!!

    override fun onCreateView(i: LayoutInflater, c: ViewGroup?, s: Bundle?) =
        FragmentAllocConfirmBinding.inflate(i, c, false).also { _b = it }.root

    override fun onViewCreated(v: View, s: Bundle?) {
        super.onViewCreated(v, s)
        val args = arguments
        b.tvDocNo.text    = args?.getString("doc_no") ?: ""
        b.tvTlName.text   = args?.getString("tl_name") ?: ""
        b.tvSection.text  = args?.getString("section") ?: ""
        b.tvShift.text    = when (args?.getString("shift")) { "MO" -> "Morning"; "AF" -> "Afternoon"; else -> "Night" }
        b.tvDevices.text  = "${args?.getInt("qty") ?: 0} × HHT"
        b.tvTime.text     = args?.getString("time") ?: ""

        b.btnAllocateAnother.setOnClickListener { findNavController().popBackStack() }
        b.btnHome.setOnClickListener {
            findNavController().navigate(R.id.action_alloc_confirm_to_infra_home)
        }
    }

    override fun onDestroyView() { super.onDestroyView(); _b = null }
}


// ═══════════════════════════════════════════════════════════════════════════
// FILE: ui/returnhht/TlReturnFragment.kt   (Screen 5)
// ═══════════════════════════════════════════════════════════════════════════
package com.hht.mgmt.ui.returnhht

import android.os.Bundle
import android.view.*
import android.widget.Toast
import androidx.fragment.app.Fragment
import androidx.fragment.app.viewModels
import androidx.navigation.fragment.findNavController
import com.google.zxing.integration.android.IntentIntegrator
import com.hht.mgmt.R
import com.hht.mgmt.databinding.FragmentTlReturnBinding
import com.hht.mgmt.repository.Result
import com.hht.mgmt.viewmodel.TlReturnViewModel
import com.hht.mgmt.viewmodel.VmFactory

class TlReturnFragment : Fragment() {
    private var _b: FragmentTlReturnBinding? = null
    private val b get() = _b!!
    private val vm: TlReturnViewModel by viewModels { VmFactory(requireActivity().application) }
    private var selectedCondition = "OK"
    private var foundDeviceNo = ""

    override fun onCreateView(i: LayoutInflater, c: ViewGroup?, s: Bundle?) =
        FragmentTlReturnBinding.inflate(i, c, false).also { _b = it }.root

    override fun onViewCreated(v: View, s: Bundle?) {
        super.onViewCreated(v, s)

        b.btnScan.setOnClickListener {
            IntentIntegrator.forSupportFragment(this).apply {
                setPrompt("Scan HHT barcode")
                setBeepEnabled(true)
                initiateScan()
            }
        }

        b.btnLookup.setOnClickListener {
            val no = b.etDeviceNo.text.toString().trim()
            if (no.isEmpty()) return@setOnClickListener
            foundDeviceNo = no
            vm.lookupDevice(no)
        }

        vm.deviceInfo.observe(viewLifecycleOwner) { r ->
            when (r) {
                is Result.Loading -> b.progressBar.visibility = View.VISIBLE
                is Result.Success -> {
                    b.progressBar.visibility = View.GONE
                    foundDeviceNo = r.data.deviceNo
                    b.tvFoundBadge.text = "✓ Found"
                    b.tvFoundBadge.visibility = View.VISIBLE
                    b.cardDeviceInfo.visibility = View.VISIBLE
                    b.tvHhtNo.text = r.data.deviceNo
                }
                is Result.Error -> {
                    b.progressBar.visibility = View.GONE
                    Toast.makeText(context, r.message, Toast.LENGTH_SHORT).show()
                }
            }
        }

        // Condition buttons
        listOf(b.btnOk, b.btnFaulty, b.btnRepair).forEach { btn ->
            btn.setOnClickListener {
                selectedCondition = btn.tag as String
                updateConditionUI()
            }
        }
        updateConditionUI()

        b.btnConfirmReturn.setOnClickListener {
            if (foundDeviceNo.isEmpty()) { Toast.makeText(context, "Scan or enter device number first", Toast.LENGTH_SHORT).show(); return@setOnClickListener }
            vm.confirmReturn(foundDeviceNo, selectedCondition, "MO")
        }

        vm.returnResult.observe(viewLifecycleOwner) { r ->
            when (r) {
                is Result.Loading -> b.progressBar.visibility = View.VISIBLE
                is Result.Success -> {
                    b.progressBar.visibility = View.GONE
                    val bundle = Bundle().apply {
                        putString("doc_no", r.data.docNo)
                        putString("device_no", r.data.deviceNo)
                        putString("tl_name", r.data.tlName)
                        putString("condition", r.data.condition)
                        putString("return_time", r.data.returnTime)
                    }
                    findNavController().navigate(R.id.action_tl_return_to_return_confirm, bundle)
                }
                is Result.Error -> { b.progressBar.visibility = View.GONE; Toast.makeText(context, r.message, Toast.LENGTH_LONG).show() }
            }
        }

        b.btnViewOverview.setOnClickListener { findNavController().navigate(R.id.action_tl_return_to_bulk_overview) }
        b.btnBack.setOnClickListener { findNavController().popBackStack() }
    }

    override fun onActivityResult(req: Int, res: Int, data: android.content.Intent?) {
        val scanResult = IntentIntegrator.parseActivityResult(req, res, data)
        if (scanResult?.contents != null) {
            b.etDeviceNo.setText(scanResult.contents)
            foundDeviceNo = scanResult.contents
            vm.scanDevice(scanResult.contents)
        } else super.onActivityResult(req, res, data)
    }

    private fun updateConditionUI() {
        b.btnOk.isSelected     = selectedCondition == "OK"
        b.btnFaulty.isSelected = selectedCondition == "FAULTY"
        b.btnRepair.isSelected = selectedCondition == "REPAIR"
    }

    override fun onDestroyView() { super.onDestroyView(); _b = null }
}


// ═══════════════════════════════════════════════════════════════════════════
// FILE: ui/returnhht/ReturnConfirmFragment.kt   (Screen 6 & 14)
// ═══════════════════════════════════════════════════════════════════════════
package com.hht.mgmt.ui.returnhht

import android.os.Bundle
import android.view.*
import androidx.fragment.app.Fragment
import androidx.navigation.fragment.findNavController
import com.hht.mgmt.R
import com.hht.mgmt.databinding.FragmentReturnConfirmBinding
import com.hht.mgmt.util.SessionManager

class ReturnConfirmFragment : Fragment() {
    private var _b: FragmentReturnConfirmBinding? = null
    private val b get() = _b!!

    override fun onCreateView(i: LayoutInflater, c: ViewGroup?, s: Bundle?) =
        FragmentReturnConfirmBinding.inflate(i, c, false).also { _b = it }.root

    override fun onViewCreated(v: View, s: Bundle?) {
        super.onViewCreated(v, s)
        val session = SessionManager(requireContext())
        val isInfra = session.isInfraManager()
        val args = arguments

        b.tvDocNo.text       = args?.getString("doc_no") ?: ""
        b.tvDeviceNo.text    = args?.getString("device_no") ?: ""
        b.tvReturnedBy.text  = args?.getString("tl_name") ?: args?.getString("emp_name") ?: ""
        b.tvSection.text     = args?.getString("section") ?: ""
        b.tvCondition.text   = args?.getString("condition") ?: "OK"
        b.tvReturnTime.text  = args?.getString("return_time") ?: ""
        b.tvReceivedBy.text  = session.getUser()?.name ?: ""

        b.tvLabelReturnedBy.text = if (isInfra) "Returned By (TL)" else "Returned By (Emp)"

        // Progress bar (if infra, show today's progress)
        b.layoutProgress.visibility = if (isInfra) View.VISIBLE else View.GONE

        b.btnScanNext.setOnClickListener { findNavController().popBackStack() }
        b.btnBackOverview.setOnClickListener {
            if (isInfra) findNavController().navigate(R.id.action_return_confirm_to_bulk_overview)
            else         findNavController().navigate(R.id.action_return_confirm_to_tl_home)
        }
    }

    override fun onDestroyView() { super.onDestroyView(); _b = null }
}


// ═══════════════════════════════════════════════════════════════════════════
// FILE: ui/dashboard/InfraDashboardFragment.kt   (Screen 7)
// ═══════════════════════════════════════════════════════════════════════════
package com.hht.mgmt.ui.dashboard

import android.os.Bundle
import android.view.*
import androidx.fragment.app.Fragment
import androidx.fragment.app.viewModels
import androidx.navigation.fragment.findNavController
import com.hht.mgmt.R
import com.hht.mgmt.databinding.FragmentInfraDashboardBinding
import com.hht.mgmt.repository.Result
import com.hht.mgmt.viewmodel.InfraHomeViewModel
import com.hht.mgmt.viewmodel.VmFactory

class InfraDashboardFragment : Fragment() {
    private var _b: FragmentInfraDashboardBinding? = null
    private val b get() = _b!!
    private val vm: InfraHomeViewModel by viewModels { VmFactory(requireActivity().application) }

    override fun onCreateView(i: LayoutInflater, c: ViewGroup?, s: Bundle?) =
        FragmentInfraDashboardBinding.inflate(i, c, false).also { _b = it }.root

    override fun onViewCreated(v: View, s: Bundle?) {
        super.onViewCreated(v, s)
        vm.load()

        vm.dashboard.observe(viewLifecycleOwner) { r ->
            if (r is Result.Success) {
                val d = r.data
                b.tvTotalHhts.text    = d.totalDevices.toString()
                b.tvIssuedToday.text  = d.issuedToday.toString()
                b.tvReturned.text     = d.returnedToday.toString()
                b.tvMissing.text      = d.missingToday.toString()
                b.tvUtilPct.text      = "${d.utilisationPct}%"
                b.tvReturnPct.text    = "${d.returnRatePct}%"
                b.progressIssued.progress  = d.utilisationPct.toInt()
                b.progressReturned.progress = d.returnRatePct.toInt()

                b.tvAlertBanner.visibility =
                    if (d.missingToday > 0) View.VISIBLE else View.GONE
                b.tvAlertBanner.text =
                    "⚠ ${d.missingToday} devices not returned — alert sent to TLs"

                // Populate by-section list
                b.sectionContainer.removeAllViews()
                d.bySection.forEach { sec ->
                    val row = layoutInflater.inflate(R.layout.item_section_stat, b.sectionContainer, false)
                    row.findViewById<android.widget.TextView>(R.id.tvSecName).text    = sec.name
                    row.findViewById<android.widget.TextView>(R.id.tvSecCounts).text =
                        "${sec.issued} issued · ${sec.returned} back"
                    b.sectionContainer.addView(row)
                }
            }
        }

        b.btnIssueStatus.setOnClickListener { findNavController().navigate(R.id.action_dash_to_status) }
        b.swipeRefresh.setOnRefreshListener { vm.load(); b.swipeRefresh.isRefreshing = false }
    }

    override fun onDestroyView() { super.onDestroyView(); _b = null }
}


// ═══════════════════════════════════════════════════════════════════════════
// FILE: ui/status/StatusFragment.kt   (Screen 8 + 16)
// ═══════════════════════════════════════════════════════════════════════════
package com.hht.mgmt.ui.status

import android.os.Bundle
import android.view.*
import androidx.fragment.app.Fragment
import androidx.fragment.app.viewModels
import androidx.recyclerview.widget.LinearLayoutManager
import com.hht.mgmt.R
import com.hht.mgmt.databinding.FragmentStatusBinding
import com.hht.mgmt.model.Transaction
import com.hht.mgmt.repository.Result
import com.hht.mgmt.viewmodel.StatusViewModel
import com.hht.mgmt.viewmodel.VmFactory

class StatusFragment : Fragment() {
    private var _b: FragmentStatusBinding? = null
    private val b get() = _b!!
    private val vm: StatusViewModel by viewModels { VmFactory(requireActivity().application) }
    private lateinit var adapter: TransactionAdapter

    override fun onCreateView(i: LayoutInflater, c: ViewGroup?, s: Bundle?) =
        FragmentStatusBinding.inflate(i, c, false).also { _b = it }.root

    override fun onViewCreated(v: View, s: Bundle?) {
        super.onViewCreated(v, s)
        adapter = TransactionAdapter()
        b.rvTransactions.adapter = adapter
        b.rvTransactions.layoutManager = LinearLayoutManager(context)

        vm.load()

        vm.transactions.observe(viewLifecycleOwner) { r ->
            when (r) {
                is Result.Loading -> b.shimmer.startShimmer()
                is Result.Success -> { b.shimmer.stopShimmer(); b.shimmer.visibility = View.GONE; adapter.submit(r.data) }
                is Result.Error   -> { b.shimmer.stopShimmer(); b.shimmer.visibility = View.GONE }
            }
        }

        // Filter chips
        b.chipAll.setOnClickListener      { vm.load("ALL") }
        b.chipIssued.setOnClickListener   { vm.load("ISSUED") }
        b.chipReturned.setOnClickListener { vm.load("RETURNED") }
        b.chipMissing.setOnClickListener  { vm.load("MISSING") }

        b.swipeRefresh.setOnRefreshListener { vm.refresh(); b.swipeRefresh.isRefreshing = false }
    }

    override fun onDestroyView() { super.onDestroyView(); _b = null }
}

// RecyclerView Adapter for transactions
class TransactionAdapter : androidx.recyclerview.widget.RecyclerView.Adapter<TransactionAdapter.VH>() {
    private var items: List<Transaction> = emptyList()
    fun submit(list: List<Transaction>) { items = list; notifyDataSetChanged() }

    inner class VH(val b: com.hht.mgmt.databinding.ItemTransactionBinding) :
        androidx.recyclerview.widget.RecyclerView.ViewHolder(b.root)

    override fun onCreateViewHolder(p: ViewGroup, t: Int) =
        VH(com.hht.mgmt.databinding.ItemTransactionBinding.inflate(LayoutInflater.from(p.context), p, false))

    override fun getItemCount() = items.size

    override fun onBindViewHolder(h: VH, pos: Int) {
        val tx = items[pos]
        h.b.tvDeviceNo.text   = tx.deviceNo
        h.b.tvEmpName.text    = tx.empName
        h.b.tvIssueTime.text  = "${if (tx.returnTime != null) "Returned " else "Issued "} ${tx.issueTime.takeLast(8).take(5)} · ${tx.empCode}"
        val (label, color) = when (tx.status) {
            "ISSUED"   -> Pair("ISSUED",   android.graphics.Color.parseColor("#FFB800"))
            "RETURNED" -> Pair("DONE",     android.graphics.Color.parseColor("#00FF94"))
            "MISSING"  -> Pair("ALERT",    android.graphics.Color.parseColor("#FF4757"))
            else       -> Pair(tx.status,  android.graphics.Color.GRAY)
        }
        h.b.tvStatus.text = label
        h.b.tvStatus.setTextColor(color)
        h.b.tvDeviceNo.setTextColor(when (tx.status) {
            "RETURNED" -> android.graphics.Color.parseColor("#00FF94")
            "MISSING"  -> android.graphics.Color.parseColor("#FF4757")
            else       -> android.graphics.Color.parseColor("#FFB800")
        })
    }
}


// ═══════════════════════════════════════════════════════════════════════════
// FILE: ui/returnhht/BulkReturnOverviewFragment.kt   (Screen 9)
// ═══════════════════════════════════════════════════════════════════════════
package com.hht.mgmt.ui.returnhht

import android.os.Bundle
import android.view.*
import android.widget.ProgressBar
import android.widget.TextView
import androidx.fragment.app.Fragment
import androidx.fragment.app.viewModels
import androidx.navigation.fragment.findNavController
import com.hht.mgmt.R
import com.hht.mgmt.databinding.FragmentBulkReturnOverviewBinding
import com.hht.mgmt.model.TlReturnOverview
import com.hht.mgmt.repository.Result
import com.hht.mgmt.viewmodel.TlReturnViewModel
import com.hht.mgmt.viewmodel.VmFactory

class BulkReturnOverviewFragment : Fragment() {
    private var _b: FragmentBulkReturnOverviewBinding? = null
    private val b get() = _b!!
    private val vm: TlReturnViewModel by viewModels { VmFactory(requireActivity().application) }

    override fun onCreateView(i: LayoutInflater, c: ViewGroup?, s: Bundle?) =
        FragmentBulkReturnOverviewBinding.inflate(i, c, false).also { _b = it }.root

    override fun onViewCreated(v: View, s: Bundle?) {
        super.onViewCreated(v, s)
        vm.loadOverview()

        vm.overview.observe(viewLifecycleOwner) { r ->
            if (r is Result.Success) {
                b.listContainer.removeAllViews()
                val pending = r.data.count { it.pending > 0 }
                b.tvPendingBadge.text = "$pending PENDING"
                b.tvPendingBadge.visibility = if (pending > 0) View.VISIBLE else View.GONE

                r.data.forEach { item ->
                    val row = layoutInflater.inflate(R.layout.item_tl_return_row, b.listContainer, false)
                    row.findViewById<TextView>(R.id.tvTlName).text    = "${item.tlName} · ${item.sectionName} TL"
                    row.findViewById<TextView>(R.id.tvCounts).text    = "${item.returned}/${item.qty} returned · ${if (item.pending > 0) "${item.pending} pending" else ""}"
                    row.findViewById<TextView>(R.id.tvStatus).text    = item.status
                    val statusColor = when (item.status) {
                        "DONE"  -> android.graphics.Color.parseColor("#00FF94")
                        "ALERT" -> android.graphics.Color.parseColor("#FF4757")
                        else    -> android.graphics.Color.parseColor("#FFB800")
                    }
                    row.findViewById<TextView>(R.id.tvStatus).setTextColor(statusColor)
                    val pct = if (item.qty > 0) (item.returned * 100 / item.qty) else 0
                    row.findViewById<ProgressBar>(R.id.progressReturn).progress = pct
                    row.findViewById<ProgressBar>(R.id.progressReturn).progressTintList =
                        android.content.res.ColorStateList.valueOf(statusColor)
                    b.listContainer.addView(row)
                }
            }
        }

        b.btnScanNext.setOnClickListener { findNavController().navigate(R.id.action_bulk_overview_to_tl_return) }
        b.swipeRefresh.setOnRefreshListener { vm.loadOverview(); b.swipeRefresh.isRefreshing = false }
    }

    override fun onDestroyView() { super.onDestroyView(); _b = null }
}


// ═══════════════════════════════════════════════════════════════════════════
// FILE: ui/home/TlHomeFragment.kt   (Screen 11)
// ═══════════════════════════════════════════════════════════════════════════
package com.hht.mgmt.ui.home

import android.os.Bundle
import android.view.*
import androidx.fragment.app.Fragment
import androidx.fragment.app.viewModels
import androidx.navigation.fragment.findNavController
import com.hht.mgmt.R
import com.hht.mgmt.databinding.FragmentTlHomeBinding
import com.hht.mgmt.repository.Result
import com.hht.mgmt.util.SessionManager
import com.hht.mgmt.viewmodel.TlHomeViewModel
import com.hht.mgmt.viewmodel.VmFactory

class TlHomeFragment : Fragment() {
    private var _b: FragmentTlHomeBinding? = null
    private val b get() = _b!!
    private val vm: TlHomeViewModel by viewModels { VmFactory(requireActivity().application) }

    override fun onCreateView(i: LayoutInflater, c: ViewGroup?, s: Bundle?) =
        FragmentTlHomeBinding.inflate(i, c, false).also { _b = it }.root

    override fun onViewCreated(v: View, s: Bundle?) {
        super.onViewCreated(v, s)
        val session = SessionManager(requireContext())
        val user    = session.getUser()
        b.tvUserName.text    = user?.name ?: ""
        b.tvSectionShift.text = "Section ${user?.sectionName} · Morning Shift · " +
                java.text.SimpleDateFormat("dd MMM yyyy", java.util.Locale.getDefault()).format(java.util.Date())

        vm.load()

        vm.dashboard.observe(viewLifecycleOwner) { r ->
            if (r is Result.Success) {
                b.tvIssued.text   = r.data.issued.toString()
                b.tvReturned.text = r.data.returned.toString()
                b.tvMissing.text  = r.data.missing.toString()
                b.tvAllocated.text = "${r.data.allocated} HHTs allocated — ready to issue"
            }
        }

        vm.alertSummary.observe(viewLifecycleOwner) { s ->
            val total = (s?.critical ?: 0)
            if (total > 0) { b.tvAlertBadge.text = total.toString(); b.tvAlertBadge.visibility = View.VISIBLE }
        }

        vm.pendingSync.observe(viewLifecycleOwner) { count ->
            b.syncBadge.visibility = if (count > 0) View.VISIBLE else View.GONE
        }

        b.cardIssue.setOnClickListener   { findNavController().navigate(R.id.action_tl_home_to_issue) }
        b.cardReturn.setOnClickListener  { findNavController().navigate(R.id.action_tl_home_to_return) }
        b.cardStatus.setOnClickListener  { findNavController().navigate(R.id.action_tl_home_to_status) }
        b.navAlerts.setOnClickListener   { findNavController().navigate(R.id.action_tl_home_to_alerts) }

        b.swipeRefresh.setOnRefreshListener { vm.load(); b.swipeRefresh.isRefreshing = false }
    }

    override fun onDestroyView() { super.onDestroyView(); _b = null }
}


// ═══════════════════════════════════════════════════════════════════════════
// FILE: ui/issue/IssueFragment.kt   (Screen 12-13)
// ═══════════════════════════════════════════════════════════════════════════
package com.hht.mgmt.ui.issue

import android.content.Intent
import android.os.Bundle
import android.view.*
import android.widget.*
import androidx.fragment.app.Fragment
import androidx.fragment.app.viewModels
import androidx.navigation.fragment.findNavController
import com.google.zxing.integration.android.IntentIntegrator
import com.hht.mgmt.R
import com.hht.mgmt.databinding.FragmentIssueBinding
import com.hht.mgmt.model.Employee
import com.hht.mgmt.repository.Result
import com.hht.mgmt.viewmodel.IssueViewModel
import com.hht.mgmt.viewmodel.VmFactory
import java.text.SimpleDateFormat
import java.util.*

class IssueFragment : Fragment() {
    private var _b: FragmentIssueBinding? = null
    private val b get() = _b!!
    private val vm: IssueViewModel by viewModels { VmFactory(requireActivity().application) }

    private var employees: List<Employee> = emptyList()
    private var selectedEmployee: Employee? = null
    private var selectedDeviceId = ""
    private var selectedShift = "MO"

    override fun onCreateView(i: LayoutInflater, c: ViewGroup?, s: Bundle?) =
        FragmentIssueBinding.inflate(i, c, false).also { _b = it }.root

    override fun onViewCreated(v: View, s: Bundle?) {
        super.onViewCreated(v, s)

        b.tvDate.text = SimpleDateFormat("dd MMMM yyyy", Locale.getDefault()).format(Date())
        b.tvSection.setText(vm.sectionId)

        vm.loadData()

        vm.employees.observe(viewLifecycleOwner) { list ->
            employees = list
            val names = list.map { "${it.name} (${it.empCode})" }
            b.spinnerEmployee.adapter = ArrayAdapter(requireContext(),
                android.R.layout.simple_spinner_dropdown_item, names)
            b.spinnerEmployee.onItemSelectedListener = object : AdapterView.OnItemSelectedListener {
                override fun onItemSelected(p: AdapterView<*>?, v: View?, pos: Int, id: Long) {
                    selectedEmployee = employees[pos]
                }
                override fun onNothingSelected(p: AdapterView<*>?) {}
            }
        }

        vm.devices.observe(viewLifecycleOwner) { /* available shown in scanned lookup */ }

        vm.scannedDevice.observe(viewLifecycleOwner) { r ->
            when (r) {
                is Result.Success -> {
                    selectedDeviceId = r.data.id
                    b.etDeviceNo.setText(r.data.deviceNo)
                    b.tvDeviceAvailBadge.text = "● ${r.data.status}"
                    b.tvDeviceAvailBadge.visibility = View.VISIBLE
                }
                is Result.Error -> Toast.makeText(context, r.message, Toast.LENGTH_SHORT).show()
                else -> {}
            }
        }

        b.btnScan.setOnClickListener {
            IntentIntegrator.forSupportFragment(this).apply {
                setPrompt("Scan HHT barcode"); setBeepEnabled(true); initiateScan()
            }
        }

        b.etDeviceNo.setOnFocusChangeListener { _, focused ->
            if (!focused) {
                val no = b.etDeviceNo.text.toString().trim()
                if (no.isNotEmpty()) vm.lookupDevice(no)
            }
        }

        listOf(b.btnMo, b.btnAf, b.btnNt).forEach { btn ->
            btn.setOnClickListener { selectedShift = btn.tag as String; updateShiftUI() }
        }
        updateShiftUI()

        b.btnConfirmIssue.setOnClickListener {
            if (selectedEmployee == null) { Toast.makeText(context, "Select employee", Toast.LENGTH_SHORT).show(); return@setOnClickListener }
            if (selectedDeviceId.isEmpty()) { Toast.makeText(context, "Scan or enter HHT number", Toast.LENGTH_SHORT).show(); return@setOnClickListener }
            vm.confirmIssue(selectedDeviceId, selectedEmployee!!.id, selectedShift)
        }

        vm.issueResult.observe(viewLifecycleOwner) { r ->
            when (r) {
                is Result.Loading -> b.progressBar.visibility = View.VISIBLE
                is Result.Success -> {
                    b.progressBar.visibility = View.GONE
                    vm.clearScanned()
                    val bundle = Bundle().apply {
                        putString("doc_no",      r.data.docNo)
                        putString("device_no",   r.data.deviceNo)
                        putString("emp_code",    r.data.empCode)
                        putString("emp_name",    r.data.employeeName)
                        putString("issue_time",  r.data.issueTime.takeLast(8).take(5))
                        putString("section",     vm.sectionId)
                    }
                    findNavController().navigate(R.id.action_issue_to_issue_confirm, bundle)
                }
                is Result.Error -> { b.progressBar.visibility = View.GONE; Toast.makeText(context, r.message, Toast.LENGTH_LONG).show() }
            }
        }

        b.btnBack.setOnClickListener { findNavController().popBackStack() }
    }

    override fun onActivityResult(req: Int, res: Int, data: Intent?) {
        val scan = IntentIntegrator.parseActivityResult(req, res, data)
        if (scan?.contents != null) vm.scanBarcode(scan.contents)
        else super.onActivityResult(req, res, data)
    }

    private fun updateShiftUI() {
        b.btnMo.isSelected = selectedShift == "MO"
        b.btnAf.isSelected = selectedShift == "AF"
        b.btnNt.isSelected = selectedShift == "NT"
    }

    override fun onDestroyView() { super.onDestroyView(); _b = null }
}


// ═══════════════════════════════════════════════════════════════════════════
// FILE: ui/issue/IssueConfirmFragment.kt   (Screen 13)
// ═══════════════════════════════════════════════════════════════════════════
package com.hht.mgmt.ui.issue

import android.os.Bundle
import android.view.*
import androidx.fragment.app.Fragment
import androidx.navigation.fragment.findNavController
import com.hht.mgmt.R
import com.hht.mgmt.databinding.FragmentIssueConfirmBinding

class IssueConfirmFragment : Fragment() {
    private var _b: FragmentIssueConfirmBinding? = null
    private val b get() = _b!!

    override fun onCreateView(i: LayoutInflater, c: ViewGroup?, s: Bundle?) =
        FragmentIssueConfirmBinding.inflate(i, c, false).also { _b = it }.root

    override fun onViewCreated(v: View, s: Bundle?) {
        super.onViewCreated(v, s)
        val args = arguments
        b.tvDocNo.text      = args?.getString("doc_no") ?: ""
        b.tvDeviceNo.text   = args?.getString("device_no") ?: ""
        b.tvIssuedTo.text   = args?.getString("emp_code") ?: ""
        b.tvTime.text       = args?.getString("issue_time") ?: ""
        b.tvSection.text    = args?.getString("section") ?: ""

        b.btnIssueAnother.setOnClickListener { findNavController().popBackStack() }
        b.btnHome.setOnClickListener { findNavController().navigate(R.id.action_issue_confirm_to_tl_home) }
    }

    override fun onDestroyView() { super.onDestroyView(); _b = null }
}


// ═══════════════════════════════════════════════════════════════════════════
// FILE: ui/returnhht/TlEmpReturnFragment.kt   (Screen 14)
// ═══════════════════════════════════════════════════════════════════════════
package com.hht.mgmt.ui.returnhht

import android.content.Intent
import android.os.Bundle
import android.view.*
import android.widget.Toast
import androidx.fragment.app.Fragment
import androidx.fragment.app.viewModels
import androidx.navigation.fragment.findNavController
import com.google.zxing.integration.android.IntentIntegrator
import com.hht.mgmt.R
import com.hht.mgmt.databinding.FragmentTlEmpReturnBinding
import com.hht.mgmt.repository.Result
import com.hht.mgmt.viewmodel.ReturnViewModel
import com.hht.mgmt.viewmodel.VmFactory

class TlEmpReturnFragment : Fragment() {
    private var _b: FragmentTlEmpReturnBinding? = null
    private val b get() = _b!!
    private val vm: ReturnViewModel by viewModels { VmFactory(requireActivity().application) }
    private var selectedCondition = "OK"

    override fun onCreateView(i: LayoutInflater, c: ViewGroup?, s: Bundle?) =
        FragmentTlEmpReturnBinding.inflate(i, c, false).also { _b = it }.root

    override fun onViewCreated(v: View, s: Bundle?) {
        super.onViewCreated(v, s)

        b.btnScan.setOnClickListener {
            IntentIntegrator.forSupportFragment(this).apply {
                setPrompt("Scan HHT barcode"); setBeepEnabled(true); initiateScan()
            }
        }

        b.btnLookup.setOnClickListener {
            val no = b.etDeviceNo.text.toString().trim()
            if (no.isNotEmpty()) vm.lookupDevice(no)
        }

        vm.txInfo.observe(viewLifecycleOwner) { tx ->
            if (tx != null) {
                b.tvFoundBadge.text = "✓"
                b.tvFoundBadge.visibility = View.VISIBLE
                b.cardDeviceInfo.visibility = View.VISIBLE
                b.tvDeviceNo2.text   = tx.deviceNo
                b.tvEmpName.text     = tx.empName
                b.tvEmpCode.text     = "${tx.empCode} · ${tx.sectionName}"
                b.tvIssueTime.text   = tx.issueTime.takeLast(8).take(5)
                b.tvShift.text       = when (tx.shift) { "MO" -> "Morning"; "AF" -> "Afternoon"; else -> "Night" }
                // Duration
                try {
                    val sdf = java.text.SimpleDateFormat("yyyy-MM-dd HH:mm:ss", java.util.Locale.getDefault())
                    val issued = sdf.parse(tx.issueTime)
                    val now    = java.util.Date()
                    val diff   = ((now.time - issued!!.time) / 60000).toInt()
                    b.tvDuration.text = "${diff/60}h ${diff%60}m"
                } catch (_: Exception) { b.tvDuration.text = "" }
            }
        }

        b.btnConfirmReturn.setOnClickListener {
            val no = b.etDeviceNo.text.toString().trim()
            if (no.isEmpty()) { Toast.makeText(context, "Enter or scan device number", Toast.LENGTH_SHORT).show(); return@setOnClickListener }
            vm.confirmReturn(no, selectedCondition)
        }

        vm.returnResult.observe(viewLifecycleOwner) { r ->
            when (r) {
                is Result.Loading -> b.progressBar.visibility = View.VISIBLE
                is Result.Success -> {
                    b.progressBar.visibility = View.GONE
                    val bundle = Bundle().apply {
                        putString("doc_no",      r.data.docNo)
                        putString("device_no",   r.data.deviceNo)
                        putString("emp_name",    r.data.employeeName)
                        putString("section",     r.data.sectionId)
                        putString("condition",   r.data.condition)
                        putString("return_time", r.data.returnTime)
                    }
                    findNavController().navigate(R.id.action_emp_return_to_return_confirm, bundle)
                }
                is Result.Error -> { b.progressBar.visibility = View.GONE; Toast.makeText(context, r.message, Toast.LENGTH_LONG).show() }
            }
        }

        b.btnBack.setOnClickListener { findNavController().popBackStack() }
    }

    override fun onActivityResult(req: Int, res: Int, data: Intent?) {
        val scan = IntentIntegrator.parseActivityResult(req, res, data)
        if (scan?.contents != null) { b.etDeviceNo.setText(scan.contents); vm.lookupDevice(scan.contents) }
        else super.onActivityResult(req, res, data)
    }

    override fun onDestroyView() { super.onDestroyView(); _b = null }
}


// ═══════════════════════════════════════════════════════════════════════════
// FILE: ui/alerts/AlertsFragment.kt   (Screens 17-18)
// ═══════════════════════════════════════════════════════════════════════════
package com.hht.mgmt.ui.alerts

import android.os.Bundle
import android.view.*
import androidx.fragment.app.Fragment
import androidx.fragment.app.viewModels
import androidx.recyclerview.widget.LinearLayoutManager
import com.google.android.material.tabs.TabLayout
import com.hht.mgmt.R
import com.hht.mgmt.databinding.FragmentAlertsBinding
import com.hht.mgmt.databinding.ItemAlertBinding
import com.hht.mgmt.model.Alert
import com.hht.mgmt.repository.Result
import com.hht.mgmt.viewmodel.AlertsViewModel
import com.hht.mgmt.viewmodel.VmFactory

class AlertsFragment : Fragment() {
    private var _b: FragmentAlertsBinding? = null
    private val b get() = _b!!
    private val vm: AlertsViewModel by viewModels { VmFactory(requireActivity().application) }
    private lateinit var adapter: AlertAdapter
    private var currentTab = "CRITICAL"

    override fun onCreateView(i: LayoutInflater, c: ViewGroup?, s: Bundle?) =
        FragmentAlertsBinding.inflate(i, c, false).also { _b = it }.root

    override fun onViewCreated(v: View, s: Bundle?) {
        super.onViewCreated(v, s)
        adapter = AlertAdapter { alertId -> vm.resolve(alertId) }
        b.rvAlerts.adapter = adapter
        b.rvAlerts.layoutManager = LinearLayoutManager(context)

        vm.load("CRITICAL")

        vm.summary.observe(viewLifecycleOwner) { s ->
            b.tvCritCount.text = (s?.critical ?: 0).toString()
            b.tvWarnCount.text = (s?.warning ?: 0).toString()
            b.tvInfoCount.text = (s?.info ?: 0).toString()
            b.tvDoneCount.text = (s?.resolved ?: 0).toString()
        }

        vm.alerts.observe(viewLifecycleOwner) { r ->
            when (r) {
                is Result.Loading -> b.shimmer.startShimmer()
                is Result.Success -> { b.shimmer.stopShimmer(); b.shimmer.visibility = View.GONE; adapter.submit(r.data) }
                is Result.Error   -> { b.shimmer.stopShimmer() }
            }
        }

        b.tabLayout.addOnTabSelectedListener(object : TabLayout.OnTabSelectedListener {
            override fun onTabSelected(tab: TabLayout.Tab) {
                currentTab = when (tab.position) {
                    0 -> "CRITICAL"; 1 -> "WARNING"; 2 -> "INFO"; else -> "DONE"
                }
                if (currentTab == "DONE") vm.load(null, 1)
                else vm.load(currentTab)
            }
            override fun onTabUnselected(tab: TabLayout.Tab?) {}
            override fun onTabReselected(tab: TabLayout.Tab?) {}
        })

        b.swipeRefresh.setOnRefreshListener {
            if (currentTab == "DONE") vm.load(null, 1) else vm.load(currentTab)
            b.swipeRefresh.isRefreshing = false
        }
    }

    override fun onDestroyView() { super.onDestroyView(); _b = null }
}

class AlertAdapter(private val onResolve: (String) -> Unit) :
    androidx.recyclerview.widget.RecyclerView.Adapter<AlertAdapter.VH>() {

    private var items: List<Alert> = emptyList()
    fun submit(list: List<Alert>) { items = list; notifyDataSetChanged() }

    inner class VH(val b: ItemAlertBinding) :
        androidx.recyclerview.widget.RecyclerView.ViewHolder(b.root)

    override fun onCreateViewHolder(p: ViewGroup, t: Int) =
        VH(ItemAlertBinding.inflate(LayoutInflater.from(p.context), p, false))

    override fun getItemCount() = items.size

    override fun onBindViewHolder(h: VH, pos: Int) {
        val alert = items[pos]
        val emoji = when (alert.type) { "CRITICAL" -> "🚨"; "WARNING" -> "⚠️"; else -> "ℹ️" }
        val color = when (alert.type) {
            "CRITICAL" -> android.graphics.Color.parseColor("#FF4757")
            "WARNING"  -> android.graphics.Color.parseColor("#FFB800")
            else       -> android.graphics.Color.parseColor("#00D4FF")
        }
        h.b.tvIcon.text    = emoji
        h.b.tvTitle.text   = alert.title
        h.b.tvMessage.text = alert.message
        h.b.tvTime.text    = alert.createdAt.takeLast(8).take(5)
        h.b.tvType.text    = alert.type
        h.b.tvType.setTextColor(color)
        if (alert.resolved == 0) {
            h.b.btnResolve.visibility = View.VISIBLE
            h.b.btnResolve.setOnClickListener { onResolve(alert.id) }
        } else {
            h.b.btnResolve.visibility = View.GONE
        }
    }
}

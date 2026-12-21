package com.hht.mgmt.ui.issue

import android.content.Intent
import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.AdapterView
import android.widget.ArrayAdapter
import android.widget.Toast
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
import java.util.Date
import java.util.Locale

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
                    b.tvDeviceAvailBadge.text = when (r.data.location) {
                        "TL_POOL"       -> "● READY (YOUR POOL)"
                        "WITH_EMPLOYEE" -> "● WITH EMPLOYEE"
                        else            -> "● ${r.data.status}"
                    }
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
                null -> b.progressBar.visibility = View.GONE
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
                    vm.issueResultHandled()   // don't replay when coming back to this screen
                    findNavController().navigate(R.id.action_issue_to_issue_confirm, bundle)
                }
                is Result.Queued -> {
                    // Server unreachable: stored in the offline queue, no doc number yet
                    b.progressBar.visibility = View.GONE
                    Toast.makeText(context, r.message, Toast.LENGTH_LONG).show()
                    vm.issueResultHandled()
                    vm.clearScanned()
                    resetDevice()
                }
                is Result.Error -> {
                    b.progressBar.visibility = View.GONE
                    Toast.makeText(context, r.message, Toast.LENGTH_LONG).show()
                    vm.issueResultHandled()
                }
            }
        }

        b.btnBack.setOnClickListener { findNavController().popBackStack() }
    }

    override fun onActivityResult(req: Int, res: Int, data: Intent?) {
        val scan = IntentIntegrator.parseActivityResult(req, res, data)
        if (scan?.contents != null) vm.scanBarcode(scan.contents)
        else super.onActivityResult(req, res, data)
    }

    private fun resetDevice() {
        selectedDeviceId = ""
        b.etDeviceNo.setText("")
        b.tvDeviceAvailBadge.visibility = View.GONE
    }

    private fun updateShiftUI() {
        b.btnMo.isSelected = selectedShift == "MO"
        b.btnAf.isSelected = selectedShift == "AF"
        b.btnNt.isSelected = selectedShift == "NT"
    }

    override fun onDestroyView() { super.onDestroyView(); _b = null }
}

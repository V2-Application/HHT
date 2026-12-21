package com.hht.mgmt.ui.returnhht

import android.content.Intent
import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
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
            if (tx == null) {
                b.tvFoundBadge.visibility = View.GONE
                b.cardDeviceInfo.visibility = View.GONE
            } else {
                b.tvFoundBadge.text = "✓"
                b.tvFoundBadge.visibility = View.VISIBLE
                b.cardDeviceInfo.visibility = View.VISIBLE
                b.tvEmpAvatar.text   = tx.empName.split(" ").filter { it.isNotBlank() }
                    .take(2).joinToString("") { it.take(1).uppercase() }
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
                } catch (ignored: Exception) { b.tvDuration.text = "" }
            }
        }

        b.btnConfirmReturn.setOnClickListener {
            val no = b.etDeviceNo.text.toString().trim()
            if (no.isEmpty()) { Toast.makeText(context, "Enter or scan device number", Toast.LENGTH_SHORT).show(); return@setOnClickListener }
            vm.confirmReturn(no, selectedCondition)
        }

        vm.returnResult.observe(viewLifecycleOwner) { r ->
            when (r) {
                null -> b.progressBar.visibility = View.GONE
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
                    vm.returnResultHandled()  // don't replay when coming back to this screen
                    findNavController().navigate(R.id.action_emp_return_to_return_confirm, bundle)
                }
                is Result.Queued -> {
                    // Server unreachable: stored in the offline queue, synced later
                    b.progressBar.visibility = View.GONE
                    Toast.makeText(context, r.message, Toast.LENGTH_LONG).show()
                    vm.returnResultHandled()
                    vm.clearTxInfo()
                    b.etDeviceNo.setText("")
                }
                is Result.Error -> {
                    b.progressBar.visibility = View.GONE
                    Toast.makeText(context, r.message, Toast.LENGTH_LONG).show()
                    vm.returnResultHandled()
                }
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

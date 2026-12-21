package com.hht.mgmt.ui.returnhht

import android.os.Bundle
import android.content.Intent
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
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
                is Result.Queued -> b.progressBar.visibility = View.GONE   // lookups are never queued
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
                null -> b.progressBar.visibility = View.GONE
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
                    vm.returnResultHandled()  // don't replay when coming back to this screen
                    findNavController().navigate(R.id.action_tl_return_to_return_confirm, bundle)
                }
                is Result.Error -> {
                    b.progressBar.visibility = View.GONE
                    Toast.makeText(context, r.message, Toast.LENGTH_LONG).show()
                    vm.returnResultHandled()
                }
                is Result.Queued -> {     // TL returns are not queued offline
                    b.progressBar.visibility = View.GONE
                    Toast.makeText(context, r.message, Toast.LENGTH_LONG).show()
                    vm.returnResultHandled()
                }
            }
        }

        b.btnViewOverview.setOnClickListener { findNavController().navigate(R.id.action_tl_return_to_bulk_overview) }
        b.btnBack.setOnClickListener { findNavController().popBackStack() }
    }

    override fun onActivityResult(req: Int, res: Int, data: Intent?) {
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

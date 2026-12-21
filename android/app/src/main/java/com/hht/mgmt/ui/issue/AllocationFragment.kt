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
                null -> b.progressBar.visibility = View.GONE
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
                    vm.allocResultHandled()   // don't replay when coming back to this screen
                    findNavController().navigate(R.id.action_allocation_to_alloc_confirm, bundle)
                }
                is Result.Error -> {
                    b.progressBar.visibility = View.GONE
                    Toast.makeText(context, r.message, Toast.LENGTH_LONG).show()
                    vm.allocResultHandled()
                }
                is Result.Queued -> {     // allocations are not queued offline
                    b.progressBar.visibility = View.GONE
                    Toast.makeText(context, r.message, Toast.LENGTH_LONG).show()
                    vm.allocResultHandled()
                }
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

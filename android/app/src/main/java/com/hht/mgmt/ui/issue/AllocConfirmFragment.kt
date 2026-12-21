package com.hht.mgmt.ui.issue

import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import androidx.fragment.app.Fragment
import androidx.navigation.fragment.findNavController
import com.hht.mgmt.R
import com.hht.mgmt.databinding.FragmentAllocConfirmBinding
import com.hht.mgmt.databinding.ItemConfirmRowBinding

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

        // The visible detail card is built from <include> rows; the tv* views above are hidden stubs.
        b.tvSubtitle.text = "${args?.getInt("qty") ?: 0} devices assigned"
        fillRow(b.rowDocNo,   "Doc No",  b.tvDocNo.text)
        fillRow(b.rowTlName,  "TL",      b.tvTlName.text)
        fillRow(b.rowSection, "Section", b.tvSection.text)
        fillRow(b.rowShift,   "Shift",   b.tvShift.text)
        fillRow(b.rowDevices, "Devices", b.tvDevices.text)
        fillRow(b.rowTime,    "Time",    b.tvTime.text)

        b.btnAllocateAnother.setOnClickListener { findNavController().popBackStack() }
        b.btnHome.setOnClickListener {
            findNavController().navigate(R.id.action_alloc_confirm_to_infra_home)
        }
    }

    private fun fillRow(row: ItemConfirmRowBinding, label: String, value: CharSequence) {
        row.tvLabel.text = label
        row.tvValue.text = value
    }

    override fun onDestroyView() { super.onDestroyView(); _b = null }
}

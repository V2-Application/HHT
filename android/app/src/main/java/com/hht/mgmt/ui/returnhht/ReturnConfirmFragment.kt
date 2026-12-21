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

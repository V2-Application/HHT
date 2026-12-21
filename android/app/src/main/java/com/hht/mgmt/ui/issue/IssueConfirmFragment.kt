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

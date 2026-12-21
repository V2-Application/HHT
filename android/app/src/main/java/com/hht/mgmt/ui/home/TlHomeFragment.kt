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

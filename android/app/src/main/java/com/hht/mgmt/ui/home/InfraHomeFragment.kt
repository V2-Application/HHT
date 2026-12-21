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

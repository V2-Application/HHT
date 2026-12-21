package com.hht.mgmt.ui.alerts

import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.Toast
import androidx.fragment.app.Fragment
import androidx.fragment.app.viewModels
import androidx.recyclerview.widget.LinearLayoutManager
import com.google.android.material.tabs.TabLayout
import com.hht.mgmt.databinding.FragmentAlertsBinding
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
                is Result.Error   -> {
                    b.shimmer.stopShimmer(); b.shimmer.visibility = View.GONE
                    Toast.makeText(context, r.message, Toast.LENGTH_SHORT).show()
                }
                is Result.Queued  -> { b.shimmer.stopShimmer(); b.shimmer.visibility = View.GONE }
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

package com.hht.mgmt.ui.dashboard

import android.os.Bundle
import android.view.*
import androidx.fragment.app.Fragment
import androidx.fragment.app.viewModels
import androidx.navigation.fragment.findNavController
import com.hht.mgmt.R
import com.hht.mgmt.databinding.FragmentInfraDashboardBinding
import com.hht.mgmt.repository.Result
import com.hht.mgmt.viewmodel.InfraHomeViewModel
import com.hht.mgmt.viewmodel.VmFactory

class InfraDashboardFragment : Fragment() {
    private var _b: FragmentInfraDashboardBinding? = null
    private val b get() = _b!!
    private val vm: InfraHomeViewModel by viewModels { VmFactory(requireActivity().application) }

    override fun onCreateView(i: LayoutInflater, c: ViewGroup?, s: Bundle?) =
        FragmentInfraDashboardBinding.inflate(i, c, false).also { _b = it }.root

    override fun onViewCreated(v: View, s: Bundle?) {
        super.onViewCreated(v, s)
        vm.load()

        vm.dashboard.observe(viewLifecycleOwner) { r ->
            if (r is Result.Success) {
                val d = r.data
                b.tvTotalHhts.text    = d.totalDevices.toString()
                b.tvIssuedToday.text  = d.issuedToday.toString()
                b.tvReturned.text     = d.returnedToday.toString()
                b.tvMissing.text      = d.missingToday.toString()
                b.tvUtilPct.text      = "${d.utilisationPct}%"
                b.tvReturnPct.text    = "${d.returnRatePct}%"
                b.progressIssued.progress  = d.utilisationPct.toInt()
                b.progressReturned.progress = d.returnRatePct.toInt()

                b.tvAlertBanner.visibility =
                    if (d.missingToday > 0) View.VISIBLE else View.GONE
                b.tvAlertBanner.text =
                    "⚠ ${d.missingToday} devices not returned — alert sent to TLs"

                // Populate by-section list
                b.sectionContainer.removeAllViews()
                d.bySection.forEach { sec ->
                    val row = layoutInflater.inflate(R.layout.item_section_stat, b.sectionContainer, false)
                    row.findViewById<android.widget.TextView>(R.id.tvSecName).text    = sec.name
                    row.findViewById<android.widget.TextView>(R.id.tvSecCounts).text =
                        "${sec.issued} issued · ${sec.returned} back"
                    b.sectionContainer.addView(row)
                }
            }
        }

        b.btnIssueStatus.setOnClickListener { findNavController().navigate(R.id.action_dash_to_status) }
        b.swipeRefresh.setOnRefreshListener { vm.load(); b.swipeRefresh.isRefreshing = false }
    }

    override fun onDestroyView() { super.onDestroyView(); _b = null }
}

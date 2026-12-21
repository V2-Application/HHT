package com.hht.mgmt.ui.returnhht

import android.os.Bundle
import android.view.*
import android.widget.ProgressBar
import android.widget.TextView
import androidx.fragment.app.Fragment
import androidx.fragment.app.viewModels
import androidx.navigation.fragment.findNavController
import com.hht.mgmt.R
import com.hht.mgmt.databinding.FragmentBulkReturnOverviewBinding
import com.hht.mgmt.model.TlReturnOverview
import com.hht.mgmt.repository.Result
import com.hht.mgmt.viewmodel.TlReturnViewModel
import com.hht.mgmt.viewmodel.VmFactory

class BulkReturnOverviewFragment : Fragment() {
    private var _b: FragmentBulkReturnOverviewBinding? = null
    private val b get() = _b!!
    private val vm: TlReturnViewModel by viewModels { VmFactory(requireActivity().application) }

    override fun onCreateView(i: LayoutInflater, c: ViewGroup?, s: Bundle?) =
        FragmentBulkReturnOverviewBinding.inflate(i, c, false).also { _b = it }.root

    override fun onViewCreated(v: View, s: Bundle?) {
        super.onViewCreated(v, s)
        vm.loadOverview()

        vm.overview.observe(viewLifecycleOwner) { r ->
            if (r is Result.Success) {
                b.listContainer.removeAllViews()
                val pending = r.data.count { it.pending > 0 }
                b.tvPendingBadge.text = "$pending PENDING"
                b.tvPendingBadge.visibility = if (pending > 0) View.VISIBLE else View.GONE

                r.data.forEach { item ->
                    val row = layoutInflater.inflate(R.layout.item_tl_return_row, b.listContainer, false)
                    row.findViewById<TextView>(R.id.tvTlName).text    = "${item.tlName} · ${item.sectionName} TL"
                    row.findViewById<TextView>(R.id.tvCounts).text    = "${item.returned}/${item.qty} returned · ${if (item.pending > 0) "${item.pending} pending" else ""}"
                    row.findViewById<TextView>(R.id.tvStatus).text    = item.status
                    val statusColor = when (item.status) {
                        "DONE"  -> android.graphics.Color.parseColor("#00FF94")
                        "ALERT" -> android.graphics.Color.parseColor("#FF4757")
                        else    -> android.graphics.Color.parseColor("#FFB800")
                    }
                    row.findViewById<TextView>(R.id.tvStatus).setTextColor(statusColor)
                    val pct = if (item.qty > 0) (item.returned * 100 / item.qty) else 0
                    row.findViewById<ProgressBar>(R.id.progressReturn).progress = pct
                    row.findViewById<ProgressBar>(R.id.progressReturn).progressTintList =
                        android.content.res.ColorStateList.valueOf(statusColor)
                    b.listContainer.addView(row)
                }
            }
        }

        b.btnScanNext.setOnClickListener { findNavController().navigate(R.id.action_bulk_overview_to_tl_return) }
        b.swipeRefresh.setOnRefreshListener { vm.loadOverview(); b.swipeRefresh.isRefreshing = false }
    }

    override fun onDestroyView() { super.onDestroyView(); _b = null }
}

package com.hht.mgmt.ui.status

import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.Toast
import androidx.fragment.app.Fragment
import androidx.fragment.app.viewModels
import androidx.recyclerview.widget.LinearLayoutManager
import com.hht.mgmt.databinding.FragmentStatusBinding
import com.hht.mgmt.repository.Result
import com.hht.mgmt.viewmodel.StatusViewModel
import com.hht.mgmt.viewmodel.VmFactory

class StatusFragment : Fragment() {
    private var _b: FragmentStatusBinding? = null
    private val b get() = _b!!
    private val vm: StatusViewModel by viewModels { VmFactory(requireActivity().application) }
    private lateinit var adapter: TransactionAdapter

    override fun onCreateView(i: LayoutInflater, c: ViewGroup?, s: Bundle?) =
        FragmentStatusBinding.inflate(i, c, false).also { _b = it }.root

    override fun onViewCreated(v: View, s: Bundle?) {
        super.onViewCreated(v, s)
        adapter = TransactionAdapter()
        b.rvTransactions.adapter = adapter
        b.rvTransactions.layoutManager = LinearLayoutManager(context)

        vm.load()

        vm.transactions.observe(viewLifecycleOwner) { r ->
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

        // Filter chips
        b.chipAll.setOnClickListener      { vm.load("ALL") }
        b.chipIssued.setOnClickListener   { vm.load("ISSUED") }
        b.chipReturned.setOnClickListener { vm.load("RETURNED") }
        b.chipMissing.setOnClickListener  { vm.load("MISSING") }

        b.swipeRefresh.setOnRefreshListener { vm.refresh(); b.swipeRefresh.isRefreshing = false }
    }

    override fun onDestroyView() { super.onDestroyView(); _b = null }
}

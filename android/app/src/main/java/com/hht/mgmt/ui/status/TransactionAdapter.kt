package com.hht.mgmt.ui.status

import android.graphics.Color
import android.view.LayoutInflater
import android.view.ViewGroup
import androidx.recyclerview.widget.RecyclerView
import com.hht.mgmt.databinding.ItemTransactionBinding
import com.hht.mgmt.model.Transaction

// RecyclerView Adapter for transactions (used by StatusFragment)
class TransactionAdapter : RecyclerView.Adapter<TransactionAdapter.VH>() {
    private var items: List<Transaction> = emptyList()

    @android.annotation.SuppressLint("NotifyDataSetChanged")
    fun submit(list: List<Transaction>) { items = list; notifyDataSetChanged() }

    inner class VH(val b: ItemTransactionBinding) : RecyclerView.ViewHolder(b.root)

    override fun onCreateViewHolder(p: ViewGroup, t: Int) =
        VH(ItemTransactionBinding.inflate(LayoutInflater.from(p.context), p, false))

    override fun getItemCount() = items.size

    override fun onBindViewHolder(h: VH, pos: Int) {
        val tx = items[pos]
        // tvDeviceNo is the badge container (LinearLayout); the text lives in tvDeviceLabel
        h.b.tvDeviceLabel.text = tx.deviceNo
        h.b.tvEmpName.text    = tx.empName
        h.b.tvIssueTime.text  = "${if (tx.returnTime != null) "Returned " else "Issued "} ${tx.issueTime.takeLast(8).take(5)} · ${tx.empCode}"
        val (label, color) = when (tx.status) {
            "ISSUED"   -> Pair("ISSUED",   Color.parseColor("#FFB800"))
            "RETURNED" -> Pair("DONE",     Color.parseColor("#00FF94"))
            "MISSING"  -> Pair("ALERT",    Color.parseColor("#FF4757"))
            else       -> Pair(tx.status,  Color.GRAY)
        }
        h.b.tvStatus.text = label
        h.b.tvStatus.setTextColor(color)
        h.b.tvDeviceLabel.setTextColor(when (tx.status) {
            "RETURNED" -> Color.parseColor("#00FF94")
            "MISSING"  -> Color.parseColor("#FF4757")
            else       -> Color.parseColor("#FFB800")
        })
    }
}

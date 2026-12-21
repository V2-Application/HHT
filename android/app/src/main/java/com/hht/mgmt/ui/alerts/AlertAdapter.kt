package com.hht.mgmt.ui.alerts

import android.graphics.Color
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import androidx.recyclerview.widget.RecyclerView
import com.hht.mgmt.databinding.ItemAlertBinding
import com.hht.mgmt.model.Alert

// RecyclerView Adapter for alerts (used by AlertsFragment)
class AlertAdapter(private val onResolve: (String) -> Unit) :
    RecyclerView.Adapter<AlertAdapter.VH>() {

    private var items: List<Alert> = emptyList()

    @android.annotation.SuppressLint("NotifyDataSetChanged")
    fun submit(list: List<Alert>) { items = list; notifyDataSetChanged() }

    inner class VH(val b: ItemAlertBinding) : RecyclerView.ViewHolder(b.root)

    override fun onCreateViewHolder(p: ViewGroup, t: Int) =
        VH(ItemAlertBinding.inflate(LayoutInflater.from(p.context), p, false))

    override fun getItemCount() = items.size

    override fun onBindViewHolder(h: VH, pos: Int) {
        val alert = items[pos]
        val emoji = when (alert.type) { "CRITICAL" -> "🚨"; "WARNING" -> "⚠️"; else -> "ℹ️" }
        val color = when (alert.type) {
            "CRITICAL" -> Color.parseColor("#FF4757")
            "WARNING"  -> Color.parseColor("#FFB800")
            else       -> Color.parseColor("#00D4FF")
        }
        h.b.tvIcon.text    = emoji
        h.b.tvTitle.text   = alert.title
        h.b.tvMessage.text = alert.message
        h.b.tvTime.text    = alert.createdAt.takeLast(8).take(5)
        h.b.tvType.text    = alert.type
        h.b.tvType.setTextColor(color)
        if (alert.resolved == 0) {
            h.b.btnResolve.visibility = View.VISIBLE
            h.b.btnResolve.setOnClickListener { onResolve(alert.id) }
        } else {
            h.b.btnResolve.visibility = View.GONE
        }
    }
}

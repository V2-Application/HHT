package com.hht.mgmt

import android.app.Application
import android.util.Log
import com.hht.mgmt.repository.HhtRepository
import com.hht.mgmt.util.NetworkConnectivityObserver
import com.hht.mgmt.util.NetworkStatus
import kotlinx.coroutines.*
import kotlinx.coroutines.flow.launchIn
import kotlinx.coroutines.flow.onEach

class HhtApplication : Application() {

    private val appScope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private lateinit var networkObserver: NetworkConnectivityObserver

    override fun onCreate() {
        super.onCreate()
        networkObserver = NetworkConnectivityObserver(this)

        // Auto-sync offline queue whenever connectivity is restored
        networkObserver.observe()
            .onEach { status ->
                if (status is NetworkStatus.Available) {
                    appScope.launch {
                        try {
                            val synced = HhtRepository(applicationContext).syncOfflineQueue()
                            if (synced > 0) Log.i("HHT_SYNC", "Auto-synced $synced offline ops")
                        } catch (e: Exception) {
                            Log.e("HHT_SYNC", "Auto-sync failed: ${e.message}")
                        }
                    }
                }
            }
            .launchIn(appScope)
    }

    override fun onTerminate() {
        super.onTerminate()
        appScope.cancel()
    }
}

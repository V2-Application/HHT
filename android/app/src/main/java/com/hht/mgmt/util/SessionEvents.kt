package com.hht.mgmt.util

import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.asSharedFlow

/**
 * App-wide session events. The OkHttp auth interceptor emits [expired] when the backend
 * answers HTTP 401 (JWT expired / invalid) for any endpoint other than login; MainActivity
 * collects it and sends the user back to the login screen with a cleared back stack.
 */
object SessionEvents {
    private val _expired = MutableSharedFlow<Unit>(extraBufferCapacity = 1)
    val expired: SharedFlow<Unit> = _expired.asSharedFlow()

    /** Thread-safe, non-suspending; safe to call from OkHttp's network threads. */
    fun notifyExpired() {
        _expired.tryEmit(Unit)
    }
}

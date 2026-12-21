package com.hht.mgmt

import android.os.Bundle
import android.widget.Toast
import androidx.appcompat.app.AppCompatActivity
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.lifecycleScope
import androidx.lifecycle.repeatOnLifecycle
import androidx.navigation.NavController
import androidx.navigation.NavOptions
import androidx.navigation.fragment.NavHostFragment
import com.hht.mgmt.databinding.ActivityMainBinding
import com.hht.mgmt.util.SessionEvents
import com.hht.mgmt.util.SessionManager
import kotlinx.coroutines.launch

class MainActivity : AppCompatActivity() {

    private lateinit var binding: ActivityMainBinding

    private val navController: NavController
        get() = (supportFragmentManager.findFragmentById(R.id.nav_host_fragment) as NavHostFragment).navController

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        binding = ActivityMainBinding.inflate(layoutInflater)
        setContentView(binding.root)
        setSupportActionBar(null)   // No toolbar — screens manage their own headers

        // Session expiry: RetrofitClient emits when the backend returns 401 (non-login call).
        lifecycleScope.launch {
            repeatOnLifecycle(Lifecycle.State.STARTED) {
                SessionEvents.expired.collect { goToLogin(showMessage = true) }
            }
        }
    }

    override fun onStart() {
        super.onStart()
        // Covers an expiry that happened while the activity was in the background
        // (the SharedFlow event is not replayed): no token any more → back to login.
        if (!SessionManager(this).isLoggedIn()) goToLogin(showMessage = false)
    }

    private fun goToLogin(showMessage: Boolean) {
        val nav = navController
        val current = nav.currentDestination ?: return      // graph not set yet
        if (current.id == R.id.loginFragment) return
        val options = NavOptions.Builder()
            .setPopUpTo(R.id.nav_graph, true)   // clear the whole back stack
            .build()
        nav.navigate(R.id.loginFragment, null, options)
        if (showMessage) {
            Toast.makeText(this, "Session expired – please log in again", Toast.LENGTH_LONG).show()
        }
    }

    override fun onSupportNavigateUp(): Boolean =
        navController.navigateUp() || super.onSupportNavigateUp()
}

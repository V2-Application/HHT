package com.hht.mgmt.ui.login

import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.Toast
import androidx.fragment.app.Fragment
import androidx.fragment.app.viewModels
import androidx.navigation.fragment.findNavController
import com.hht.mgmt.R
import com.hht.mgmt.databinding.FragmentLoginBinding
import com.hht.mgmt.repository.Result
import com.hht.mgmt.util.SessionManager
import com.hht.mgmt.viewmodel.LoginViewModel
import com.hht.mgmt.viewmodel.VmFactory

class LoginFragment : Fragment() {
    private var _b: FragmentLoginBinding? = null
    private val b get() = _b!!
    private val vm: LoginViewModel by viewModels { VmFactory(requireActivity().application) }

    override fun onCreateView(i: LayoutInflater, c: ViewGroup?, s: Bundle?): View {
        _b = FragmentLoginBinding.inflate(i, c, false); return b.root
    }

    override fun onViewCreated(v: View, s: Bundle?) {
        super.onViewCreated(v, s)
        // Auto-login if session exists
        val session = SessionManager(requireContext())
        if (session.isLoggedIn()) navigateHome(session.isInfraManager())

        b.btnLogin.setOnClickListener {
            val user = b.etUsername.text.toString().trim()
            val pass = b.etPassword.text.toString().trim()
            if (user.isEmpty() || pass.isEmpty()) {
                Toast.makeText(context, "Enter username and password", Toast.LENGTH_SHORT).show()
                return@setOnClickListener
            }
            vm.login(user, pass)
        }

        vm.loginState.observe(viewLifecycleOwner) { result ->
            when (result) {
                is Result.Loading -> { b.progressBar.visibility = View.VISIBLE; b.btnLogin.isEnabled = false }
                is Result.Success -> {
                    b.progressBar.visibility = View.GONE; b.btnLogin.isEnabled = true
                    navigateHome(result.data.user.role == "INFRA_MANAGER")
                }
                is Result.Error -> {
                    b.progressBar.visibility = View.GONE; b.btnLogin.isEnabled = true
                    Toast.makeText(context, result.message, Toast.LENGTH_LONG).show()
                }
                is Result.Queued -> {   // login is never queued offline
                    b.progressBar.visibility = View.GONE; b.btnLogin.isEnabled = true
                    Toast.makeText(context, result.message, Toast.LENGTH_LONG).show()
                }
            }
        }
    }

    private fun navigateHome(isInfra: Boolean) {
        if (isInfra) findNavController().navigate(R.id.action_login_to_infra_home)
        else         findNavController().navigate(R.id.action_login_to_tl_home)
    }

    override fun onDestroyView() { super.onDestroyView(); _b = null }
}

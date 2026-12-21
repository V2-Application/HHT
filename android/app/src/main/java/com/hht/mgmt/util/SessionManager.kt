package com.hht.mgmt.util

import android.content.Context
import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.*
import androidx.datastore.preferences.preferencesDataStore
import com.hht.mgmt.model.User
import com.google.gson.Gson
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking

private val Context.dataStore: DataStore<Preferences> by preferencesDataStore("hht_session")

class SessionManager(private val context: Context) {

    private val gson = Gson()

    companion object {
        val KEY_TOKEN    = stringPreferencesKey("token")
        val KEY_USER     = stringPreferencesKey("user_json")
        val KEY_ROLE     = stringPreferencesKey("role")
        val KEY_SECTION  = stringPreferencesKey("section_id")
    }

    fun saveSession(token: String, user: User) = runBlocking {
        context.dataStore.edit { prefs ->
            prefs[KEY_TOKEN]   = token
            prefs[KEY_USER]    = gson.toJson(user)
            prefs[KEY_ROLE]    = user.role
            prefs[KEY_SECTION] = user.sectionId ?: ""
        }
    }

    fun getToken(): String? = runBlocking {
        context.dataStore.data.first()[KEY_TOKEN]
    }

    fun getUser(): User? = runBlocking {
        val json = context.dataStore.data.first()[KEY_USER] ?: return@runBlocking null
        gson.fromJson(json, User::class.java)
    }

    fun getRole(): String = runBlocking {
        context.dataStore.data.first()[KEY_ROLE] ?: ""
    }

    fun getSectionId(): String = runBlocking {
        context.dataStore.data.first()[KEY_SECTION] ?: ""
    }

    fun isLoggedIn(): Boolean = getToken() != null

    fun isInfraManager(): Boolean = getRole() == "INFRA_MANAGER"

    fun clearSession() = runBlocking {
        context.dataStore.edit { it.clear() }
    }
}

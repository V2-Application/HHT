package com.hht.mgmt.api

import android.content.Context
import com.hht.mgmt.BuildConfig
import com.hht.mgmt.util.SessionEvents
import com.hht.mgmt.util.SessionManager
import okhttp3.Interceptor
import okhttp3.OkHttpClient
import okhttp3.logging.HttpLoggingInterceptor
import retrofit2.Retrofit
import retrofit2.converter.gson.GsonConverterFactory
import java.util.concurrent.TimeUnit

object RetrofitClient {

    private const val LOGIN_PATH = "api/auth/login"

    @Volatile private var retrofit: Retrofit? = null

    fun getInstance(context: Context): HhtApiService {
        if (retrofit == null) {
            val session = SessionManager(context.applicationContext)

            // Auth interceptor — attaches JWT to every request and handles session expiry:
            // a 401 from any endpoint other than login means the token expired / is invalid,
            // so the stored session is cleared and the UI is told to return to the login screen.
            val authInterceptor = Interceptor { chain ->
                val original = chain.request()
                val token = session.getToken()
                val req = if (token != null) {
                    original.newBuilder()
                        .header("Authorization", "Bearer $token")
                        .build()
                } else original
                val response = chain.proceed(req)
                val isLogin = original.url.encodedPath.endsWith(LOGIN_PATH)
                if (response.code == 401 && !isLogin) {
                    session.clearSession()
                    SessionEvents.notifyExpired()
                }
                response
            }

            val logging = HttpLoggingInterceptor().apply {
                level = if (BuildConfig.DEBUG)
                    HttpLoggingInterceptor.Level.BODY
                else
                    HttpLoggingInterceptor.Level.NONE
            }

            val client = OkHttpClient.Builder()
                .addInterceptor(authInterceptor)
                .addInterceptor(logging)
                .connectTimeout(30, TimeUnit.SECONDS)
                .readTimeout(30, TimeUnit.SECONDS)
                .writeTimeout(30, TimeUnit.SECONDS)
                .build()

            retrofit = Retrofit.Builder()
                .baseUrl(BuildConfig.BASE_URL + "/")
                .client(client)
                .addConverterFactory(GsonConverterFactory.create())
                .build()
        }
        return retrofit!!.create(HhtApiService::class.java)
    }
}

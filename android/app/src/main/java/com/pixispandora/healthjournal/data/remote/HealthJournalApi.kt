package com.pixispandora.healthjournal.data.remote

import com.squareup.moshi.Json
import com.squareup.moshi.Moshi
import com.squareup.moshi.kotlin.reflect.KotlinJsonAdapterFactory
import retrofit2.Retrofit
import retrofit2.converter.moshi.MoshiConverterFactory
import retrofit2.http.Body
import retrofit2.http.POST

data class AnonymousAccountRequest(
    @Json(name = "installation_id") val installationId: String,
    @Json(name = "installation_secret") val installationSecret: String,
    @Json(name = "device_name") val deviceName: String?,
)

data class SessionResponse(
    @Json(name = "account_id") val accountId: String,
    @Json(name = "device_id") val deviceId: String,
    @Json(name = "session_id") val sessionId: String,
    @Json(name = "access_token") val accessToken: String,
    @Json(name = "refresh_token") val refreshToken: String,
    @Json(name = "token_type") val tokenType: String,
    @Json(name = "expires_in") val expiresIn: Long,
)

data class RefreshRequest(
    @Json(name = "refresh_token") val refreshToken: String,
)

interface HealthJournalApi {
    @POST("accounts/anonymous")
    suspend fun createOrResumeAnonymousAccount(
        @Body request: AnonymousAccountRequest,
    ): SessionResponse

    @POST("auth/refresh")
    suspend fun refreshSession(@Body request: RefreshRequest): SessionResponse

    companion object {
        fun create(baseUrl: String): HealthJournalApi {
            require(baseUrl.startsWith("https://") || baseUrl.startsWith("http://10.0.2.2")) {
                "API URL must use HTTPS (HTTP is allowed only for the Android emulator host)"
            }
            require(baseUrl.endsWith("/")) { "API base URL must end with '/'" }
            val moshi = Moshi.Builder().add(KotlinJsonAdapterFactory()).build()
            return Retrofit.Builder()
                .baseUrl(baseUrl)
                .addConverterFactory(MoshiConverterFactory.create(moshi))
                .build()
                .create(HealthJournalApi::class.java)
        }
    }
}

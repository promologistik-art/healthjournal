package com.pixispandora.healthjournal.data.remote

import com.squareup.moshi.Json
import com.squareup.moshi.Moshi
import com.squareup.moshi.kotlin.reflect.KotlinJsonAdapterFactory
import retrofit2.Retrofit
import retrofit2.converter.moshi.MoshiConverterFactory
import retrofit2.http.Body
import retrofit2.http.GET
import retrofit2.http.Header
import retrofit2.http.POST
import retrofit2.http.Path
import retrofit2.http.Query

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

data class TelegramLoginData(
    val id: Long,
    @Json(name = "first_name") val firstName: String,
    @Json(name = "last_name") val lastName: String? = null,
    val username: String? = null,
    @Json(name = "photo_url") val photoUrl: String? = null,
    @Json(name = "auth_date") val authDate: Long,
    val hash: String,
)

data class TelegramLoginConfig(
    val enabled: Boolean,
    @Json(name = "bot_username") val botUsername: String?,
)

data class TelegramRecoveryRequest(
    val id: Long,
    @Json(name = "first_name") val firstName: String,
    @Json(name = "last_name") val lastName: String? = null,
    val username: String? = null,
    @Json(name = "photo_url") val photoUrl: String? = null,
    @Json(name = "auth_date") val authDate: Long,
    val hash: String,
    @Json(name = "installation_id") val installationId: String,
    @Json(name = "installation_secret") val installationSecret: String,
    @Json(name = "device_name") val deviceName: String?,
)

data class SyncMutation(
    @Json(name = "operation_id") val operationId: String,
    @Json(name = "entity_type") val entityType: String,
    @Json(name = "entity_id") val entityId: String,
    val operation: String,
    @Json(name = "base_revision") val baseRevision: Long?,
    val payload: Map<String, Any?>,
)

data class SyncPushRequest(val mutations: List<SyncMutation>)

data class SyncMutationResult(
    @Json(name = "operation_id") val operationId: String,
    val status: String,
    val revision: Long? = null,
    @Json(name = "conflict_id") val conflictId: String? = null,
    @Json(name = "server_revision") val serverRevision: Long? = null,
    @Json(name = "server_data") val serverData: Map<String, Any?>? = null,
)

data class SyncConflictResolveRequest(val resolution: String)

data class SyncConflictResolveResponse(
    val status: String,
    val resolution: String,
    @Json(name = "entity_type") val entityType: String,
    @Json(name = "entity_id") val entityId: String,
    val revision: Long,
    val data: Map<String, Any?>?,
)

data class SyncPushResponse(val results: List<SyncMutationResult>)

data class SyncChange(
    val sequence: Long,
    @Json(name = "entity_type") val entityType: String,
    @Json(name = "entity_id") val entityId: String,
    val revision: Long,
    val operation: String,
    val data: Map<String, Any?>?,
)

data class SyncPullResponse(
    val changes: List<SyncChange>,
    @Json(name = "next_sequence") val nextSequence: Long,
    @Json(name = "has_more") val hasMore: Boolean,
)

data class SyncAckRequest(val sequence: Long)

interface HealthJournalApi {
    @POST("accounts/anonymous")
    suspend fun createOrResumeAnonymousAccount(
        @Body request: AnonymousAccountRequest,
    ): SessionResponse

    @POST("auth/refresh")
    suspend fun refreshSession(@Body request: RefreshRequest): SessionResponse

    @GET("identities/telegram/config")
    suspend fun telegramLoginConfig(): TelegramLoginConfig

    @POST("identities/telegram/link")
    suspend fun linkTelegramIdentity(
        @Header("Authorization") authorization: String,
        @Body request: TelegramLoginData,
    ): Map<String, String>

    @POST("identities/telegram/recover")
    suspend fun recoverTelegramAccount(
        @Body request: TelegramRecoveryRequest,
    ): SessionResponse

    @POST("sync/push")
    suspend fun pushMutations(
        @Header("Authorization") authorization: String,
        @Body request: SyncPushRequest,
    ): SyncPushResponse

    @GET("sync/pull")
    suspend fun pullChanges(
        @Header("Authorization") authorization: String,
        @Query("after_sequence") afterSequence: Long,
        @Query("limit") limit: Int = 200,
    ): SyncPullResponse

    @POST("sync/conflicts/{conflictId}/resolve")
    suspend fun resolveConflict(
        @Header("Authorization") authorization: String,
        @Path("conflictId") conflictId: String,
        @Body request: SyncConflictResolveRequest,
    ): SyncConflictResolveResponse

    @POST("sync/ack")
    suspend fun acknowledgeChanges(
        @Header("Authorization") authorization: String,
        @Body request: SyncAckRequest,
    ): Map<String, Long>

    companion object {
        fun create(baseUrl: String): HealthJournalApi {
            val parsedUrl = android.net.Uri.parse(baseUrl)
            require(
                parsedUrl.scheme == "https" ||
                    (parsedUrl.scheme == "http" && parsedUrl.host == "10.0.2.2")
            ) {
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

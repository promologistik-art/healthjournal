package com.pixispandora.healthjournal.data.auth

import android.content.Context
import android.os.Build
import com.pixispandora.healthjournal.data.remote.AnonymousAccountRequest
import com.pixispandora.healthjournal.data.remote.HealthJournalApi
import com.pixispandora.healthjournal.data.remote.RefreshRequest
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

class AccountBootstrapper(context: Context, private val api: HealthJournalApi) {
    private val credentials = InstallationCredentials(context)

    suspend fun ensureAnonymousAccount(): StoredSession = withContext(Dispatchers.IO) {
        val existing = credentials.loadSession()
        if (existing != null) {
            val refreshed = runCatching {
                api.refreshSession(RefreshRequest(existing.refreshToken))
            }.getOrNull()
            if (refreshed != null) {
                return@withContext refreshed.toStoredSession().also(credentials::saveSession)
            }
        }

        val identity = credentials.loadOrCreateInstallationIdentity()
        api.createOrResumeAnonymousAccount(
            AnonymousAccountRequest(
                installationId = identity.installationId,
                installationSecret = identity.installationSecret,
                deviceName = "${Build.MANUFACTURER} ${Build.MODEL}".take(120),
            )
        ).toStoredSession().also(credentials::saveSession)
    }

    private fun com.pixispandora.healthjournal.data.remote.SessionResponse.toStoredSession() =
        StoredSession(
            accountId = accountId,
            deviceId = deviceId,
            accessToken = accessToken,
            refreshToken = refreshToken,
            expiresIn = expiresIn,
        )
}

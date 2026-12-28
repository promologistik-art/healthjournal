package com.pixispandora.healthjournal.data.auth

import android.content.Context
import android.os.Build
import com.pixispandora.healthjournal.data.remote.AnonymousAccountRequest
import com.pixispandora.healthjournal.data.remote.HealthJournalApi
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

class AccountBootstrapper(context: Context, private val api: HealthJournalApi) {
    private val credentials = InstallationCredentials(context)

    suspend fun ensureAnonymousAccount(): StoredSession = withContext(Dispatchers.IO) {
        credentials.loadSession()?.let { return@withContext it }
        val identity = credentials.loadOrCreateInstallationIdentity()
        val response = api.createOrResumeAnonymousAccount(
            AnonymousAccountRequest(
                installationId = identity.installationId,
                installationSecret = identity.installationSecret,
                deviceName = "${Build.MANUFACTURER} ${Build.MODEL}".take(120),
            )
        )
        StoredSession(
            accountId = response.accountId,
            deviceId = response.deviceId,
            accessToken = response.accessToken,
            refreshToken = response.refreshToken,
            expiresIn = response.expiresIn,
        ).also(credentials::saveSession)
    }
}

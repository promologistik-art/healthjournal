package com.pixispandora.healthjournal.data.auth

import android.content.Context
import android.os.Build
import com.pixispandora.healthjournal.data.remote.AnonymousAccountRequest
import com.pixispandora.healthjournal.data.remote.HealthJournalApi
import com.pixispandora.healthjournal.data.remote.RefreshRequest
import com.pixispandora.healthjournal.data.remote.TelegramLoginData
import com.pixispandora.healthjournal.data.remote.TelegramRecoveryRequest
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

    suspend fun linkTelegramIdentity(loginData: TelegramLoginData): Map<String, String> {
        val session = ensureAnonymousAccount()
        return withContext(Dispatchers.IO) {
            api.linkTelegramIdentity("Bearer ${session.accessToken}", loginData)
        }
    }

    suspend fun recoverWithTelegram(loginData: TelegramLoginData): StoredSession =
        withContext(Dispatchers.IO) {
            val installation = credentials.createNewInstallationIdentity()
            val recovered = api.recoverTelegramAccount(
                TelegramRecoveryRequest(
                    id = loginData.id,
                    firstName = loginData.firstName,
                    lastName = loginData.lastName,
                    username = loginData.username,
                    photoUrl = loginData.photoUrl,
                    authDate = loginData.authDate,
                    hash = loginData.hash,
                    installationId = installation.installationId,
                    installationSecret = installation.installationSecret,
                    deviceName = "${Build.MANUFACTURER} ${Build.MODEL}".take(120),
                )
            )
            credentials.saveInstallationIdentity(installation)
            recovered.toStoredSession().also(credentials::saveSession)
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

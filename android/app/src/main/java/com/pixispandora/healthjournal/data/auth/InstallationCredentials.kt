package com.pixispandora.healthjournal.data.auth

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import org.json.JSONObject
import java.security.KeyStore
import java.security.SecureRandom
import java.util.UUID
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

data class InstallationIdentity(
    val installationId: String,
    val installationSecret: String,
)

data class StoredSession(
    val accountId: String,
    val deviceId: String,
    val accessToken: String,
    val refreshToken: String,
    val expiresIn: Long,
)

class InstallationCredentials(context: Context) {
    private val preferences = context.applicationContext.getSharedPreferences(
        "healthjournal_secure_state", Context.MODE_PRIVATE
    )

    @Synchronized
    fun loadOrCreateInstallationIdentity(): InstallationIdentity {
        val installationId = preferences.getString("installation_id", null)
        val encryptedSecret = preferences.getString("installation_secret", null)
        if (installationId != null && encryptedSecret != null) {
            return InstallationIdentity(installationId, decrypt(encryptedSecret))
        }

        val id = UUID.randomUUID().toString()
        val randomSecret = ByteArray(32).also { SecureRandom().nextBytes(it) }
        val secret = Base64.encodeToString(randomSecret, Base64.NO_WRAP)
        check(preferences.edit()
            .putString("installation_id", id)
            .putString("installation_secret", encrypt(secret))
            .commit()) { "Unable to persist installation credentials" }
        randomSecret.fill(0)
        return InstallationIdentity(id, secret)
    }

    fun createNewInstallationIdentity(): InstallationIdentity {
        val id = UUID.randomUUID().toString()
        val randomSecret = ByteArray(32).also { SecureRandom().nextBytes(it) }
        val secret = Base64.encodeToString(randomSecret, Base64.NO_WRAP)
        randomSecret.fill(0)
        return InstallationIdentity(id, secret)
    }

    @Synchronized
    fun saveInstallationIdentity(identity: InstallationIdentity) {
        check(preferences.edit()
            .putString("installation_id", identity.installationId)
            .putString("installation_secret", encrypt(identity.installationSecret))
            .commit()) { "Unable to persist installation credentials" }
    }

    @Synchronized
    fun saveSession(session: StoredSession) {
        check(preferences.edit().putString("session", encrypt(sessionJson(session))).commit()) {
            "Unable to persist session"
        }
    }

    @Synchronized
    fun saveRecoveredAccount(identity: InstallationIdentity, session: StoredSession) {
        check(preferences.edit()
            .putString("installation_id", identity.installationId)
            .putString("installation_secret", encrypt(identity.installationSecret))
            .putString("session", encrypt(sessionJson(session)))
            .commit()) { "Unable to persist recovered account" }
    }

    private fun sessionJson(session: StoredSession): String = JSONObject().apply {
        put("account_id", session.accountId)
        put("device_id", session.deviceId)
        put("access_token", session.accessToken)
        put("refresh_token", session.refreshToken)
        put("expires_in", session.expiresIn)
    }.toString()

    @Synchronized
    fun loadSession(): StoredSession? {
        val encrypted = preferences.getString("session", null) ?: return null
        return runCatching {
            val json = JSONObject(decrypt(encrypted))
            StoredSession(
                accountId = json.getString("account_id"),
                deviceId = json.getString("device_id"),
                accessToken = json.getString("access_token"),
                refreshToken = json.getString("refresh_token"),
                expiresIn = json.getLong("expires_in"),
            )
        }.getOrNull()
    }

    @Synchronized
    fun clearSession() {
        check(preferences.edit().remove("session").commit()) { "Unable to clear session" }
    }

    private fun encrypt(value: String): String {
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.ENCRYPT_MODE, getOrCreateKey())
        val encrypted = cipher.doFinal(value.toByteArray(Charsets.UTF_8))
        val combined = cipher.iv + encrypted
        return Base64.encodeToString(combined, Base64.NO_WRAP)
    }

    private fun decrypt(value: String): String {
        val combined = Base64.decode(value, Base64.NO_WRAP)
        require(combined.size > GCM_IV_LENGTH) { "Invalid encrypted value" }
        val iv = combined.copyOfRange(0, GCM_IV_LENGTH)
        val encrypted = combined.copyOfRange(GCM_IV_LENGTH, combined.size)
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.DECRYPT_MODE, getOrCreateKey(), GCMParameterSpec(GCM_TAG_BITS, iv))
        return cipher.doFinal(encrypted).toString(Charsets.UTF_8)
    }

    private fun getOrCreateKey(): SecretKey {
        val keyStore = KeyStore.getInstance(ANDROID_KEY_STORE).apply { load(null) }
        (keyStore.getKey(KEY_ALIAS, null) as? SecretKey)?.let { return it }
        val generator = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, ANDROID_KEY_STORE)
        generator.init(
            KeyGenParameterSpec.Builder(
                KEY_ALIAS,
                KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT,
            )
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setRandomizedEncryptionRequired(true)
                .build()
        )
        return generator.generateKey()
    }

    private companion object {
        const val ANDROID_KEY_STORE = "AndroidKeyStore"
        const val KEY_ALIAS = "healthjournal.installation.v1"
        const val GCM_IV_LENGTH = 12
        const val GCM_TAG_BITS = 128
    }
}

package com.pixispandora.healthjournal.data.sync

import android.content.Context
import androidx.work.CoroutineWorker
import androidx.work.WorkerParameters
import com.pixispandora.healthjournal.BuildConfig
import com.pixispandora.healthjournal.data.auth.AccountBootstrapper
import com.pixispandora.healthjournal.data.local.HealthJournalDatabase
import com.pixispandora.healthjournal.data.local.MeasurementEntity
import com.pixispandora.healthjournal.data.local.MedicationEntity
import com.pixispandora.healthjournal.data.local.MedicationEntryEntity
import com.pixispandora.healthjournal.data.local.SyncConflictEntity
import com.pixispandora.healthjournal.data.remote.HealthJournalApi
import com.pixispandora.healthjournal.data.remote.SyncAckRequest
import com.pixispandora.healthjournal.data.remote.SyncMutation
import com.pixispandora.healthjournal.data.remote.SyncPushRequest
import org.json.JSONObject
import java.time.Instant
import kotlinx.coroutines.sync.withLock

class JournalSyncWorker(
    appContext: Context,
    params: WorkerParameters,
) : CoroutineWorker(appContext, params) {
    override suspend fun doWork(): Result {
        if (BuildConfig.API_BASE_URL.isBlank()) return Result.success()
        return runCatching { SyncLock.mutex.withLock { synchronize() } }.fold(
            onSuccess = { if (it) Result.success() else Result.retry() },
            onFailure = { Result.retry() },
        )
    }

    private suspend fun synchronize(): Boolean {
        val api = HealthJournalApi.create(BuildConfig.API_BASE_URL)
        val session = AccountBootstrapper(applicationContext, api).ensureAnonymousAccount()
        val authorization = "Bearer ${session.accessToken}"
        val dao = HealthJournalDatabase.get(applicationContext).journalDao()

        val pending = dao.pendingOperations()
        for (batch in pending.chunked(100)) {
            val request = SyncPushRequest(batch.map { operation ->
                SyncMutation(
                    operationId = operation.operationId,
                    entityType = operation.entityType,
                    entityId = operation.entityId,
                    operation = operation.operation,
                    baseRevision = operation.baseRevision,
                    payload = JSONObject(operation.payloadJson).toPrimitiveMap(),
                )
            })
            val response = api.pushMutations(authorization, request)
            val results = response.results.associateBy { it.operationId }
            for (operation in batch) {
                val result = results[operation.operationId] ?: return false
                when (result.status) {
                    "accepted", "duplicate", "not_found" -> {
                        dao.removeOperation(operation.operationId)
                        when (operation.entityType) {
                            "measurement" -> dao.markMeasurementSynced(
                                operation.entityId, result.revision ?: ((operation.baseRevision ?: 0) + 1),
                            )
                            "medication" -> dao.markMedicationSynced(operation.entityId)
                            "medication_entry" -> dao.markMedicationEntrySynced(
                                operation.entityId, result.revision ?: ((operation.baseRevision ?: 0) + 1),
                            )
                        }
                    }
                    "conflict" -> {
                        val conflictId = result.conflictId ?: return false
                        val serverRevision = result.serverRevision ?: 1L
                        val serverData = result.serverData ?: return false
                        dao.saveSyncConflict(
                            SyncConflictEntity(
                                conflictId = conflictId,
                                entityType = operation.entityType,
                                entityId = operation.entityId,
                                serverRevision = serverRevision,
                                clientPayloadJson = operation.payloadJson,
                                serverPayloadJson = JSONObject().apply {
                                    serverData.forEach { (key, value) -> put(key, value) }
                                }.toString(),
                                createdAt = System.currentTimeMillis(),
                            )
                        )
                        dao.removeOperation(operation.operationId)
                        applyChange(
                            dao, operation.entityType, operation.entityId,
                            serverRevision, "upsert", serverData,
                        )
                    }
                    else -> return false
                }
            }
        }

        val preferences = applicationContext.getSharedPreferences("healthjournal_sync", Context.MODE_PRIVATE)
        val cursorKey = "cursor_${session.accountId}"
        var cursor = preferences.getLong(cursorKey, 0L)
        repeat(20) {
            val page = api.pullChanges(authorization, cursor, 200)
            for (change in page.changes) {
                if (dao.hasPendingOperation(change.entityId)) return false
                applyChange(dao, change.entityType, change.entityId, change.revision, change.operation, change.data)
            }
            if (page.nextSequence > cursor) {
                api.acknowledgeChanges(authorization, SyncAckRequest(page.nextSequence))
                cursor = page.nextSequence
                check(preferences.edit().putLong(cursorKey, cursor).commit())
            }
            if (!page.hasMore) return true
        }
        return true
    }

    private suspend fun applyChange(
        dao: com.pixispandora.healthjournal.data.local.JournalDao,
        entityType: String,
        entityId: String,
        revision: Long,
        operation: String,
        data: Map<String, Any?>?,
    ) {
        if (operation == "delete" || data?.get("deleted_at") != null) {
            when (entityType) {
                "measurement" -> dao.applyMeasurementDeletion(entityId, revision)
                "medication" -> dao.applyMedicationDeletion(entityId)
                "medication_entry" -> dao.applyMedicationEntryDeletion(entityId, revision)
            }
            return
        }
        val values = data ?: return
        when (entityType) {
            "measurement" -> dao.putMeasurement(
                MeasurementEntity(
                    id = entityId,
                    kind = values["kind"].asText(),
                    measuredAt = values["measured_at"].asEpochMillis(),
                    comment = values["comment"] as? String,
                    systolic = values["systolic"].asIntOrNull(),
                    diastolic = values["diastolic"].asIntOrNull(),
                    pulse = values["pulse"].asIntOrNull(),
                    glucoseValue = values["value"].asDoubleOrNull(),
                    glucoseUnit = values["unit"] as? String,
                    glucoseContext = values["measurement_context"] as? String,
                    revision = revision,
                    deleted = false,
                    syncState = "synced",
                )
            )
            "medication" -> dao.putMedication(
                MedicationEntity(
                    id = entityId,
                    name = values["name"].asText(),
                    form = values["form"] as? String,
                    defaultDoseUnit = values["default_dose_unit"] as? String,
                    notes = values["notes"] as? String,
                    deleted = false,
                    syncState = "synced",
                )
            )
            "medication_entry" -> dao.putMedicationEntry(
                MedicationEntryEntity(
                    id = entityId,
                    medicationId = values["medication_id"].asText(),
                    medicationNameSnapshot = values["medication_name_snapshot"].asText(),
                    dose = values["dose"].asDoubleOrNull(),
                    doseUnit = values["dose_unit"] as? String,
                    takenAt = values["taken_at"].asEpochMillis(),
                    comment = values["comment"] as? String,
                    revision = revision,
                    deleted = false,
                    syncState = "synced",
                )
            )
        }
    }

    private fun JSONObject.toPrimitiveMap(): Map<String, Any?> {
        val result = mutableMapOf<String, Any?>()
        val iterator = keys()
        while (iterator.hasNext()) {
            val key = iterator.next()
            val value = opt(key)
            result[key] = if (value === JSONObject.NULL) null else value
        }
        return result
    }

    private fun Any?.asText(): String = this?.toString() ?: error("Required sync field is missing")
    private fun Any?.asIntOrNull(): Int? = (this as? Number)?.toInt()
    private fun Any?.asDoubleOrNull(): Double? = (this as? Number)?.toDouble()
    private fun Any?.asEpochMillis(): Long {
        val value = this ?: error("Required timestamp is missing")
        return when (value) {
            is Number -> value.toLong()
            else -> Instant.parse(value.toString()).toEpochMilli()
        }
    }
}

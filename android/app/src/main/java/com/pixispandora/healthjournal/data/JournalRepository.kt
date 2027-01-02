package com.pixispandora.healthjournal.data

import android.content.Context
import com.pixispandora.healthjournal.BuildConfig
import com.pixispandora.healthjournal.data.sync.SyncScheduler
import com.pixispandora.healthjournal.data.sync.SyncLock
import kotlinx.coroutines.sync.withLock
import com.pixispandora.healthjournal.data.local.JournalDao
import com.pixispandora.healthjournal.data.local.MeasurementEntity
import com.pixispandora.healthjournal.data.local.PendingOperationEntity
import com.pixispandora.healthjournal.data.local.MedicationEntity
import com.pixispandora.healthjournal.data.local.MedicationEntryEntity
import com.pixispandora.healthjournal.data.local.SyncConflictEntity
import com.pixispandora.healthjournal.data.auth.AccountBootstrapper
import com.pixispandora.healthjournal.data.remote.HealthJournalApi
import com.pixispandora.healthjournal.data.remote.SyncConflictResolveRequest
import kotlinx.coroutines.flow.Flow
import org.json.JSONObject
import java.util.UUID
import java.time.Instant

class JournalRepository(private val dao: JournalDao, private val appContext: Context) {
    fun measurements(): Flow<List<MeasurementEntity>> = dao.observeMeasurements()
    fun pressureMeasurements(): Flow<List<MeasurementEntity>> = dao.observeMeasurements("pressure")
    fun glucoseMeasurements(): Flow<List<MeasurementEntity>> = dao.observeMeasurements("glucose")
    fun medications(): Flow<List<MedicationEntity>> = dao.observeMedications()
    fun medicationEntries(): Flow<List<MedicationEntryEntity>> = dao.observeMedicationEntries()

    fun syncConflicts(): Flow<List<SyncConflictEntity>> = dao.observeSyncConflicts()

    suspend fun resolveSyncConflict(conflict: SyncConflictEntity, resolution: String) {
        SyncLock.mutex.withLock {
        require(resolution in setOf("keep_server", "keep_client"))
        require(BuildConfig.API_BASE_URL.isNotBlank()) { "Облачный API не настроен" }
        val api = HealthJournalApi.create(BuildConfig.API_BASE_URL)
        val session = AccountBootstrapper(appContext, api).ensureAnonymousAccount()
        val response = api.resolveConflict(
            authorization = "Bearer ${session.accessToken}",
            conflictId = conflict.conflictId,
            request = SyncConflictResolveRequest(resolution),
        )
        val data = response.data ?: error("Сервер не вернул актуальную запись")
        val deleted = data["deleted_at"] != null
        when (response.entityType) {
            "measurement" -> {
                if (deleted) {
                    dao.applyMeasurementDeletion(response.entityId, response.revision)
                } else {
                    dao.putMeasurement(
                        MeasurementEntity(
                            id = response.entityId,
                            kind = data["kind"].asText(),
                            measuredAt = data["measured_at"].asEpochMillis(),
                            comment = data["comment"] as? String,
                            systolic = data["systolic"].asIntOrNull(),
                            diastolic = data["diastolic"].asIntOrNull(),
                            pulse = data["pulse"].asIntOrNull(),
                            glucoseValue = data["value"].asDoubleOrNull(),
                            glucoseUnit = data["unit"] as? String,
                            glucoseContext = data["measurement_context"] as? String,
                            revision = response.revision,
                            deleted = false,
                            syncState = "synced",
                        )
                    )
                }
            }
            "medication" -> {
                if (deleted) {
                    dao.applyMedicationDeletion(response.entityId)
                } else {
                    dao.putMedication(
                        MedicationEntity(
                            id = response.entityId,
                            name = data["name"].asText(),
                            form = data["form"] as? String,
                            defaultDoseUnit = data["default_dose_unit"] as? String,
                            notes = data["notes"] as? String,
                            deleted = false,
                            syncState = "synced",
                        )
                    )
                }
            }
            "medication_entry" -> {
                if (deleted) {
                    dao.applyMedicationEntryDeletion(response.entityId, response.revision)
                } else {
                    dao.putMedicationEntry(
                        MedicationEntryEntity(
                            id = response.entityId,
                            medicationId = data["medication_id"].asText(),
                            medicationNameSnapshot = data["medication_name_snapshot"].asText(),
                            dose = data["dose"].asDoubleOrNull(),
                            doseUnit = data["dose_unit"] as? String,
                            takenAt = data["taken_at"].asEpochMillis(),
                            comment = data["comment"] as? String,
                            revision = response.revision,
                            deleted = false,
                            syncState = "synced",
                        )
                    )
                }
            }
        }
        dao.removeSyncConflict(conflict.conflictId)
        SyncScheduler.enqueue(appContext)
        }
    }

    private fun Any?.asText(): String = this?.toString() ?: error("Required sync field is missing")
    private fun Any?.asIntOrNull(): Int? = (this as? Number)?.toInt()
    private fun Any?.asDoubleOrNull(): Double? = (this as? Number)?.toDouble()
    private fun Any?.asEpochMillis(): Long = when (this) {
        is Number -> toLong()
        null -> error("Required timestamp is missing")
        else -> Instant.parse(toString()).toEpochMilli()
    }

    suspend fun savePressure(
        id: String = UUID.randomUUID().toString(),
        systolic: Int,
        diastolic: Int,
        pulse: Int?,
        measuredAt: Long,
        comment: String?,
    ) {
        SyncLock.mutex.withLock {
        require(systolic in 40..300 && diastolic in 20..200 && systolic > diastolic)
        require(pulse == null || pulse in 20..250)
        val item = MeasurementEntity(
            id = id, kind = "pressure", measuredAt = measuredAt, comment = comment,
            systolic = systolic, diastolic = diastolic, pulse = pulse,
        )
        val payload = JSONObject().apply {
            put("id", id); put("kind", "pressure"); put("measured_at", measuredAt)
            put("systolic", systolic); put("diastolic", diastolic)
            if (pulse != null) put("pulse", pulse)
            if (comment != null) put("comment", comment)
        }
        dao.saveMeasurement(item, operation("measurement", id, "upsert", payload, null))
        SyncScheduler.enqueue(appContext)
        }
    }

    suspend fun saveGlucose(
        id: String = UUID.randomUUID().toString(),
        value: Double,
        unit: String,
        measuredAt: Long,
        context: String?,
        comment: String?,
    ) {
        SyncLock.mutex.withLock {
        require(value.isFinite() && value > 0 && value <= 2000 && unit in setOf("mmol_l", "mg_dl"))
        val item = MeasurementEntity(
            id = id, kind = "glucose", measuredAt = measuredAt, comment = comment,
            glucoseValue = value, glucoseUnit = unit, glucoseContext = context,
        )
        val payload = JSONObject().apply {
            put("id", id); put("kind", "glucose"); put("measured_at", measuredAt)
            put("value", value); put("unit", unit)
            if (context != null) put("measurement_context", context)
            if (comment != null) put("comment", comment)
        }
        dao.saveMeasurement(item, operation("measurement", id, "upsert", payload, null))
        SyncScheduler.enqueue(appContext)
        }
    }

    suspend fun saveMedication(item: MedicationEntity) {
        SyncLock.mutex.withLock {
        val payload = JSONObject().apply {
            put("id", item.id); put("name", item.name)
            if (item.form != null) put("form", item.form)
            if (item.defaultDoseUnit != null) put("default_dose_unit", item.defaultDoseUnit)
            if (item.notes != null) put("notes", item.notes)
        }
        dao.saveMedication(item, operation("medication", item.id, "upsert", payload, null))
        SyncScheduler.enqueue(appContext)
        }
    }

    suspend fun saveMedicationEntry(item: MedicationEntryEntity) {
        SyncLock.mutex.withLock {
        val payload = JSONObject().apply {
            put("id", item.id); put("medication_id", item.medicationId)
            put("taken_at", item.takenAt); if (item.dose != null) put("dose", item.dose)
            if (item.doseUnit != null) put("dose_unit", item.doseUnit)
            if (item.comment != null) put("comment", item.comment)
        }
        dao.saveMedicationEntry(item, operation("medication_entry", item.id, "upsert", payload, null))
        SyncScheduler.enqueue(appContext)
        }
    }

    suspend fun deleteMeasurement(id: String) {
        SyncLock.mutex.withLock {
        val item = dao.getMeasurement(id) ?: return
        val payload = JSONObject().put("id", id).put("expected_revision", item.revision)
        if (dao.deleteMeasurementAndQueue(
            id, operation("measurement", id, "delete", payload, item.revision)
        )) SyncScheduler.enqueue(appContext)
        }
    }

    suspend fun deleteMedicationEntry(id: String) {
        SyncLock.mutex.withLock {
        val item = dao.getMedicationEntry(id) ?: return
        val payload = JSONObject().put("id", id).put("expected_revision", item.revision)
        if (dao.deleteMedicationEntryAndQueue(
            id, operation("medication_entry", id, "delete", payload, item.revision)
        )) SyncScheduler.enqueue(appContext)
        }
    }

    private fun operation(type: String, id: String, action: String, payload: JSONObject,
                          baseRevision: Long?) = PendingOperationEntity(
        operationId = UUID.randomUUID().toString(),
        entityType = type,
        entityId = id,
        operation = action,
        payloadJson = payload.toString(),
        baseRevision = baseRevision,
        createdAt = System.currentTimeMillis(),
    )
}

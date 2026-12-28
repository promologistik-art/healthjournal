package com.pixispandora.healthjournal.data

import android.content.Context
import com.pixispandora.healthjournal.data.sync.SyncScheduler
import com.pixispandora.healthjournal.data.local.JournalDao
import com.pixispandora.healthjournal.data.local.MeasurementEntity
import com.pixispandora.healthjournal.data.local.PendingOperationEntity
import com.pixispandora.healthjournal.data.local.MedicationEntity
import com.pixispandora.healthjournal.data.local.MedicationEntryEntity
import kotlinx.coroutines.flow.Flow
import org.json.JSONObject
import java.util.UUID

class JournalRepository(private val dao: JournalDao, private val appContext: Context) {
    fun measurements(): Flow<List<MeasurementEntity>> = dao.observeMeasurements()
    fun pressureMeasurements(): Flow<List<MeasurementEntity>> = dao.observeMeasurements("pressure")
    fun glucoseMeasurements(): Flow<List<MeasurementEntity>> = dao.observeMeasurements("glucose")
    fun medications(): Flow<List<MedicationEntity>> = dao.observeMedications()
    fun medicationEntries(): Flow<List<MedicationEntryEntity>> = dao.observeMedicationEntries()

    suspend fun savePressure(
        id: String = UUID.randomUUID().toString(),
        systolic: Int,
        diastolic: Int,
        pulse: Int?,
        measuredAt: Long,
        comment: String?,
    ) {
        require(systolic > diastolic)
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

    suspend fun saveGlucose(
        id: String = UUID.randomUUID().toString(),
        value: Double,
        unit: String,
        measuredAt: Long,
        context: String?,
        comment: String?,
    ) {
        require(value > 0 && unit in setOf("mmol_l", "mg_dl"))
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

    suspend fun saveMedication(item: MedicationEntity) {
        val payload = JSONObject().apply {
            put("id", item.id); put("name", item.name)
            if (item.form != null) put("form", item.form)
            if (item.defaultDoseUnit != null) put("default_dose_unit", item.defaultDoseUnit)
            if (item.notes != null) put("notes", item.notes)
        }
        dao.saveMedication(item, operation("medication", item.id, "upsert", payload, null))
        SyncScheduler.enqueue(appContext)
    }

    suspend fun saveMedicationEntry(item: MedicationEntryEntity) {
        val payload = JSONObject().apply {
            put("id", item.id); put("medication_id", item.medicationId)
            put("taken_at", item.takenAt); if (item.dose != null) put("dose", item.dose)
            if (item.doseUnit != null) put("dose_unit", item.doseUnit)
            if (item.comment != null) put("comment", item.comment)
        }
        dao.saveMedicationEntry(item, operation("medication_entry", item.id, "upsert", payload, null))
        SyncScheduler.enqueue(appContext)
    }

    suspend fun deleteMeasurement(id: String) {
        val item = dao.getMeasurement(id) ?: return
        val payload = JSONObject().put("id", id).put("expected_revision", item.revision)
        if (dao.deleteMeasurementAndQueue(
            id, operation("measurement", id, "delete", payload, item.revision)
        )) SyncScheduler.enqueue(appContext)
    }

    suspend fun deleteMedicationEntry(id: String) {
        val item = dao.getMedicationEntry(id) ?: return
        val payload = JSONObject().put("id", id).put("expected_revision", item.revision)
        if (dao.deleteMedicationEntryAndQueue(
            id, operation("medication_entry", id, "delete", payload, item.revision)
        )) SyncScheduler.enqueue(appContext)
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

package com.pixispandora.healthjournal.data.local

import androidx.room.Entity
import androidx.room.Index
import androidx.room.PrimaryKey

@Entity(tableName = "measurements", indices = [Index("measuredAt"), Index("kind")])
data class MeasurementEntity(
    @PrimaryKey val id: String,
    val kind: String,
    val measuredAt: Long,
    val comment: String?,
    val systolic: Int? = null,
    val diastolic: Int? = null,
    val pulse: Int? = null,
    val glucoseValue: Double? = null,
    val glucoseUnit: String? = null,
    val glucoseContext: String? = null,
    val revision: Long = 1,
    val deleted: Boolean = false,
    val syncState: String = "pending",
)

@Entity(tableName = "medications", indices = [Index("name")])
data class MedicationEntity(
    @PrimaryKey val id: String,
    val name: String,
    val form: String?,
    val defaultDoseUnit: String?,
    val notes: String?,
    val deleted: Boolean = false,
    val syncState: String = "pending",
)

@Entity(tableName = "medication_entries", indices = [Index("takenAt"), Index("medicationId")])
data class MedicationEntryEntity(
    @PrimaryKey val id: String,
    val medicationId: String,
    val medicationNameSnapshot: String,
    val dose: Double?,
    val doseUnit: String?,
    val takenAt: Long,
    val comment: String?,
    val revision: Long = 1,
    val deleted: Boolean = false,
    val syncState: String = "pending",
)

@Entity(tableName = "pending_operations", indices = [Index("createdAt")])
data class PendingOperationEntity(
    @PrimaryKey val operationId: String,
    val entityType: String,
    val entityId: String,
    val operation: String,
    val payloadJson: String,
    val baseRevision: Long?,
    val createdAt: Long,
)


@Entity(tableName = "sync_conflicts", indices = [Index("createdAt")])
data class SyncConflictEntity(
    @PrimaryKey val conflictId: String,
    val entityType: String,
    val entityId: String,
    val serverRevision: Long,
    val clientPayloadJson: String,
    val serverPayloadJson: String,
    val createdAt: Long,
)

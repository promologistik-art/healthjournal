package com.pixispandora.healthjournal.data.local

import androidx.room.Dao
import androidx.room.Insert
import androidx.room.OnConflictStrategy
import androidx.room.Query
import androidx.room.Transaction
import kotlinx.coroutines.flow.Flow

@Dao
interface JournalDao {
    @Query("SELECT * FROM measurements WHERE deleted = 0 ORDER BY measuredAt DESC")
    fun observeMeasurements(): Flow<List<MeasurementEntity>>

    @Query("SELECT * FROM measurements WHERE kind = :kind AND deleted = 0 ORDER BY measuredAt DESC")
    fun observeMeasurements(kind: String): Flow<List<MeasurementEntity>>

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun putMeasurement(item: MeasurementEntity)

    @Query("UPDATE measurements SET deleted = 1, syncState = 'pending', revision = revision + 1 WHERE id = :id")
    suspend fun markMeasurementDeleted(id: String)

    @Query("SELECT * FROM medications WHERE deleted = 0 ORDER BY name COLLATE NOCASE")
    fun observeMedications(): Flow<List<MedicationEntity>>

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun putMedication(item: MedicationEntity)

    @Transaction
    suspend fun saveMedication(item: MedicationEntity, operation: PendingOperationEntity) {
        putMedication(item)
        enqueue(operation)
    }

    @Query("SELECT * FROM medication_entries WHERE deleted = 0 ORDER BY takenAt DESC")
    fun observeMedicationEntries(): Flow<List<MedicationEntryEntity>>

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun putMedicationEntry(item: MedicationEntryEntity)

    @Query("UPDATE medication_entries SET deleted = 1, syncState = 'pending', revision = revision + 1 WHERE id = :id")
    suspend fun markMedicationEntryDeleted(id: String)

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun enqueue(operation: PendingOperationEntity)

    @Query("SELECT * FROM pending_operations ORDER BY createdAt")
    suspend fun pendingOperations(): List<PendingOperationEntity>

    @Query("DELETE FROM pending_operations WHERE operationId = :operationId")
    suspend fun removeOperation(operationId: String)

    @Transaction
    suspend fun saveMeasurement(item: MeasurementEntity, operation: PendingOperationEntity) {
        putMeasurement(item)
        enqueue(operation)
    }

    @Transaction
    suspend fun saveMedicationEntry(item: MedicationEntryEntity, operation: PendingOperationEntity) {
        putMedicationEntry(item)
        enqueue(operation)
    }
}

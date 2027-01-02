package com.pixispandora.healthjournal.data.local

import androidx.room.Dao
import androidx.room.Insert
import androidx.room.OnConflictStrategy
import androidx.room.Query
import androidx.room.Transaction
import kotlinx.coroutines.flow.Flow

data class AccountSwitchBlockers(
    val pendingOperations: Int,
    val syncConflicts: Int,
    val unsyncedRecords: Int,
)

@Dao
interface JournalDao {
    @Query("SELECT * FROM measurements WHERE deleted = 0 ORDER BY measuredAt DESC")
    fun observeMeasurements(): Flow<List<MeasurementEntity>>

    @Query("SELECT * FROM measurements WHERE kind = :kind AND deleted = 0 ORDER BY measuredAt DESC")
    fun observeMeasurements(kind: String): Flow<List<MeasurementEntity>>

    @Query("SELECT * FROM measurements WHERE id = :id AND deleted = 0 LIMIT 1")
    suspend fun getMeasurement(id: String): MeasurementEntity?

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun putMeasurement(item: MeasurementEntity)

    @Query("UPDATE measurements SET deleted = 1, syncState = 'pending', revision = revision + 1 WHERE id = :id AND deleted = 0")
    suspend fun setMeasurementDeleted(id: String): Int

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

    @Query("SELECT * FROM medication_entries WHERE id = :id AND deleted = 0 LIMIT 1")
    suspend fun getMedicationEntry(id: String): MedicationEntryEntity?

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun putMedicationEntry(item: MedicationEntryEntity)

    @Query("UPDATE medication_entries SET deleted = 1, syncState = 'pending', revision = revision + 1 WHERE id = :id AND deleted = 0")
    suspend fun setMedicationEntryDeleted(id: String): Int

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun enqueue(operation: PendingOperationEntity)

    @Query("SELECT * FROM sync_conflicts ORDER BY createdAt DESC")
    fun observeSyncConflicts(): Flow<List<SyncConflictEntity>>

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun saveSyncConflict(conflict: SyncConflictEntity)

    @Query("DELETE FROM sync_conflicts WHERE conflictId = :conflictId")
    suspend fun removeSyncConflict(conflictId: String)

    @Query("SELECT * FROM pending_operations ORDER BY createdAt, CASE entityType WHEN 'medication' THEN 0 ELSE 1 END")
    suspend fun pendingOperations(): List<PendingOperationEntity>

    @Query(
        "SELECT " +
            "(SELECT COUNT(*) FROM pending_operations) AS pendingOperations, " +
            "(SELECT COUNT(*) FROM sync_conflicts) AS syncConflicts, " +
            "((SELECT COUNT(*) FROM measurements WHERE syncState != 'synced') + " +
            "(SELECT COUNT(*) FROM medications WHERE syncState != 'synced') + " +
            "(SELECT COUNT(*) FROM medication_entries WHERE syncState != 'synced')) AS unsyncedRecords"
    )
    suspend fun accountSwitchBlockers(): AccountSwitchBlockers

    @Query("DELETE FROM measurements")
    suspend fun clearMeasurements()

    @Query("DELETE FROM medications")
    suspend fun clearMedications()

    @Query("DELETE FROM medication_entries")
    suspend fun clearMedicationEntries()

    @Query("DELETE FROM pending_operations")
    suspend fun clearPendingOperations()

    @Query("DELETE FROM sync_conflicts")
    suspend fun clearSyncConflicts()

    @Transaction
    suspend fun clearForAccountSwitch() {
        clearMeasurements()
        clearMedications()
        clearMedicationEntries()
        clearPendingOperations()
        clearSyncConflicts()
    }

    @Query("SELECT EXISTS(SELECT 1 FROM pending_operations WHERE entityId = :entityId)")
    suspend fun hasPendingOperation(entityId: String): Boolean

    @Query("UPDATE measurements SET revision = :revision, syncState = 'synced' WHERE id = :id")
    suspend fun markMeasurementSynced(id: String, revision: Long)

    @Query("UPDATE medications SET syncState = 'synced' WHERE id = :id")
    suspend fun markMedicationSynced(id: String)

    @Query("UPDATE medication_entries SET revision = :revision, syncState = 'synced' WHERE id = :id")
    suspend fun markMedicationEntrySynced(id: String, revision: Long)

    @Query("UPDATE measurements SET deleted = 1, syncState = 'synced', revision = :revision WHERE id = :id")
    suspend fun applyMeasurementDeletion(id: String, revision: Long)

    @Query("UPDATE medication_entries SET deleted = 1, syncState = 'synced', revision = :revision WHERE id = :id")
    suspend fun applyMedicationEntryDeletion(id: String, revision: Long)

    @Query("UPDATE medications SET deleted = 1, syncState = 'synced' WHERE id = :id")
    suspend fun applyMedicationDeletion(id: String)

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

    @Transaction
    suspend fun deleteMeasurementAndQueue(id: String, operation: PendingOperationEntity): Boolean {
        val changed = setMeasurementDeleted(id)
        if (changed == 1) enqueue(operation)
        return changed == 1
    }

    @Transaction
    suspend fun deleteMedicationEntryAndQueue(id: String, operation: PendingOperationEntity): Boolean {
        val changed = setMedicationEntryDeleted(id)
        if (changed == 1) enqueue(operation)
        return changed == 1
    }
}

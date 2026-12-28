package com.pixispandora.healthjournal.data.local

import android.content.Context
import androidx.room.Database
import androidx.room.Room
import androidx.room.RoomDatabase

@Database(
    entities = [
        MeasurementEntity::class,
        MedicationEntity::class,
        MedicationEntryEntity::class,
        PendingOperationEntity::class,
    ],
    version = 1,
    exportSchema = false,
)
abstract class HealthJournalDatabase : RoomDatabase() {
    abstract fun journalDao(): JournalDao

    companion object {
        @Volatile private var instance: HealthJournalDatabase? = null

        fun get(context: Context): HealthJournalDatabase =
            instance ?: synchronized(this) {
                instance ?: Room.databaseBuilder(
                    context.applicationContext,
                    HealthJournalDatabase::class.java,
                    "healthjournal.db",
                ).build().also { instance = it }
            }
    }
}

package com.pixispandora.healthjournal.data.local

import android.content.Context
import androidx.room.Database
import androidx.room.Room
import androidx.room.RoomDatabase
import androidx.room.migration.Migration
import androidx.sqlite.db.SupportSQLiteDatabase

@Database(
    entities = [
        MeasurementEntity::class,
        MedicationEntity::class,
        MedicationEntryEntity::class,
        PendingOperationEntity::class,
        SyncConflictEntity::class,
    ],
    version = 2,
    exportSchema = false,
)
abstract class HealthJournalDatabase : RoomDatabase() {
    abstract fun journalDao(): JournalDao

    companion object {
        private val MIGRATION_1_2 = object : Migration(1, 2) {
            override fun migrate(db: SupportSQLiteDatabase) {
                db.execSQL(
                    "CREATE TABLE IF NOT EXISTS sync_conflicts (" +
                        "conflictId TEXT NOT NULL PRIMARY KEY, " +
                        "entityType TEXT NOT NULL, entityId TEXT NOT NULL, " +
                        "serverRevision INTEGER NOT NULL, clientPayloadJson TEXT NOT NULL, " +
                        "serverPayloadJson TEXT NOT NULL, createdAt INTEGER NOT NULL)"
                )
                db.execSQL(
                    "CREATE INDEX IF NOT EXISTS index_sync_conflicts_createdAt " +
                        "ON sync_conflicts(createdAt)"
                )
            }
        }

        @Volatile private var instance: HealthJournalDatabase? = null

        fun get(context: Context): HealthJournalDatabase =
            instance ?: synchronized(this) {
                instance ?: Room.databaseBuilder(
                    context.applicationContext,
                    HealthJournalDatabase::class.java,
                    "healthjournal.db",
                ).addMigrations(MIGRATION_1_2).build().also { instance = it }
            }
    }
}

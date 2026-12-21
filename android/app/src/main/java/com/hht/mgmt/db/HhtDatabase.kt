package com.hht.mgmt.db

import android.content.Context
import androidx.room.*
import com.hht.mgmt.model.OfflineOp
import kotlinx.coroutines.flow.Flow

// ── DAO ───────────────────────────────────────────────────────────────────────
@Dao
interface OfflineQueueDao {

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun insert(op: OfflineOp): Long

    /** Ops still waiting to be sent (not synced, not permanently failed). */
    @Query("SELECT * FROM offline_queue WHERE synced = 0 AND failed = 0 ORDER BY createdAt ASC")
    fun getPending(): Flow<List<OfflineOp>>

    @Query("SELECT * FROM offline_queue WHERE synced = 0 AND failed = 0 ORDER BY createdAt ASC")
    suspend fun getPendingSync(): List<OfflineOp>

    @Query("UPDATE offline_queue SET synced = 1 WHERE id = :id")
    suspend fun markSynced(id: Int)

    /** Business rejection (4xx) – keep the row for audit but stop retrying it. */
    @Query("UPDATE offline_queue SET failed = 1, error = :error WHERE id = :id")
    suspend fun markFailed(id: Int, error: String)

    @Query("SELECT * FROM offline_queue WHERE failed = 1 ORDER BY createdAt DESC")
    fun getFailed(): Flow<List<OfflineOp>>

    @Query("DELETE FROM offline_queue WHERE synced = 1")
    suspend fun clearSynced()

    @Query("SELECT COUNT(*) FROM offline_queue WHERE synced = 0 AND failed = 0")
    fun pendingCount(): Flow<Int>
}

// ── Database ──────────────────────────────────────────────────────────────────
@Database(entities = [OfflineOp::class], version = 2, exportSchema = false)
abstract class HhtDatabase : RoomDatabase() {

    abstract fun offlineQueueDao(): OfflineQueueDao

    companion object {
        @Volatile private var INSTANCE: HhtDatabase? = null

        fun getInstance(context: Context): HhtDatabase =
            INSTANCE ?: synchronized(this) {
                INSTANCE ?: Room.databaseBuilder(
                    context.applicationContext,
                    HhtDatabase::class.java,
                    "hht_offline.db"
                ).fallbackToDestructiveMigration().build().also { INSTANCE = it }
            }
    }
}

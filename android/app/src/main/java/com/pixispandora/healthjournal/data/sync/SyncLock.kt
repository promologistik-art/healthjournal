package com.pixispandora.healthjournal.data.sync

import kotlinx.coroutines.sync.Mutex

/**
 * Serializes background synchronization with account recovery.
 * This prevents a worker from sending one account's local mutations
 * using another account's newly recovered session.
 */
object SyncLock {
    val mutex = Mutex()
}

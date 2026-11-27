package com.example.myapplication.model

data class SyncOutcome(
    val ok: Boolean,
    val pushed: Int = 0,
    val accepted: Int = 0,
    val rejected: Int = 0,
    val pulled: Int = 0,
    val message: String = ""
)

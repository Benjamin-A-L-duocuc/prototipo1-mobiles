package com.example.myapplication.model

data class CheckIn(
    val otId: String,
    val latitude: Double?,
    val longitude: Double?,
    val accuracy: Float?,
    val createdAt: Long,
    val source: String = "gps"
)

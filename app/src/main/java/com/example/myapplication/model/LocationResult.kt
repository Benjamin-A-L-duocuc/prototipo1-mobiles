package com.example.myapplication.model

import android.location.Location

data class LocationResult(
    val location: Location,
    val source: String,
    val fromCache: Boolean
)

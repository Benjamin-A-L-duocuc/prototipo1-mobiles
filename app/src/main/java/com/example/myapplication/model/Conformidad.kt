package com.example.myapplication.model

data class Conformidad(
    val otId: String,
    val firmante: String,
    val observacion: String,
    val conforme: Boolean,
    val createdAt: Long
)

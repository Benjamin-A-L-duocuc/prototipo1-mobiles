package com.example.myapplication.model

data class ActividadOT(
    val id: Long,
    val otId: String,
    val descripcion: String,
    val completada: Boolean,
    val createdAt: Long
)

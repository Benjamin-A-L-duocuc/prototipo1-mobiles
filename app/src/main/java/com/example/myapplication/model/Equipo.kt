package com.example.myapplication.model

data class Equipo(
    val id: String,
    val localId: Long,
    val nombre: String,
    val tipo: String,
    val exterior: Boolean,
    val ultimaMantencion: String,
    val activo: Boolean = true
)

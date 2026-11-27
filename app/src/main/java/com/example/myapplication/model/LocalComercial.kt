package com.example.myapplication.model

data class LocalComercial(
    val id: Long,
    val clienteId: Long,
    val nombre: String,
    val direccion: String,
    val comuna: String,
    val latitud: Double? = null,
    val longitud: Double? = null,
    val activo: Boolean = true
)

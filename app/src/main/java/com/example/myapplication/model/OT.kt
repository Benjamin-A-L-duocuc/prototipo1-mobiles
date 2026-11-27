package com.example.myapplication.model

data class OT(
    val id: String,
    val cliente: String,
    val local: String,
    val direccion: String,
    val equipo: String,
    val equipoId: String,
    val tipo: String,
    val prioridad: String,
    val estado: String,
    val sla: String,
    val distancia: String,
    val descripcion: String,
    val exterior: Boolean,
    val clienteId: Long? = null,
    val localId: Long? = null,
    val tecnicoId: Long? = null,
    val tecnicoNombre: String? = null,
    val programadaPara: Long? = null,
    val creadaEn: Long = 0L,
    val aceptadaEn: Long? = null,
    val checkInEn: Long? = null,
    val checkOutEn: Long? = null,
    val cerradaEn: Long? = null,
    val conformadaEn: Long? = null,
    val diagnostico: String = ""
)

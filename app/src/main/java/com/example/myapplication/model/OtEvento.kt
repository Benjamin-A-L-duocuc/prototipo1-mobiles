package com.example.myapplication.model

data class OtEvento(
    val id: Long,
    val otId: String,
    val tipo: String,
    val actor: String,
    val detalle: String,
    val createdAt: Long
)

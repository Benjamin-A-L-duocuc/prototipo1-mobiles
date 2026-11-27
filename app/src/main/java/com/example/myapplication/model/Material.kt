package com.example.myapplication.model

data class Material(
    val nombre: String,
    val cantidad: Int,
    val unidad: String,
    val id: Long = 0L,
    val otId: String = ""
)

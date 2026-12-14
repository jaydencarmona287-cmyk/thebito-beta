"""
Memoria a largo plazo del bot.

Se guarda en un archivo llamado memoria.db en esta misma carpeta (una base de
datos SQLite, viene incluida en Python, no hay que instalar nada extra).
A diferencia del historial de conversación (que se pierde al reiniciar el bot),
esto queda guardado para siempre hasta que tú lo borres.

Cada "recuerdo" es una fila con: a quién pertenece (servidor + usuario),
qué dice, y de qué tipo es ("hecho" = algo que la IA aprendió,
"correccion" = algo que corregiste tú o un usuario).
"""

import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).parent / "memoria.db"


def conectar():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row  # permite acceder a las columnas por nombre
    return conn


def inicializar_db():
    """Crea la tabla de recuerdos si todavía no existe. Se llama una vez al arrancar el bot."""
    conn = conectar()
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS recuerdos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id TEXT,
            user_id TEXT,
            user_name TEXT,
            contenido TEXT NOT NULL,
            tipo TEXT DEFAULT 'hecho',
            creado_en TEXT DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    conn.commit()
    conn.close()


def guardar_recuerdo(guild_id, user_id, user_name, contenido, tipo="hecho"):
    """Guarda un nuevo recuerdo sobre un usuario en un servidor específico."""
    conn = conectar()
    conn.execute(
        "INSERT INTO recuerdos (guild_id, user_id, user_name, contenido, tipo) VALUES (?, ?, ?, ?, ?)",
        (str(guild_id), str(user_id), user_name, contenido, tipo),
    )
    conn.commit()
    conn.close()


def buscar_recuerdos(guild_id, user_id, limite=6):
    """Trae los recuerdos más recientes de un usuario (para dárselos a la IA como contexto)."""
    conn = conectar()
    filas = conn.execute(
        "SELECT * FROM recuerdos WHERE guild_id = ? AND user_id = ? ORDER BY creado_en DESC LIMIT ?",
        (str(guild_id), str(user_id), limite),
    ).fetchall()
    conn.close()
    return filas


def listar_recuerdos(guild_id, user_id=None, limite=15):
    """Lista recuerdos para mostrárselos al administrador (tú). Si no das user_id, trae de todo el servidor."""
    conn = conectar()
    if user_id:
        filas = conn.execute(
            "SELECT * FROM recuerdos WHERE guild_id = ? AND user_id = ? ORDER BY creado_en DESC LIMIT ?",
            (str(guild_id), str(user_id), limite),
        ).fetchall()
    else:
        filas = conn.execute(
            "SELECT * FROM recuerdos WHERE guild_id = ? ORDER BY creado_en DESC LIMIT ?",
            (str(guild_id), limite),
        ).fetchall()
    conn.close()
    return filas


def borrar_recuerdo(recuerdo_id):
    """Borra un recuerdo por su ID. Devuelve True si borró algo, False si no existía."""
    conn = conectar()
    cursor = conn.execute("DELETE FROM recuerdos WHERE id = ?", (recuerdo_id,))
    conn.commit()
    borrado = cursor.rowcount > 0
    conn.close()
    return borrado


def editar_recuerdo(recuerdo_id, nuevo_contenido):
    """Cambia el texto de un recuerdo existente. Devuelve True si lo encontró y actualizó."""
    conn = conectar()
    cursor = conn.execute(
        "UPDATE recuerdos SET contenido = ? WHERE id = ?", (nuevo_contenido, recuerdo_id)
    )
    conn.commit()
    actualizado = cursor.rowcount > 0
    conn.close()
    return actualizado


def borrar_todo_de_usuario(guild_id, user_id):
    """Borra TODOS los recuerdos de un usuario en un servidor. Devuelve cuántos borró."""
    conn = conectar()
    cursor = conn.execute(
        "DELETE FROM recuerdos WHERE guild_id = ? AND user_id = ?", (str(guild_id), str(user_id))
    )
    conn.commit()
    cantidad = cursor.rowcount
    conn.close()
    return cantidad

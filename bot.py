"""
Fase 3: Bot con IA (Gemini), personalidad propia y memoria permanente.

Cómo funciona la memoria:
- Antes de responder, el bot busca en memoria.db qué recuerda sobre esa persona
  y se lo da a la IA como contexto (para que "aplique lo que recuerda").
- En la MISMA llamada a la IA, le pedimos que además de la respuesta nos diga
  si hay algo nuevo que valga la pena recordar (así no gastamos el doble de cuota).
- Tú (el dueño del bot) tienes comandos exclusivos para ver, editar o borrar
  cualquier recuerdo.
"""

import os
import re
import json
import asyncio
from collections import defaultdict, deque

import discord
import aiohttp
from discord.ext import commands
from dotenv import load_dotenv
from google import genai
from google.genai import types

from personalidad import PERSONALIDAD
import memoria

# Carga las variables del archivo .env (donde están tus claves secretas)
load_dotenv()
TOKEN = os.getenv("DISCORD_TOKEN")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
OWNER_ID = os.getenv("DISCORD_OWNER_ID")  # tu ID de Discord, para los comandos de administrador
GIPHY_API_KEY = os.getenv("GIPHY_API_KEY")  # para que el bot pueda buscar y mandar gifs

# Cliente de Gemini (la IA que genera las respuestas)
if not GEMINI_API_KEY:
    raise SystemExit("❌ ERROR: No encontré GEMINI_API_KEY en el archivo .env")
ai_client = genai.Client(api_key=GEMINI_API_KEY)
MODELOS_IA = ["gemini-3.6-flash", "gemini-3.5-flash-lite"]  # si el primero está saturado, prueba el segundo

# "Intents" = permisos que el bot necesita para leer mensajes, etc.
intents = discord.Intents.default()
intents.message_content = True  # necesario para poder leer el texto de los mensajes

# allowed_mentions: el bot puede mencionar (@) a personas, pero NUNCA @everyone, @here ni roles,
# aunque la IA lo intente escribir. Es una protección para que no arme líos en tu servidor.
bot = commands.Bot(
    command_prefix="!",
    intents=intents,
    allowed_mentions=discord.AllowedMentions(users=True, everyone=False, roles=False, replied_user=False),
)

# Memoria a corto plazo: últimos 10 mensajes por canal (esto sí se pierde al reiniciar,
# es solo para que la conversación fluya natural; lo importante se guarda en memoria.db)
historial_por_canal = defaultdict(lambda: deque(maxlen=10))

# Personas que hablaron hace poco en cada canal: {canal_id: {nombre: user_id}}
# Sirve para que el bot sepa a quién puede mencionar con @
participantes_por_canal = defaultdict(dict)
MAX_PARTICIPANTES = 15


def registrar_participante(canal_id, usuario):
    """Anota a una persona como 'mencionable' en ese canal (ignora bots)."""
    if usuario.bot:
        return
    participantes = participantes_por_canal[canal_id]
    participantes.pop(usuario.display_name, None)  # lo quita y lo vuelve a poner para que quede como el más reciente
    participantes[usuario.display_name] = usuario.id
    while len(participantes) > MAX_PARTICIPANTES:
        participantes.pop(next(iter(participantes)))  # elimina al más antiguo


def convertir_menciones(texto, participantes):
    """Convierte '@Nombre' en una mención real de Discord (<@id>) que le llega como notificación a la persona.
    Solo reemplaza nombres que estén en la lista de participantes."""
    # Los nombres más largos primero, para que "@Juan Pablo" no se confunda con "@Juan"
    for nombre in sorted(participantes, key=len, reverse=True):
        patron = re.compile(r"@" + re.escape(nombre) + r"(?!\w)", re.IGNORECASE)
        texto = patron.sub(f"<@{participantes[nombre]}>", texto)
    return texto


def es_dueño(ctx):
    """Solo tú puedes usar los comandos de administrar memoria."""
    if not OWNER_ID:
        return False
    return str(ctx.author.id) == str(OWNER_ID)


# Tipos de archivo que Gemini puede "ver" directamente
TIPOS_VISION_SOPORTADOS = (
    "image/png", "image/jpeg", "image/webp", "image/gif",
    "video/mp4", "video/quicktime", "video/webm",
)
LIMITE_BYTES_MEDIA = 15 * 1024 * 1024  # 15 MB de margen de seguridad por archivo


async def obtener_medios(message):
    """Descarga las imágenes, gifs, videos y stickers adjuntos a un mensaje,
    para poder mandárselos a la IA junto con el texto."""
    medios = []

    # Archivos adjuntados normalmente (arrastrados o pegados)
    for adjunto in message.attachments:
        content_type = (adjunto.content_type or "").split(";")[0].strip()
        if content_type in TIPOS_VISION_SOPORTADOS and adjunto.size <= LIMITE_BYTES_MEDIA:
            try:
                datos = await adjunto.read()
                medios.append((datos, content_type))
            except Exception as e:
                print(f"⚠️ No pude leer el adjunto {adjunto.filename}: {e}")

    # Stickers de Discord (se descargan aparte porque no son "adjuntos")
    if message.stickers:
        async with aiohttp.ClientSession() as session:
            for sticker in message.stickers:
                try:
                    async with session.get(sticker.url) as resp:
                        if resp.status == 200 and resp.content_length and resp.content_length <= LIMITE_BYTES_MEDIA:
                            datos = await resp.read()
                            medios.append((datos, "image/png"))
                except Exception as e:
                    print(f"⚠️ No pude leer el sticker {sticker.name}: {e}")

    return medios


async def buscar_gif(query):
    """Busca un gif en GIPHY y devuelve la URL del primer resultado, o None si no encuentra nada."""
    if not GIPHY_API_KEY or not query:
        return None

    url = "https://api.giphy.com/v1/gifs/search"
    params = {
        "api_key": GIPHY_API_KEY,
        "q": query,
        "limit": 1,
        "rating": "pg-13",  # filtro de contenido moderado
        "lang": "es",
    }
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(url, params=params) as resp:
                if resp.status == 200:
                    datos = await resp.json()
                    resultados = datos.get("data")
                    if resultados:
                        return resultados[0]["images"]["original"]["url"]
                else:
                    print(f"⚠️ GIPHY respondió con estado {resp.status}")
    except Exception as e:
        print(f"⚠️ Error buscando gif en GIPHY: {e}")
    return None


@bot.event
async def on_ready():
    memoria.inicializar_db()
    print(f"✅ Conectado como {bot.user} (ID: {bot.user.id})")
    print("El bot ya está listo para recibir comandos. Memoria persistente activa.")


@bot.command(name="ping")
async def ping(ctx):
    """Comando de prueba: escribe !ping en Discord y el bot te responde."""
    await ctx.send("🏓 Pong! Estoy vivo y funcionando.")


def generar_respuesta(guild_id, canal_id, user_id, autor, mensaje_nuevo, medios=None, stickers_disponibles=None, personas_mencionables=None):
    """Arma el contexto (personalidad + historial + recuerdos) y le pregunta a Gemini.
    Si vienen 'medios' (imágenes, gifs, videos o stickers), se los manda también
    para que la IA pueda describir/reaccionar a lo que hay en ellos.
    'stickers_disponibles' es la lista de nombres de stickers que el bot puede enviar."""
    historial = historial_por_canal[canal_id]
    conversacion = "\n".join(historial)

    recuerdos = memoria.buscar_recuerdos(guild_id, user_id)
    if recuerdos:
        texto_recuerdos = "\n".join(f"- ({r['tipo']}) {r['contenido']}" for r in recuerdos)
    else:
        texto_recuerdos = "(todavía no tienes recuerdos guardados sobre esta persona)"

    nota_medios = ""
    if medios:
        nota_medios = f"\n{autor} también te mandó {len(medios)} imagen(es)/gif(s)/sticker(s)/video(s) adjunto(s). Obsérvalos y ten en cuenta lo que ves para responder de forma natural (no hace falta que describas todo en detalle salvo que te lo pidan)."

    if stickers_disponibles:
        texto_stickers = ", ".join(stickers_disponibles)
        nota_stickers = f"\nStickers que puedes enviar (usa el nombre EXACTO tal cual está aquí): {texto_stickers}"
    else:
        nota_stickers = "\n(no hay stickers disponibles en este servidor todavía)"

    if personas_mencionables:
        texto_personas = ", ".join(personas_mencionables)
        nota_menciones = f"\nPersonas del canal a las que puedes mencionar con @: {texto_personas}"
    else:
        nota_menciones = ""

    prompt = f"""{PERSONALIDAD}

Lo que recuerdas sobre {autor}:
{texto_recuerdos}

Conversación reciente en este canal de Discord:
{conversacion}
{nota_stickers}{nota_menciones}

{autor}: {mensaje_nuevo}{nota_medios}

Responde ÚNICAMENTE con un objeto JSON válido, sin texto antes ni después, sin ```json, con este formato exacto:
{{"respuesta": "el mensaje que enviarías, como el bot", "recordar": "un dato nuevo y útil sobre esta persona o null", "gif": "una búsqueda corta en 1-3 palabras para un gif que encaje con tu respuesta, o null", "sticker": "el nombre EXACTO de un sticker de la lista de arriba si encaja, o null"}}

Reglas:
- "recordar": solo si {autor} compartió algo real y útil (gustos, datos, o te corrigió). Si no, null.
- "gif": solo si de verdad encaja con el tono de tu respuesta y le suma algo (una reacción graciosa, emocionada, etc). NO mandes gif en cada mensaje, sería cansador — la mayoría de las veces debe ser null. PERO si {autor} te pide explícitamente un gif, SIEMPRE debes poner una búsqueda aquí (nunca digas que no tienes gifs o que no puedes mandarlos, sí puedes).
- "sticker": solo si hay uno de la lista que encaje bien. La mayoría de las veces debe ser null. Nunca inventes un nombre que no esté en la lista.
- No mandes gif Y sticker al mismo tiempo, elige como máximo uno de los dos si aplica. Si {autor} pidió específicamente un GIF, prioriza "gif" sobre "sticker".
- Menciones: para mencionar a alguien dentro de "respuesta", escribe @ pegado a su nombre EXACTO de la lista de personas (ej: @NombreExacto). Úsalo solo cuando tenga sentido: si {autor} te pide que mencione, llame o avise a alguien, o si te refieres a una persona del canal que no es quien te escribe. NO menciones a {autor} en cada respuesta ni lo hagas por rutina. Nunca inventes nombres que no estén en la lista y nunca uses @everyone ni @here."""

    contenido = [prompt]
    if medios:
        for datos, mime_type in medios:
            contenido.append(types.Part.from_bytes(data=datos, mime_type=mime_type))

    ultimo_error = None
    for modelo in MODELOS_IA:
        try:
            respuesta = ai_client.models.generate_content(
                model=modelo,
                contents=contenido,
            )
            return respuesta.text.strip()
        except Exception as e:
            print(f"⚠️ Falló el modelo {modelo}: {e}")
            ultimo_error = e

    raise ultimo_error


def parsear_respuesta_ia(texto_crudo):
    """La IA debería responder en JSON, pero por si acaso limpiamos y validamos.
    Si algo sale mal, devolvemos el texto tal cual como respuesta (sin recuerdo)."""
    limpio = texto_crudo.strip()
    if limpio.startswith("```"):
        # por si la IA igual mete el bloque de código a pesar de que se lo pedimos sin él
        limpio = limpio.strip("`")
        if limpio.lower().startswith("json"):
            limpio = limpio[4:]
        limpio = limpio.strip()

    try:
        datos = json.loads(limpio)
        respuesta = datos.get("respuesta", "").strip()
        recordar = datos.get("recordar")
        gif_query = datos.get("gif")
        sticker_nombre = datos.get("sticker")

        if recordar in ("null", "None", "", None):
            recordar = None
        if gif_query in ("null", "None", "", None):
            gif_query = None
        if sticker_nombre in ("null", "None", "", None):
            sticker_nombre = None

        return respuesta or texto_crudo, recordar, gif_query, sticker_nombre
    except (json.JSONDecodeError, AttributeError):
        # la IA no devolvió JSON válido; usamos el texto tal cual y no mandamos nada extra
        return texto_crudo, None, None, None


@bot.event
async def on_message(message):
    # Evita que el bot se responda a sí mismo
    if message.author == bot.user:
        return

    canal_id = message.channel.id

    # Anota a quienes hablan (y a quienes son mencionados) para que el bot pueda mencionarlos después
    registrar_participante(canal_id, message.author)
    for mencionado in message.mentions:
        registrar_participante(canal_id, mencionado)

    # clean_content convierte las menciones crudas (<@123456>) en "@Nombre", para que la IA entienda a quién se refieren
    texto_mensaje = message.clean_content

    # Guarda el mensaje en el historial del canal (para que la IA tenga contexto de la charla)
    historial_por_canal[canal_id].append(f"{message.author.display_name}: {texto_mensaje}")

    # Si alguien lo menciona, responde usando la IA
    if bot.user in message.mentions:
        guild_id = message.guild.id if message.guild else "dm"
        user_id = message.author.id

        # Si viene con imágenes, gifs, videos o stickers, los descarga para que la IA los "vea"
        medios = await obtener_medios(message)

        # Nombres de los stickers que el bot puede enviar en este servidor
        stickers_disponibles = [s.name for s in message.guild.stickers] if message.guild else []

        try:
            async with message.channel.typing():
                texto = None
                recordar = None
                gif_query = None
                sticker_nombre = None
                for intento in range(2):  # intenta hasta 2 veces si el servidor de la IA está saturado
                    try:
                        crudo = await asyncio.to_thread(
                            generar_respuesta, guild_id, canal_id, user_id,
                            message.author.display_name, texto_mensaje, medios, stickers_disponibles,
                            list(participantes_por_canal[canal_id]),
                        )
                        texto, recordar, gif_query, sticker_nombre = parsear_respuesta_ia(crudo)
                        break
                    except Exception as e:
                        print(f"⚠️ Error al generar respuesta (intento {intento + 1}): {e}")
                        await asyncio.sleep(2)

                if texto is None:
                    texto = "uy, la IA está saturada ahora mismo. Intenta de nuevo en un momento."
        except discord.HTTPException as e:
            print(f"⚠️ Discord falló al mostrar 'escribiendo...' (probablemente Discord está caído): {e}")
            return

        # Convierte los "@Nombre" que escribió la IA en menciones reales de Discord (con notificación)
        texto = convertir_menciones(texto, participantes_por_canal[canal_id])

        print(f"🔎 Decisión de la IA -> gif: {gif_query!r}, sticker: {sticker_nombre!r}")

        # Si el usuario pidió un gif explícitamente, que no se lo gane un sticker
        if gif_query and "gif" in message.content.lower():
            sticker_nombre = None

        # Busca el sticker por nombre exacto (si la IA pidió uno)
        sticker_obj = None
        if sticker_nombre and message.guild:
            sticker_obj = discord.utils.get(message.guild.stickers, name=sticker_nombre)

        if sticker_obj:
            try:
                await message.channel.send(texto, stickers=[sticker_obj])
            except discord.HTTPException as e:
                print(f"⚠️ Discord falló al mandar el mensaje (reintentando sin sticker): {e}")
                try:
                    await message.channel.send(texto)
                except discord.HTTPException as e2:
                    print(f"⚠️ Discord volvió a fallar, me rindo por esta vez: {e2}")
                    return
        else:
            try:
                await message.channel.send(texto)
            except discord.HTTPException as e:
                print(f"⚠️ Discord falló al mandar el mensaje, me rindo por esta vez: {e}")
                return

        # Si la IA pidió un gif, lo busca en GIPHY y lo manda como mensaje aparte
        if gif_query and not sticker_obj:
            url_gif = await buscar_gif(gif_query)
            if url_gif:
                try:
                    await message.channel.send(url_gif)
                except discord.HTTPException as e:
                    print(f"⚠️ No se pudo mandar el gif: {e}")

        historial_por_canal[canal_id].append(f"{bot.user.display_name}: {texto}")

        # Si la IA encontró algo que vale la pena recordar, lo guardamos permanentemente
        if recordar:
            tipo = "correccion" if any(
                palabra in message.content.lower()
                for palabra in ["no es así", "te equivocaste", "eso está mal", "no, "]
            ) else "hecho"
            memoria.guardar_recuerdo(guild_id, user_id, message.author.display_name, recordar, tipo)
            print(f"🧠 Nuevo recuerdo guardado sobre {message.author.display_name}: {recordar}")

    # Muy importante: esta línea permite que los comandos (!ping, !memoria) sigan funcionando
    await bot.process_commands(message)


@bot.command(name="olvidame")
async def olvidame(ctx):
    """Cualquier persona puede borrar lo que el bot recuerda de ella en este servidor."""
    guild_id = ctx.guild.id if ctx.guild else "dm"
    cantidad = memoria.borrar_todo_de_usuario(guild_id, ctx.author.id)
    await ctx.send(f"🗑️ Listo, borré {cantidad} recuerdos tuyos.")


# ---------------------------------------------------------------------------
# Comandos de administrador para ver, editar y borrar la memoria (solo tú)
# ---------------------------------------------------------------------------

@bot.group(name="memoria", invoke_without_command=True)
async def memoria_grupo(ctx):
    if not es_dueño(ctx):
        return
    await ctx.send(
        "Comandos disponibles:\n"
        "`!memoria ver [@usuario]` — lista los recuerdos (de un usuario o de todo el servidor)\n"
        "`!memoria borrar <id>` — borra un recuerdo específico\n"
        "`!memoria editar <id> <texto nuevo>` — reemplaza el contenido de un recuerdo\n"
        "`!memoria borrarusuario <@usuario>` — borra TODOS los recuerdos de esa persona"
    )


@memoria_grupo.command(name="ver")
async def memoria_ver(ctx, miembro: discord.Member = None):
    if not es_dueño(ctx):
        return

    guild_id = ctx.guild.id if ctx.guild else "dm"
    user_id = miembro.id if miembro else None
    filas = memoria.listar_recuerdos(guild_id, user_id)

    if not filas:
        await ctx.send("No hay recuerdos guardados todavía.")
        return

    lineas = [f"`#{f['id']}` [{f['tipo']}] {f['user_name']}: {f['contenido']}" for f in filas]
    texto = "\n".join(lineas)

    # Discord limita los mensajes a 2000 caracteres, por si acaso lo recortamos
    if len(texto) > 1900:
        texto = texto[:1900] + "\n... (hay más, sé más específico con @usuario)"

    await ctx.send(f"**Recuerdos guardados:**\n{texto}")


@memoria_grupo.command(name="borrar")
async def memoria_borrar(ctx, recuerdo_id: int):
    if not es_dueño(ctx):
        return
    if memoria.borrar_recuerdo(recuerdo_id):
        await ctx.send(f"🗑️ Recuerdo #{recuerdo_id} borrado.")
    else:
        await ctx.send(f"No encontré ningún recuerdo con el id #{recuerdo_id}.")


@memoria_grupo.command(name="editar")
async def memoria_editar(ctx, recuerdo_id: int, *, nuevo_texto: str):
    if not es_dueño(ctx):
        return
    if memoria.editar_recuerdo(recuerdo_id, nuevo_texto):
        await ctx.send(f"✏️ Recuerdo #{recuerdo_id} actualizado.")
    else:
        await ctx.send(f"No encontré ningún recuerdo con el id #{recuerdo_id}.")


@memoria_grupo.command(name="borrarusuario")
async def memoria_borrarusuario(ctx, miembro: discord.Member):
    if not es_dueño(ctx):
        return
    guild_id = ctx.guild.id if ctx.guild else "dm"
    cantidad = memoria.borrar_todo_de_usuario(guild_id, miembro.id)
    await ctx.send(f"🗑️ Borrados {cantidad} recuerdos de {miembro.display_name}.")


if __name__ == "__main__":
    if not TOKEN:
        print("❌ ERROR: No encontré DISCORD_TOKEN en el archivo .env")
    else:
        bot.run(TOKEN)
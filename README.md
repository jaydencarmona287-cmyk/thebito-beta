# Thebito (base) - primera versión beta

> Esta es la primera versión de Thebito. Las funciones más nuevas no están incluidas.

Bot de Discord en Python con IA (Gemini), personalidad propia y memoria permanente.
Responde cuando lo mencionas, ve imágenes y stickers, y puede mandar gifs.

## 1. Instalar Python
Descárgalo de https://www.python.org/downloads/ y marca **Add Python to PATH** al instalar.

## 2. Crear el bot en Discord
1. Entra a https://discord.com/developers/applications y pulsa **New Application**.
2. En **Bot**, activa **Message Content Intent**.
3. Pulsa **Reset Token** y copia el token. No se lo enseñes a nadie.
4. En **OAuth2 → URL Generator** marca `bot`, y en permisos: View Channels, Send Messages,
   Read Message History, Embed Links.
5. Abre el enlace que aparece abajo e invita el bot a tu servidor.

## 3. Conseguir las claves
- Gemini: https://aistudio.google.com/apikey
- GIPHY (opcional, para gifs): https://developers.giphy.com/

## 4. Configurar
1. Descarga este repositorio (**Code → Download ZIP**) y descomprímelo.
2. Haz una copia de `.env.example` y llámala `.env` (sin `.txt` al final).
3. Ábrela y pega tus claves. Tu ID de usuario se copia con el **Modo desarrollador** de Discord.

## 5. Encender
Abre `cmd` dentro de la carpeta y ejecuta:

    python -m pip install -r requirements.txt
    python bot.py

Si `python` abre la Microsoft Store, usa `py` o la ruta completa de `python.exe`.
El bot funciona mientras esa ventana esté abierta.

## Comandos
| Comando | Qué hace |
|---|---|
| `@tubot hola` | Hablar con el bot |
| `!ping` | Comprobar que está vivo |
| `!olvidame` | Borra lo que recuerda de ti en ese servidor |
| `!memoria` | Administrar recuerdos (solo el dueño) |

## Personalizar
Abre `personalidad.py` y cambia `NOMBRE`, `GUSTOS` y `FORMA_DE_SER` (bloque "EDITA AQUÍ"). Los modelos de IA están en `MODELOS_IA`, dentro de `bot.py`.

## Privacidad
Los mensajes que le diriges y la conversación reciente del canal se envían a Gemini.
Los recuerdos se guardan en `memoria.db`. **Nunca subas `.env` ni `memoria.db`.**

"""
Módulo de interfaz de consola enriquecida con Rich (paneles, tablas, banners y mensajes de error).
"""

import os
import sys
from typing import Optional, Dict, Any

# Asegurar soporte de encoding UTF-8 en Windows para caracteres especiales y emojis Rich
if sys.platform == "win32":
    os.environ["PYTHONIOENCODING"] = "utf-8"
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")

from rich.console import Console
from rich.panel import Panel

from utils.platform_detector import detect_platform, PlatformType

# Instancia global de Console (legacy_windows=False asegura soporte completo de caracteres y bordes)
console = Console(legacy_windows=False)


def print_banner(console_instance: Optional[Console] = None):
    """Imprime el banner principal de la aplicación"""
    c = console_instance or console
    banner_text = (
        "[bold cyan]🎬 Universal Video & Audio Downloader CLI[/bold cyan]\n"
        "[dim]Descarga de 1800+ sitios: YouTube, TikTok, Instagram, Twitter/X, Twitch, SoundCloud, Bandcamp, Vimeo, Kick, streams HLS/DASH y web genérica[/dim]"
    )
    c.print(Panel(banner_text, border_style="cyan", expand=False))


def print_success(message: str, details: str = "", console_instance: Optional[Console] = None):
    """Muestra un panel estilizado de éxito en verde"""
    c = console_instance or console
    content = f"[bold green]✓ {message}[/bold green]"
    if details:
        content += f"\n[dim white]{details}[/dim white]"
    c.print(Panel(content, title="[bold green]✅ Éxito[/bold green]", border_style="green", expand=False))


def print_error(message: str, details: str = "", console_instance: Optional[Console] = None):
    """Muestra un panel estilizado de error en rojo"""
    c = console_instance or console
    content = f"[bold red]✗ {message}[/bold red]"
    if details:
        content += f"\n[yellow]{details}[/yellow]"
    c.print(Panel(content, title="[bold red]❌ Error[/bold red]", border_style="red", expand=False))


def print_warning(message: str, details: str = "", console_instance: Optional[Console] = None):
    """Muestra un panel estilizado de advertencia en amarillo"""
    c = console_instance or console
    content = f"[bold yellow]⚠️  {message}[/bold yellow]"
    if details:
        content += f"\n[dim]{details}[/dim]"
    c.print(Panel(content, title="[bold yellow]Advertencia[/bold yellow]", border_style="yellow", expand=False))


def print_info_panel(message: str, title: str = "Información", console_instance: Optional[Console] = None):
    """Muestra un panel de información en azul/cian"""
    c = console_instance or console
    c.print(Panel(message, title=f"[bold cyan]ℹ️  {title}[/bold cyan]", border_style="cyan", expand=False))


def handle_download_error(e: Exception, context_url: str = "", console_instance: Optional[Console] = None):
    """
    Diagnóstico inteligente, adaptativo y contextual de errores según la plataforma detectada.
    Proporciona sugerencias claras para resolver bloqueos 403, cookies, autenticación, login-walls,
    captchas, streams HLS/DASH caídos y dependencias como FFmpeg o JS runtimes.
    """
    c = console_instance or console
    err_msg = str(e)
    err_lower = err_msg.lower()

    # Detección contextual de plataforma
    platform_type = PlatformType.GENERIC
    platform_name = "Web Genérica"
    if context_url:
        platform_type, platform_name, _ = detect_platform(context_url)

    # Banderas generales de error
    is_403_or_bot = "403" in err_msg or "forbidden" in err_lower or any(
        k in err_lower for k in ("bot", "sign in", "confirm you", "n challenge", "account is terminated", "potoken", "po_token", "rate-limit", "rate limit", "too many requests", "429")
    )
    is_dpapi = "dpapi" in err_lower or "could not copy chrome cookie" in err_lower or ("could not find" in err_lower and "cookie" in err_lower) or "failed to decrypt" in err_lower or ("crypto" in err_lower and "cookie" in err_lower)
    is_ffmpeg = "ffmpeg" in err_lower or "ffprobe" in err_lower
    is_drm = any(k in err_lower for k in ("drm", "encrypted", "widevine", "playready", "fairplay", "digital rights management"))
    is_private = any(k in err_lower for k in ("private video", "video unavailable", "members-only", "this video is only available", "is private", "login required", "account is private", "not authorized"))
    is_geo = any(k in err_lower for k in ("geo", "country", "not available in your region", "blocked in your country", "geolocation"))

    # Diagnósticos especializados por plataforma y condición

    # 1. Error de descifrado DPAPI en navegadores Chromium
    if is_dpapi:
        print_error(
            "Error al extraer cookies del navegador (Protección DPAPI)",
            "Los navegadores basados en Chromium (Chrome, Edge, Brave, Opera) bloquean el descifrado directo de cookies cuando están en ejecución o debido a restricciones del sistema.\n\n"
            "💡 [bold cyan]Soluciones recomendadas:[/bold cyan]\n"
            "  1. Cierra el navegador antes de iniciar la descarga, o usa Firefox: [bold white]--cookies-from firefox[/bold white]\n"
            "  2. Exporta tus cookies con la extensión [bold white]'Get cookies.txt LOCALLY'[/bold white] y guárdalas dentro de la carpeta [bold white]cookies/[/bold white] (ej. [bold white]cookies/cookies.txt[/bold white] o [bold white]cookies/cookies_[plataforma].txt[/bold white]).\n"
            "  3. Ejecuta [bold white]python youtube_downloader.py cookies[/bold white] para diagnosticar sesiones disponibles.",
            console_instance=c
        )

    # 2. Error de dependencias (FFmpeg / ffprobe)
    elif is_ffmpeg:
        print_error(
            "Error relacionado con FFmpeg / Códecs multimedia",
            "FFmpeg es indispensable para combinar pistas de video/audio, incrustar carátulas/subtítulos o convertir formatos.\n\n"
            "💡 [bold cyan]Soluciones recomendadas:[/bold cyan]\n"
            "  1. Ejecuta el script instalador: [bold white]scripts/instalar_ffmpeg.bat[/bold white]\n"
            "  2. O instala mediante Windows Package Manager: [bold white]winget install ffmpeg[/bold white]\n"
            "  3. Asegúrate de reiniciar la terminal tras instalar FFmpeg para actualizar el PATH del sistema.",
            console_instance=c
        )

    # 3. Flujo protegido con DRM comercial
    elif is_drm:
        print_error(
            "Contenido protegido por DRM comercial (Widevine / FairPlay)",
            "El flujo multimedia solicitado está protegido mediante encriptación DRM (Digital Rights Management).\n\n"
            "💡 [bold cyan]Información:[/bold cyan]\n"
            "  • Por razones técnicas y legales, yt-dlp no puede desencriptar streams con DRM comercial.\n"
            "  • Solo contenidos con streams abiertos o manifiestos sin DRM pueden ser descargados.",
            console_instance=c
        )

    # 4. Instagram: Login-wall, cuentas privadas o rate-limit
    elif platform_type == PlatformType.INSTAGRAM or "instagram" in err_lower:
        print_error(
            "Restricción de acceso en Instagram (Login-wall / Cuenta Privada)",
            "Instagram requiere inicio de sesión para visualizar este Reel, Story, post o perfil privado, o ha aplicado un límite temporal a tu IP.\n\n"
            "💡 [bold cyan]Soluciones recomendadas:[/bold cyan]\n"
            "  1. Usa cookies de tu navegador: [bold white]--cookies-from chrome[/bold white] (o firefox, edge, brave)\n"
            "  2. Exporta tus cookies de Instagram a [bold white]cookies_instagram.txt[/bold white] o [bold white]cookies.txt[/bold white] en la carpeta del programa.\n"
            "  3. Si la cuenta es privada, comprueba que tu perfil tenga autorización para verla.\n"
            "  4. Actualiza yt-dlp: [bold white]pip install --upgrade yt-dlp[/bold white]",
            console_instance=c
        )

    # 5. Twitter / X: Contenido sensible, tweets eliminados o restricciones de sesión
    elif platform_type == PlatformType.TWITTER or "twitter" in err_lower or "x.com" in err_lower:
        short_err = err_msg.strip()[:300]
        detail_suffix = f"\n\n[bold white]Detalle técnico:[/bold white] [dim]{short_err}[/dim]" if short_err else ""
        print_error(
            "Contenido restringido o no disponible en Twitter / X",
            "El tweet contiene material sensible (NSFW), requiere sesión activa para visualizarse, pertenece a una cuenta protegida o ha sido eliminado.\n\n"
            "💡 [bold cyan]Soluciones recomendadas:[/bold cyan]\n"
            "  1. Autentica con tu navegador: [bold white]--cookies-from chrome[/bold white] (o firefox, edge)\n"
            "  2. O guarda tus cookies en [bold white]cookies_twitter.txt[/bold white], [bold white]cookies_x.txt[/bold white] o [bold white]cookies.txt[/bold white].\n"
            "  3. Verifica en el navegador que el tweet aún exista y esté visible públicamente."
            + detail_suffix,
            console_instance=c
        )

    # 6. TikTok: Captchas antibot, videos privados o bloqueo regional
    elif platform_type == PlatformType.TIKTOK or "tiktok" in err_lower:
        print_error(
            "Restricción / Desafío antibot en TikTok",
            "TikTok ha solicitado resolver un desafío antibot (Captcha), el video es privado o existe un bloqueo regional.\n\n"
            "💡 [bold cyan]Soluciones recomendadas:[/bold cyan]\n"
            "  1. Pasa cookies de tu navegador con sesión abierta: [bold white]--cookies-from edge[/bold white] (o chrome, firefox)\n"
            "  2. O exporta tus cookies a [bold white]cookies_tiktok.txt[/bold white].\n"
            "  3. Actualiza yt-dlp para obtener los últimos extractores de TikTok: [bold white]pip install --upgrade yt-dlp[/bold white]",
            console_instance=c
        )

    # 7. Twitch: VODs sub-only o stream en vivo finalizado
    elif platform_type == PlatformType.TWITCH or "twitch" in err_lower:
        print_error(
            "VOD o transmisión no disponible en Twitch",
            "El VOD es exclusivo para suscriptores de pago (sub-only), el stream en vivo ha finalizado o el video fue archivado.\n\n"
            "💡 [bold cyan]Soluciones recomendadas:[/bold cyan]\n"
            "  1. Si eres suscriptor del canal, usa [bold white]--cookies-from [navegador][/bold white] o [bold white]cookies_twitch.txt[/bold white].\n"
            "  2. Si es una transmisión en directo, confirma que el canal esté transmitiendo en este momento.",
            console_instance=c
        )

    # 7b. Kick: Cloudflare 403, contenido +18 o VOD sub-only
    elif platform_type == PlatformType.KICK or "kick.com" in err_lower:
        print_error(
            "Restricción de acceso en Kick (Cloudflare / +18 / VOD no disponible)",
            "Kick requiere sesión con cookies activas (session_token), superación de Cloudflare antibot, o el canal no está transmitiendo en vivo actualmente.\n\n"
            "💡 [bold cyan]Soluciones recomendadas:[/bold cyan]\n"
            "  1. Exporta tus cookies de kick.com con tu sesión iniciada a [bold white]cookies/cookies_kick.txt[/bold white] o [bold white]cookies/cookies.txt[/bold white].\n"
            "  2. Usa cookies de tu navegador: [bold white]--cookies-from firefox[/bold white] (o chrome, edge, brave).\n"
            "  3. Si es una transmisión en vivo, confirma que el streamer esté emitiendo en directo.\n"
            "  4. Actualiza yt-dlp: [bold white]pip install --upgrade yt-dlp[/bold white]",
            console_instance=c
        )

    # 8. YouTube: 403 Forbidden, desafíos antibot / poToken
    elif platform_type == PlatformType.YOUTUBE or "youtube" in err_lower or "youtu.be" in err_lower:
        print_error(
            "Acceso bloqueado por YouTube (403 Forbidden / Anti-Bot)",
            "YouTube requiere verificación de sesión, resolución JS poToken o detectó tráfico automatizado.\n\n"
            "💡 [bold cyan]Soluciones recomendadas:[/bold cyan]\n"
            "  1. Usa cookies de tu navegador: [bold white]--cookies-from firefox[/bold white] (o brave, edge, chrome)\n"
            "  2. O exporta tu sesión a [bold white]cookies_youtube.txt[/bold white] o [bold white]cookies.txt[/bold white] (en la carpeta [bold white]cookies/[/bold white]).\n"
            "  3. Asegúrate de tener Deno o Node.js instalado ([bold white]winget install DenoLand.Deno[/bold white]).\n"
            "  4. Actualiza yt-dlp: [bold white]pip install --upgrade yt-dlp[/bold white]",
            console_instance=c
        )

    # 9. Streams directos / Manifiestos HLS/DASH (403, 404, token expirado)
    elif platform_type == PlatformType.DIRECT_STREAM or any(ext in err_lower for ext in (".m3u8", ".mpd", "manifest", "fragment", "hls", "dash")):
        print_error(
            "Error al descargar Stream Directo / Manifiesto HLS/DASH",
            "El enlace .m3u8 o .mpd no responde, el token de sesión ha expirado o el servidor requiere cabeceras HTTP específicas.\n\n"
            "💡 [bold cyan]Soluciones recomendadas:[/bold cyan]\n"
            "  1. Copia un enlace fresco del stream desde las herramientas de desarrollador del navegador (pestaña Red / Network).\n"
            "  2. Comprueba que el stream no requiera autenticación o cookies de sesión.\n"
            "  3. Verifica que la transmisión en vivo siga activa.",
            console_instance=c
        )

    # 10. Bloqueo geográfico genérico
    elif is_geo:
        print_error(
            "Contenido con restricción geográfica",
            "Este contenido no está disponible en tu región o país debido a bloqueos territoriales del proveedor.\n\n"
            "💡 [bold cyan]Solución:[/bold cyan]\n"
            "  Utiliza una conexión VPN con salida en el país de origen del contenido.",
            console_instance=c
        )

    # 11. Contenido privado o no disponible genérico
    elif is_private:
        print_error(
            "Contenido privado o no disponible",
            "El video/audio es privado, fue eliminado o requiere membresía especial.\n\n"
            "💡 [bold cyan]Solución:[/bold cyan]\n"
            "  Si tienes acceso autorizado con tu cuenta, proporciona cookies de sesión (--cookies-from o archivo cookies.txt).",
            console_instance=c
        )

    # 12. Bloqueo 403 o bot genérico
    elif is_403_or_bot:
        print_error(
            f"Acceso restringido por el servidor ({platform_name})",
            f"El servidor de {platform_name} denegó la solicitud (403 Forbidden / Límite de tasa / Verificación de sesión).\n\n"
            "💡 [bold cyan]Soluciones recomendadas:[/bold cyan]\n"
            "  1. Usa cookies de tu navegador: [bold white]--cookies-from [navegador][/bold white]\n"
            "  2. O exporta tus cookies a [bold white]cookies.txt[/bold white] en la carpeta del programa.\n"
            "  3. Actualiza yt-dlp: [bold white]pip install --upgrade yt-dlp[/bold white]",
            console_instance=c
        )

    # 13. Fallback general
    else:
        print_error(f"Error durante la descarga ({platform_name})", err_msg, console_instance=c)
        c.print("[dim cyan]💡 Tip: Puedes consultar información previa con: python youtube_downloader.py info <URL>[/dim cyan]")


def prompt_interactive_recovery(
    url: str,
    failed_client: Optional[str] = None,
    failed_cookie_source: Optional[str] = None,
    console_instance: Optional[Console] = None
) -> Optional[Dict[str, Any]]:
    """
    Presenta un menú interactivo en terminal TTY ante errores 403 Forbidden o desafíos antibot
    para permitir al usuario seleccionar una acción de recuperación:
    - Cambiar cliente de reproducción (ios, mweb, tv_embedded, android, web)
    - Cambiar fuente de cookies (brave, firefox, chrome, edge, sin cookies)
    - Especificar ruta a archivo de cookies (.txt)
    - Omitir elemento actual
    - Cancelar descarga
    Retorna un diccionario con la acción seleccionada o None si no es una sesión interactiva TTY o si se cancela.
    """
    if not hasattr(sys.stdin, 'isatty') or not sys.stdin.isatty():
        return None

    c = console_instance or console
    from rich.prompt import Prompt

    c.print()
    menu_content = (
        f"[bold yellow]⚠️ Bloqueo de acceso detectado (HTTP 403 / Desafío Anti-Bot)[/bold yellow]\n"
        f"[dim white]URL: {url}[/dim white]\n"
        + (f"[dim]Cliente intentado: {failed_client}[/dim]\n" if failed_client else "")
        + (f"[dim]Fuente cookies: {failed_cookie_source}[/dim]\n" if failed_cookie_source else "")
        + "\n[bold cyan]Elige una opción de recuperación interactiva:[/bold cyan]\n"
        "  [bold yellow]1[/bold yellow] - 🔄 Reintentar con cliente de reproducción alternativo (ios, mweb, tv_embedded, android, web)\n"
        "  [bold yellow]2[/bold yellow] - 🌐 Cambiar navegador de cookies (firefox, brave, chrome, edge, o sin cookies)\n"
        "  [bold yellow]3[/bold yellow] - 📁 Especificar ruta a archivo de cookies (.txt)\n"
        "  [bold yellow]4[/bold yellow] - ⏭️  Omitir este elemento y continuar con el siguiente\n"
        "  [bold yellow]5[/bold yellow] - ❌ Cancelar / Abortar descarga"
    )
    c.print(Panel(menu_content, title="[bold cyan]🛠️ Menú de Recuperación Interactiva[/bold cyan]", border_style="yellow", expand=False))

    choice = Prompt.ask("[bold green]?[/bold green] Selecciona una opción", choices=["1", "2", "3", "4", "5"], default="1", console=c).strip()

    if choice == "1":
        c.print("\n[bold cyan]Clientes de reproducción disponibles:[/bold cyan]")
        c.print("  [bold yellow]1[/bold yellow] - ios (Cliente Apple iOS - alta tasa de éxito ante 403)")
        c.print("  [bold yellow]2[/bold yellow] - mweb (Cliente Web Móvil)")
        c.print("  [bold yellow]3[/bold yellow] - tv_embedded (Smart TV embebido)")
        c.print("  [bold yellow]4[/bold yellow] - android (Cliente nativo Android)")
        c.print("  [bold yellow]5[/bold yellow] - web (Cliente Web de escritorio)")
        client_choice = Prompt.ask("[bold green]?[/bold green] Elige cliente", choices=["1", "2", "3", "4", "5"], default="1", console=c).strip()
        client_map = {"1": "ios", "2": "mweb", "3": "tv_embedded", "4": "android", "5": "web"}
        selected_client = client_map.get(client_choice, "ios")
        return {'action': 'retry_client', 'client': selected_client}

    elif choice == "2":
        c.print("\n[bold cyan]Navegadores soportados:[/bold cyan]")
        c.print("  [bold yellow]1[/bold yellow] - firefox (Recomendado / sin bloqueo App-Bound en Windows)")
        c.print("  [bold yellow]2[/bold yellow] - brave (o brave:Default)")
        c.print("  [bold yellow]3[/bold yellow] - chrome (o chrome:Default)")
        c.print("  [bold yellow]4[/bold yellow] - edge (o edge:Default)")
        c.print("  [bold yellow]5[/bold yellow] - Ninguno (descargar sin cookies)")
        browser_choice = Prompt.ask("[bold green]?[/bold green] Elige navegador", choices=["1", "2", "3", "4", "5"], default="1", console=c).strip()
        browser_map = {"1": "firefox", "2": "brave", "3": "chrome", "4": "edge", "5": "none"}
        selected_browser = browser_map.get(browser_choice, "firefox")
        if selected_browser == "none":
            return {'action': 'retry_no_cookies'}
        return {'action': 'retry_cookies_browser', 'browser': selected_browser}

    elif choice == "3":
        cookie_path = Prompt.ask("[bold green]?[/bold green] Introduce la ruta al archivo cookies.txt", default="cookies/cookies.txt", console=c).strip()
        return {'action': 'retry_cookies_file', 'file': cookie_path}

    elif choice == "4":
        return {'action': 'skip'}

    elif choice == "5":
        return {'action': 'abort'}

    return None

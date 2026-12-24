"""
Pruebas unitarias para la resolución inteligente de cookies y correcciones del descargador.
Verifica:
1. Inspección inteligente de cookies por dominio y tokens de autenticación clave (auth_token, sessionid, SAPISID/LOGIN_INFO vs guest_id).
2. Selección del candidato con mayor puntuación de autenticación y preservación del orden en empates.
3. Inclusión de cookies_x.txt en AUDIT_COOKIE_TARGETS y reporte de estado de sesión en check_cookies_status.
4. Sincronización de cookies/cookies_twitter.txt con sesión válida.
5. Diferenciación en UniversalDownloader entre clean download archive hit (retorna True) y fallo real de extracción (retorna False).
6. Recomendación de cookies_x.txt en ui/console.py ante errores de Twitter/X.
"""

import os
import tempfile
import unittest
from pathlib import Path
from io import StringIO
from unittest.mock import MagicMock, patch

from rich.console import Console

from core.cookies import (
    AUDIT_COOKIE_TARGETS,
    PLATFORM_COOKIE_FILES,
    PLATFORM_COOKIE_DOMAINS,
    PLATFORM_AUTH_TOKENS,
    inspect_cookie_file,
    find_cookie_file,
    get_cookie_opts,
    isolated_cookie_opts,
    check_cookies_status,
)
from core.downloader import UniversalDownloader
from core.extractor import get_raw_info
from ui.console import handle_download_error
from utils.platform_detector import PlatformType


SAMPLE_KICK_AUTH_COOKIES = """# Netscape HTTP Cookie File
.kick.com	TRUE	/	TRUE	1806803394	cf_clearance	mock_cf_clearance_value
.kick.com	TRUE	/	TRUE	1806803391	session_token	mock_session_token_value
.kick.com	TRUE	/	TRUE	1806803392	kick_session	mock_kick_session_value
"""


SAMPLE_TWITTER_AUTH_COOKIES = """# Netscape HTTP Cookie File
.x.com	TRUE	/	TRUE	1806803394	guest_id	mock_guest_id_value
.x.com	TRUE	/	TRUE	1806803391	auth_token	mock_auth_token_value
.x.com	TRUE	/	TRUE	1806803392	ct0	mock_ct0_value
"""

SAMPLE_TWITTER_GUEST_COOKIES = """# Netscape HTTP Cookie File
.x.com	TRUE	/	TRUE	1854070902	guest_id	mock_guest_id_value
.x.com	TRUE	/	TRUE	1854070902	guest_id_marketing	mock_guest_id_value
"""

SAMPLE_TWITCH_COOKIES = """# Netscape HTTP Cookie File
.twitch.tv	TRUE	/	TRUE	1804567452	login	testuser
.twitch.tv	TRUE	/	TRUE	1804567452	auth-token	mock_twitch_auth_token
"""

SAMPLE_INSTAGRAM_AUTH_COOKIES = """# Netscape HTTP Cookie File
.instagram.com	TRUE	/	TRUE	1806803394	sessionid	mock_session_id_value
.instagram.com	TRUE	/	TRUE	1806803394	mid	mock_mid_value
"""

SAMPLE_YOUTUBE_AUTH_COOKIES = """# Netscape HTTP Cookie File
.youtube.com	TRUE	/	TRUE	1806803394	LOGIN_INFO	mock_login_info_value
.youtube.com	TRUE	/	TRUE	1806803394	SAPISID	mock_sapisid_value
"""


class TestSmartCookieResolution(unittest.TestCase):
    """Pruebas de inspección y resolución inteligente de cookies multi-sitio."""

    def test_audit_cookie_targets_includes_cookies_x(self):
        """Verifica que AUDIT_COOKIE_TARGETS incluya cookies_x.txt para Twitter/X."""
        target_filenames = [t[0] for t in AUDIT_COOKIE_TARGETS]
        self.assertIn("cookies_x.txt", target_filenames)
        # Verificar que esté mapeado a PlatformType.TWITTER
        for fname, desc, p_type in AUDIT_COOKIE_TARGETS:
            if fname == "cookies_x.txt":
                self.assertEqual(p_type, PlatformType.TWITTER)

    def test_audit_cookie_targets_and_domains_include_kick(self):
        """Verifica que AUDIT_COOKIE_TARGETS y PLATFORM_COOKIE_DOMAINS incluyan kick.com."""
        target_filenames = [t[0] for t in AUDIT_COOKIE_TARGETS]
        self.assertIn("cookies_kick.txt", target_filenames)
        for fname, desc, p_type in AUDIT_COOKIE_TARGETS:
            if fname == "cookies_kick.txt":
                self.assertEqual(p_type, PlatformType.KICK)

        self.assertIn(PlatformType.KICK, PLATFORM_COOKIE_DOMAINS)
        name, domains = PLATFORM_COOKIE_DOMAINS[PlatformType.KICK]
        self.assertEqual(name, "Kick")
        self.assertIn("kick.com", domains)

    def test_inspect_cookie_file_kick_auth_token(self):
        """Verifica que un archivo con session_token de Kick obtenga alta puntuación y has_auth=True."""
        with tempfile.NamedTemporaryFile('w', delete=False, suffix='.txt') as f:
            f.write(SAMPLE_KICK_AUTH_COOKIES)
            temp_path = Path(f.name)

        try:
            res = inspect_cookie_file(temp_path, platform=PlatformType.KICK)
            self.assertTrue(res['has_auth'])
            self.assertIn('session_token', res['auth_tokens_found'])
            self.assertGreaterEqual(res['score'], 1000)
            self.assertIn("session_token", res['status_label'])
        finally:
            temp_path.unlink(missing_ok=True)

    def test_inspect_cookie_file_twitter_auth_token(self):
        """Verifica que un archivo con auth_token obtenga alta puntuación y has_auth=True."""
        with tempfile.NamedTemporaryFile('w', delete=False, suffix='.txt') as f:
            f.write(SAMPLE_TWITTER_AUTH_COOKIES)
            temp_path = Path(f.name)

        try:
            res = inspect_cookie_file(temp_path, platform=PlatformType.TWITTER)
            self.assertTrue(res['has_auth'])
            self.assertIn('auth_token', res['auth_tokens_found'])
            self.assertGreaterEqual(res['score'], 1000)
            self.assertIn("auth_token", res['status_label'])
        finally:
            temp_path.unlink(missing_ok=True)

    def test_inspect_cookie_file_twitter_guest_only(self):
        """Verifica que un archivo con solo guest_id obtenga has_auth=False y puntuación menor a 100."""
        with tempfile.NamedTemporaryFile('w', delete=False, suffix='.txt') as f:
            f.write(SAMPLE_TWITTER_GUEST_COOKIES)
            temp_path = Path(f.name)

        try:
            res = inspect_cookie_file(temp_path, platform=PlatformType.TWITTER)
            self.assertFalse(res['has_auth'])
            self.assertTrue(res['has_guest'])
            self.assertIn('guest_id', res['guest_tokens_found'])
            self.assertLess(res['score'], 100)
            self.assertIn("Guest", res['status_label'])
        finally:
            temp_path.unlink(missing_ok=True)

    def test_inspect_cookie_file_wrong_domain_scores_zero(self):
        """Verifica que un archivo sin cookies del dominio objetivo obtenga puntuación 0."""
        with tempfile.NamedTemporaryFile('w', delete=False, suffix='.txt') as f:
            f.write(SAMPLE_TWITCH_COOKIES)
            temp_path = Path(f.name)

        try:
            res = inspect_cookie_file(temp_path, platform=PlatformType.TWITTER)
            self.assertEqual(res['domain_cookies_count'], 0)
            self.assertEqual(res['score'], 0)
            self.assertIn("Sin cookies del dominio", res['status_label'])
        finally:
            temp_path.unlink(missing_ok=True)

    def test_inspect_cookie_file_instagram_auth(self):
        """Verifica detección de sessionid en Instagram."""
        with tempfile.NamedTemporaryFile('w', delete=False, suffix='.txt') as f:
            f.write(SAMPLE_INSTAGRAM_AUTH_COOKIES)
            temp_path = Path(f.name)

        try:
            res = inspect_cookie_file(temp_path, platform=PlatformType.INSTAGRAM)
            self.assertTrue(res['has_auth'])
            self.assertIn('sessionid', res['auth_tokens_found'])
            self.assertGreaterEqual(res['score'], 1000)
        finally:
            temp_path.unlink(missing_ok=True)

    def test_inspect_cookie_file_youtube_auth(self):
        """Verifica detección de SAPISID y LOGIN_INFO en YouTube."""
        with tempfile.NamedTemporaryFile('w', delete=False, suffix='.txt') as f:
            f.write(SAMPLE_YOUTUBE_AUTH_COOKIES)
            temp_path = Path(f.name)

        try:
            res = inspect_cookie_file(temp_path, platform=PlatformType.YOUTUBE)
            self.assertTrue(res['has_auth'])
            self.assertGreaterEqual(res['score'], 1000)
        finally:
            temp_path.unlink(missing_ok=True)

    def test_smart_resolution_selects_authenticated_over_guest(self):
        """Verifica que entre cookies_twitter.txt (guest) y cookies_x.txt (auth_token), se elija cookies_x.txt."""
        with tempfile.TemporaryDirectory() as tmpdir:
            cookies_dir = Path(tmpdir) / "cookies"
            cookies_dir.mkdir()

            twitter_file = cookies_dir / "cookies_twitter.txt"
            x_file = cookies_dir / "cookies_x.txt"

            twitter_file.write_text(SAMPLE_TWITTER_GUEST_COOKIES, encoding='utf-8')
            x_file.write_text(SAMPLE_TWITTER_AUTH_COOKIES, encoding='utf-8')

            with patch('core.cookies.COOKIES_DIR', cookies_dir):
                opts = get_cookie_opts(url="https://x.com/user/status/123456789")
                self.assertIn('cookiefile', opts)
                self.assertTrue(opts['cookiefile'].endswith("cookies_x.txt"))

    def test_smart_resolution_preserves_fallback_order_on_equal_auth_scores(self):
        """Verifica que cuando ambos archivos tienen auth_token (empate), se conserve el orden de fallback estándar."""
        with tempfile.TemporaryDirectory() as tmpdir:
            cookies_dir = Path(tmpdir) / "cookies"
            cookies_dir.mkdir()

            twitter_file = cookies_dir / "cookies_twitter.txt"
            x_file = cookies_dir / "cookies_x.txt"

            # Ambos con tokens válidos de autenticación
            twitter_file.write_text(SAMPLE_TWITTER_AUTH_COOKIES, encoding='utf-8')
            x_file.write_text(SAMPLE_TWITTER_AUTH_COOKIES, encoding='utf-8')

            with patch('core.cookies.COOKIES_DIR', cookies_dir):
                opts = get_cookie_opts(url="https://x.com/user/status/123456789")
                self.assertIn('cookiefile', opts)
                # cookies_twitter.txt tiene mayor prioridad en PLATFORM_COOKIE_FILES que cookies_x.txt
                self.assertTrue(opts['cookiefile'].endswith("cookies_twitter.txt"))

    def test_smart_resolution_preserves_fallback_order_when_no_tokens(self):
        """Verifica que cuando ningún candidato tiene tokens, se conserve el orden de fallback estándar."""
        with tempfile.TemporaryDirectory() as tmpdir:
            cookies_dir = Path(tmpdir) / "cookies"
            cookies_dir.mkdir()

            twitter_file = cookies_dir / "cookies_twitter.txt"
            x_file = cookies_dir / "cookies_x.txt"

            twitter_file.write_text("# empty\n", encoding='utf-8')
            x_file.write_text("# empty\n", encoding='utf-8')

            with patch('core.cookies.COOKIES_DIR', cookies_dir):
                opts = get_cookie_opts(url="https://x.com/user/status/123456789")
                self.assertIn('cookiefile', opts)
                self.assertTrue(opts['cookiefile'].endswith("cookies_twitter.txt"))

    def test_find_cookie_file_with_platform(self):
        """Verifica que find_cookie_file resuelva con platform adecuadamente."""
        with tempfile.TemporaryDirectory() as tmpdir:
            cookies_dir = Path(tmpdir) / "cookies"
            cookies_dir.mkdir()

            twitter_file = cookies_dir / "cookies_twitter.txt"
            x_file = cookies_dir / "cookies_x.txt"

            twitter_file.write_text(SAMPLE_TWITTER_GUEST_COOKIES, encoding='utf-8')
            x_file.write_text(SAMPLE_TWITTER_AUTH_COOKIES, encoding='utf-8')

            with patch('core.cookies.COOKIES_DIR', cookies_dir):
                found = find_cookie_file(platform=PlatformType.TWITTER)
                self.assertIsNotNone(found)
                self.assertTrue(str(found).endswith("cookies_x.txt"))

    def test_check_cookies_status_reports_active_session(self):
        """Verifica que check_cookies_status reporte Sesión Activa cuando hay auth_token."""
        test_console = Console(file=StringIO(), force_terminal=False)
        with tempfile.TemporaryDirectory() as tmpdir:
            cookies_dir = Path(tmpdir) / "cookies"
            cookies_dir.mkdir()
            (cookies_dir / "cookies_x.txt").write_text(SAMPLE_TWITTER_AUTH_COOKIES, encoding='utf-8')

            with patch('core.cookies.COOKIES_DIR', cookies_dir):
                check_cookies_status(console_instance=test_console)
                output = test_console.file.getvalue()
                self.assertIn("cookies_x.txt", output)
                self.assertIn("Sesión Activa", output)


class TestCookiesTwitterFileSync(unittest.TestCase):
    """Verifica que el archivo real cookies/cookies_twitter.txt tenga credenciales válidas sincronizadas."""

    def test_cookies_twitter_contains_valid_auth_token(self):
        twitter_path = Path("cookies/cookies_twitter.txt")
        if not twitter_path.exists():
            self.skipTest("Local cookies_twitter.txt not present")
        content = twitter_path.read_text(encoding='utf-8', errors='ignore')
        self.assertIn("auth_token", content)
        self.assertIn("ct0", content)


class TestDownloaderExtractionAndArchive(unittest.TestCase):
    """Verifica las correcciones en UniversalDownloader sobre extracción y archive hits."""

    def setUp(self):
        self.downloader = UniversalDownloader(output_path="Descargas_Test")

    def test_extract_possible_ids_from_url(self):
        """Verifica extracción de IDs de medios desde URLs conocidas."""
        # Twitter / X
        ids_tw = self.downloader._extract_possible_ids_from_url("https://x.com/user/status/2089773556271824896")
        self.assertIn("2089773556271824896", ids_tw)

        # YouTube
        ids_yt = self.downloader._extract_possible_ids_from_url("https://www.youtube.com/watch?v=hsXeFqj5p7Q")
        self.assertIn("hsXeFqj5p7Q", ids_yt)

        # Instagram
        ids_ig = self.downloader._extract_possible_ids_from_url("https://www.instagram.com/reel/C8xyz123/")
        self.assertIn("C8xyz123", ids_ig)

        # TikTok
        ids_tt = self.downloader._extract_possible_ids_from_url("https://www.tiktok.com/@user/video/7123456789012345678")
        self.assertIn("7123456789012345678", ids_tt)

        # Twitch
        ids_twitch = self.downloader._extract_possible_ids_from_url("https://www.twitch.tv/videos/2848369758")
        self.assertTrue("2848369758" in ids_twitch or "v2848369758" in ids_twitch)

        # Kick
        ids_kick_vod = self.downloader._extract_possible_ids_from_url("https://kick.com/streamer/videos/5c697a87-afce-4256-b01f-3c8fe71ef5cb")
        self.assertIn("5c697a87-afce-4256-b01f-3c8fe71ef5cb", ids_kick_vod)

        ids_kick_clip = self.downloader._extract_possible_ids_from_url("https://kick.com/streamer?clip=clip_01GYXVB5Y8PWAPWCWMSBCFB05X")
        self.assertIn("clip_01GYXVB5Y8PWAPWCWMSBCFB05X", ids_kick_clip)

    def test_is_in_download_archive(self):
        """Verifica comprobación de ID en download archive."""
        with tempfile.NamedTemporaryFile('w', delete=False, suffix='.txt') as f:
            f.write("twitter 2089773556271824896\n")
            f.write("youtube hsXeFqj5p7Q\n")
            archive_path = Path(f.name)

        try:
            self.downloader.archive_file = archive_path
            # URL que coincide con Twitter
            self.assertTrue(self.downloader._is_in_download_archive("https://x.com/user/status/2089773556271824896"))
            # URL que coincide con YouTube
            self.assertTrue(self.downloader._is_in_download_archive("https://www.youtube.com/watch?v=hsXeFqj5p7Q"))
            # URL no presente en el archivo
            self.assertFalse(self.downloader._is_in_download_archive("https://x.com/user/status/9999999999999999999"))
        finally:
            archive_path.unlink(missing_ok=True)

    def test_download_video_clean_archive_hit_returns_true(self):
        """Verifica que si info es None pero el item está en el archivo de descargas, retorne True."""
        url = "https://x.com/user/status/2089773556271824896"
        with tempfile.NamedTemporaryFile('w', delete=False, suffix='.txt') as f:
            f.write("twitter 2089773556271824896\n")
            archive_path = Path(f.name)

        try:
            self.downloader.archive_file = archive_path
            self.downloader.use_archive = True

            with patch('core.downloader.extract_info_with_client_fallback', return_value=(None, None)):
                result = self.downloader.download_video(url, use_archive=True)
                self.assertTrue(result)
        finally:
            archive_path.unlink(missing_ok=True)

    def test_download_video_extraction_failure_returns_false(self):
        """Verifica que si info es None y NO está en el archive, retorne False (fallo real)."""
        url = "https://x.com/user/status/9999999999999999999"
        with tempfile.NamedTemporaryFile('w', delete=False, suffix='.txt') as f:
            f.write("twitter 2089773556271824896\n")
            archive_path = Path(f.name)

        try:
            self.downloader.archive_file = archive_path
            self.downloader.use_archive = True

            with patch('core.downloader.extract_info_with_client_fallback', return_value=(None, None)):
                result = self.downloader.download_video(url, use_archive=True)
                self.assertFalse(result)
        finally:
            archive_path.unlink(missing_ok=True)


class TestUIConsoleRecommendations(unittest.TestCase):
    """Verifica recomendaciones en ui/console.py."""

    def test_twitter_error_recommends_cookies_x(self):
        """Verifica que ante un error en Twitter/X se sugiera cookies_x.txt."""
        test_console = Console(file=StringIO(), force_terminal=False)
        fake_err = Exception("Twitter: User not found / restricted")
        handle_download_error(fake_err, "https://x.com/user/status/123", console_instance=test_console)
        output = test_console.file.getvalue()
        self.assertIn("cookies_x.txt", output)
        self.assertIn("cookies_twitter.txt", output)

    def test_kick_error_recommends_cookies_kick(self):
        """Verifica que ante un error en Kick se sugiera cookies_kick.txt."""
        test_console = Console(file=StringIO(), force_terminal=False)
        fake_err = Exception("Kick: Cloudflare verification or mature content")
        handle_download_error(fake_err, "https://kick.com/streamer", console_instance=test_console)
        output = test_console.file.getvalue()
        self.assertIn("cookies_kick.txt", output)
        self.assertIn("Kick", output)


class TestKickVODExtraction(unittest.TestCase):
    """Verifica que KickVODIE intente primero la extracción nativa y use HTML Next.js solo como fallback."""

    def test_kick_vod_uses_native_extractor_first_for_sub_only(self):
        from yt_dlp.extractor.kick import KickVODIE

        vod_ie = KickVODIE()
        video_id = '01a175bc-8eb0-72a9-b3d3-daab1ad078f3'
        playback_payload = {
            'video_session': {'creator_id': '999'},
            'playback_url': {'vod': 'https://stream.kick.com/sub-only/master.m3u8'},
        }
        videos_payload = {
            'data': [{
                'id': video_id,
                'status': 'sub_only',
                'title': 'Stream exclusivo subs',
                'duration': 3600,
                'channel': {'username': 'streamer', 'slug': 'streamer'},
            }]
        }

        with patch.object(vod_ie, '_call_api', side_effect=[playback_payload, videos_payload]) as mock_api:
            with patch.object(vod_ie, '_extract_m3u8_formats', return_value=[{'format_id': '1080p', 'url': 'mock.m3u8'}]):
                with patch.object(vod_ie, '_download_webpage') as mock_webpage:
                    info = vod_ie._real_extract(f'https://kick.com/streamer/videos/{video_id}')
                    self.assertEqual(info['id'], video_id)
                    self.assertEqual(info['availability'], 'subscriber_only')
                    self.assertEqual(info['title'], 'Stream exclusivo subs')
                    self.assertEqual(len(info['formats']), 1)
                    self.assertEqual(mock_api.call_count, 2)
                    mock_webpage.assert_not_called()

    def test_kick_vod_patch_extracts_recording_url(self):
        from yt_dlp.extractor.kick import KickVODIE
        from yt_dlp.utils import ExtractorError

        vod_ie = KickVODIE()
        sample_html = (
            '<html><head>'
            '<meta property="og:title" content="TORNEO DE STREAMERS - streamer VOD on KICK"/>'
            '<meta property="og:description" content="Gran final en vivo"/>'
            '<meta property="og:image" content="https://web.kick.com/api/v1/videos/1234/thumb.jpg"/>'
            '</head><body>'
            '\\"channel\\":{\\"id\\":999,\\"slug\\":\\"streamer\\",\\"username\\":\\"streamer\\"},'
            '\\"duration\\":3600,\\"end_time\\":\\"2026-10-26T00:00:00Z\\",'
            '\\"recording_url\\":\\"https://stream.kick.com/mock/master.m3u8\\"'
            '</body></html>'
        )

        with patch.object(vod_ie, '_call_api', side_effect=ExtractorError('HTTP Error 404')):
            with patch.object(vod_ie, '_download_webpage', return_value=sample_html):
                with patch.object(vod_ie, '_extract_m3u8_formats', return_value=[{'format_id': '1080p', 'url': 'mock.m3u8'}]):
                    info = vod_ie._real_extract('https://kick.com/streamer/videos/01a175bc-8eb0-72a9-b3d3-daab1ad078f3')
                    self.assertEqual(info['id'], '01a175bc-8eb0-72a9-b3d3-daab1ad078f3')
                    self.assertEqual(info['title'], 'TORNEO DE STREAMERS')
                    self.assertEqual(info['uploader'], 'streamer')
                    self.assertEqual(info['duration'], 3600)
                    self.assertEqual(len(info['formats']), 1)

    def test_kick_vod_patch_raises_sub_only_when_no_recording_url(self):
        from yt_dlp.extractor.kick import KickVODIE
        from yt_dlp.utils import ExtractorError

        vod_ie = KickVODIE()
        sample_html = (
            '<html><head><title>Sub only stream</title></head><body>'
            '\\"channel\\":{\\"id\\":999,\\"slug\\":\\"streamer\\",\\"username\\":\\"streamer\\"},'
            '\\"duration\\":3600,\\"status\\":\\"sub_only\\"'
            '</body></html>'
        )

        with patch.object(vod_ie, '_call_api', side_effect=ExtractorError('HTTP Error 404')):
            with patch.object(vod_ie, '_download_webpage', return_value=sample_html):
                with self.assertRaises(ExtractorError) as ctx:
                    vod_ie._real_extract('https://kick.com/streamer/videos/01a175bc-8eb0-72a9-b3d3-daab1ad078f3')
                self.assertIn("sub_only", str(ctx.exception))
                self.assertIn("cookies/cookies_kick.txt", str(ctx.exception))


class TestJavtifulExtraction(unittest.TestCase):
    """Verifica el registro y la extracción nativa de JavtifulIE."""

    def test_javtiful_extractor_registered_before_generic(self):
        from yt_dlp.extractor import GenericIE, gen_extractor_classes
        from core.extractor import JavtifulIE, _apply_ytdlp_patches

        _apply_ytdlp_patches()
        classes = gen_extractor_classes()
        self.assertIn(JavtifulIE, classes)
        self.assertLess(classes.index(JavtifulIE), classes.index(GenericIE))
        self.assertTrue(JavtifulIE.suitable('https://javtiful.com/video/105137/huntb-317-reducing-mosaic'))
        self.assertTrue(JavtifulIE.suitable('https://javtiful.com/embed/105137'))
        self.assertFalse(JavtifulIE.suitable('https://example.com/video/123'))

    def test_javtiful_extracts_mp4_and_metadata(self):
        from core.extractor import JavtifulIE

        ie = JavtifulIE()
        sample_html = (
            '<html><head><title>HUNTB-317 | Javtiful</title>'
            '<script type="application/ld+json">'
            '{"@type":"VideoObject","name":"HUNTB-317 Fallback","description":"Watch at Javtiful · Channel: Hunter · Runtime: 3:59:34",'
            '"thumbnailUrl":["https://javtiful.com/thumb.jpg"],"uploadDate":"2026-03-23T04:59:18+07:00",'
            '"duration":"PT3H59M34S","interactionStatistic":{"@type":"InteractionCounter","userInteractionCount":114781}}'
            '</script></head><body>'
            '<script id="watch-config" type="application/json">'
            '{"videoId":105137,"playback":{"ticket":"ticket-123"},"videoTitle":"HUNTB-317 Title","videoPoster":"/poster.jpg"}'
            '</script></body></html>'
        )
        playback_json = {
            'success': True,
            'sources': [
                {'src': '/playback/token=abc', 'type': 'video/mp4', 'size': 720, 'label': '720p'}
            ],
        }

        with patch.object(ie, '_download_webpage', return_value=sample_html):
            with patch.object(ie, '_download_json', return_value=playback_json):
                info = ie._real_extract('https://javtiful.com/video/105137/huntb-317-reducing-mosaic')

        self.assertEqual(info['id'], '105137')
        self.assertEqual(info['title'], 'HUNTB-317 Title')
        self.assertEqual(info['duration'], 14374)
        self.assertEqual(info['view_count'], 114781)
        self.assertEqual(info['uploader'], 'Hunter')
        self.assertEqual(info['formats'][0]['url'], 'https://javtiful.com/playback/token=abc')
        self.assertEqual(info['formats'][0]['height'], 720)
        self.assertEqual(info['formats'][0]['vcodec'], 'h264')
        self.assertEqual(info['formats'][0]['acodec'], 'mp4a')
        self.assertEqual(info['formats'][0]['impersonate'], 'chrome')
        self.assertEqual(info['formats'][0]['http_headers']['Origin'], 'https://javtiful.com')

    def test_javtiful_retries_on_renew_ticket(self):
        from core.extractor import JavtifulIE

        ie = JavtifulIE()
        sample_html = (
            '<html><body><script id="watch-config" type="application/json">'
            '{"videoId":105137,"playback":{"ticket":"stale-ticket"},"videoTitle":"HUNTB-317"}'
            '</script></body></html>'
        )
        responses = [
            {'success': False, 'renewTicket': 'fresh-ticket'},
            {'success': True, 'sources': [{'src': '/playback/token=xyz', 'type': 'video/mp4', 'size': 720, 'label': '720p'}]},
        ]

        with patch.object(ie, '_download_webpage', return_value=sample_html):
            with patch.object(ie, '_download_json', side_effect=responses) as mock_json:
                info = ie._real_extract('https://javtiful.com/video/105137/huntb-317-reducing-mosaic')

        self.assertEqual(mock_json.call_count, 2)
        self.assertEqual(mock_json.call_args_list[1].kwargs['data'], b'ticket=fresh-ticket')
        self.assertEqual(info['formats'][0]['url'], 'https://javtiful.com/playback/token=xyz')

    def test_javtiful_raises_on_missing_watch_config(self):
        from yt_dlp.utils import ExtractorError
        from core.extractor import JavtifulIE

        ie = JavtifulIE()
        with patch.object(ie, '_download_webpage', return_value='<html><body>No player</body></html>'):
            with self.assertRaises(ExtractorError):
                ie._real_extract('https://javtiful.com/video/105137/huntb-317-reducing-mosaic')


class TestOneTwoThreeAVExtraction(unittest.TestCase):
    """Verifies registration and native extraction of OneTwoThreeAVIE."""

    def test_123av_extractor_registered_before_generic(self):
        from yt_dlp.extractor import GenericIE, gen_extractor_classes
        from core.extractor import OneTwoThreeAVIE, _apply_ytdlp_patches

        _apply_ytdlp_patches()
        classes = gen_extractor_classes()
        self.assertIn(OneTwoThreeAVIE, classes)
        self.assertLess(classes.index(OneTwoThreeAVIE), classes.index(GenericIE))
        self.assertTrue(OneTwoThreeAVIE.suitable('https://123av.com/en/v/fc2-ppv-5011531'))
        self.assertTrue(OneTwoThreeAVIE.suitable('https://www.123av.com/ja/v/dldss-600'))
        self.assertTrue(OneTwoThreeAVIE.suitable('https://123av.com/v/abc-123'))
        self.assertTrue(OneTwoThreeAVIE.suitable('https://123av.com/dm1/en/v/abc-123'))
        self.assertTrue(OneTwoThreeAVIE.suitable('https://123av.ws/en/v/abc-123'))
        self.assertFalse(OneTwoThreeAVIE.suitable('https://example.com/en/v/123'))

    def test_123av_extracts_hls_and_metadata(self):
        from core.extractor import OneTwoThreeAVIE

        ie = OneTwoThreeAVIE()
        poster_url = 'https://icdn.123av.me/img2/s500/47/fc2-ppv-5011531/cover.jpg?6b2ad0de'
        embed_url = (
            'https://sadie-shop.site/e/7N1LZE'
            '?poster=https%3A%2F%2Ficdn.123av.me%2Fimg2%2Fs500%2F47%2Ffc2-ppv-5011531%2Fcover.jpg%3F6b2ad0de'
        )
        escaped_episodes = (
            r'[{\u0022number\u0022:1,\u0022name\u0022:\u00221\u0022,\u0022url\u0022:\u0022'
            r'https:\/\/sadie-shop.site\/e\/7N1LZE?poster=https%3A%2F%2Ficdn.123av.me%2Fimg2%2Fs500%2F47%2Ffc2-ppv-5011531%2Fcover.jpg%3F6b2ad0de'
            r'\u0022}]'
        )
        sample_html = (
            '<html><head><title>Fallback &amp;#039;Title&amp;#039; — 123AV</title></head><body>'
            f'<div class="watch__main" x-data="player(JSON.parse(\'{escaped_episodes}\'), 1169690, \'fc2-ppv-5011531\')">'
            '<div class="player" style="background-image:url(\'https://icdn.123av.me/fallback.jpg\')"></div>'
            '<h1 class="watch__title">FC2-PPV-5011531 — She&#039;s great!</h1>'
            '<span class="watch__metaitem">114.5K views</span>'
            '<dl class="watch__info">'
            '<div class="watch__info-row"><dt>Release date</dt><dd>2026-11-20</dd></div>'
            '<div class="watch__info-row"><dt>Duration</dt><dd>59:28</dd></div>'
            '<div class="watch__info-row"><dt>Maker</dt><dd class="chips"><a class="chip" href="/en/makers/fc2">FC2</a></dd></div>'
            '</dl></div></body></html>'
        )
        stream_json = {
            'status': 'ok',
            'media': {
                'stream': 'https://e4g6.brightpurelight.site/oo5/tok/video.m3u8',
                'vtt': 'https://e4g6.brightpurelight.site/oo5/tok/preview.vtt',
            },
        }
        mock_formats = [
            {
                'format_id': 'ep1-2816',
                'url': 'https://e4g6.brightpurelight.site/oo5/tok/qc/v.m3u8',
                'height': 720,
                'width': 1280,
                'ext': 'mp4',
            }
        ]

        with patch.object(ie, '_download_webpage', return_value=sample_html):
            with patch.object(ie, '_download_json', return_value=stream_json) as mock_json:
                with patch.object(ie, '_extract_m3u8_formats', return_value=mock_formats):
                    info = ie._real_extract('https://123av.com/en/v/fc2-ppv-5011531')

        called_url = mock_json.call_args.args[0]
        called_headers = mock_json.call_args.kwargs['headers']
        self.assertTrue(called_url.startswith('https://sadie-shop.site/stream?'))
        self.assertIn('id=7N1LZE', called_url)
        self.assertEqual(called_headers['Origin'], 'https://sadie-shop.site')
        self.assertEqual(called_headers['Referer'], embed_url)

        self.assertEqual(info['id'], 'fc2-ppv-5011531')
        self.assertEqual(info['title'], "FC2-PPV-5011531 — She's great!")
        self.assertEqual(info['duration'], 3568)
        self.assertEqual(info['upload_date'], '20261120')
        self.assertEqual(info['view_count'], 114500)
        self.assertEqual(info['uploader'], 'FC2')
        self.assertEqual(info['thumbnail'], poster_url)
        self.assertEqual(info['formats'][0]['http_headers']['Origin'], 'https://sadie-shop.site')
        self.assertEqual(info['formats'][0]['http_headers']['Referer'], 'https://sadie-shop.site/')
        self.assertEqual(info['formats'][0]['impersonate'], 'chrome')

    def test_123av_multi_episode_returns_playlist(self):
        from core.extractor import OneTwoThreeAVIE

        ie = OneTwoThreeAVIE()
        escaped_episodes = (
            r'[{\u0022number\u0022:1,\u0022name\u0022:\u00221\u0022,\u0022url\u0022:\u0022https:\/\/sadie-shop.site\/e\/AAA111\u0022},'
            r'{\u0022number\u0022:2,\u0022name\u0022:\u00222\u0022,\u0022url\u0022:\u0022https:\/\/sadie-shop.site\/e\/BBB222\u0022}]'
        )
        sample_html = (
            f'<div x-data="player(JSON.parse(\'{escaped_episodes}\'), 1, \'multi-001\')">'
            '<h1 class="watch__title">MULTI-001</h1></div>'
        )
        stream_responses = [
            {'status': 'ok', 'media': {'stream': 'https://cdn.example/1/video.m3u8'}},
            {'status': 'ok', 'media': {'stream': 'https://cdn.example/2/video.m3u8'}},
        ]

        with patch.object(ie, '_download_webpage', return_value=sample_html):
            with patch.object(ie, '_download_json', side_effect=stream_responses):
                with patch.object(
                    ie,
                    '_extract_m3u8_formats',
                    side_effect=[[{'format_id': 'ep1-1000', 'url': 'https://cdn.example/1/v.m3u8', 'ext': 'mp4'}],
                                 [{'format_id': 'ep2-1000', 'url': 'https://cdn.example/2/v.m3u8', 'ext': 'mp4'}]],
                ):
                    info = ie._real_extract('https://123av.com/en/v/multi-001')

        self.assertEqual(info['_type'], 'playlist')
        self.assertEqual(info['id'], 'multi-001')
        self.assertEqual(len(info['entries']), 2)
        self.assertEqual(info['entries'][0]['id'], 'multi-001-ep1')
        self.assertEqual(info['entries'][1]['id'], 'multi-001-ep2')
        self.assertEqual(info['entries'][0]['title'], 'MULTI-001 - Episode 1')
        self.assertEqual(info['entries'][1]['title'], 'MULTI-001 - Episode 2')

    def test_123av_raises_on_missing_player_data(self):
        from yt_dlp.utils import ExtractorError
        from core.extractor import OneTwoThreeAVIE

        ie = OneTwoThreeAVIE()
        with patch.object(ie, '_download_webpage', return_value='<html><body>No player</body></html>'):
            with self.assertRaises(ExtractorError):
                ie._real_extract('https://123av.com/en/v/fc2-ppv-5011531')

    def test_123av_raises_when_stream_api_returns_no_media(self):
        from yt_dlp.utils import ExtractorError
        from core.extractor import OneTwoThreeAVIE

        ie = OneTwoThreeAVIE()
        escaped_episodes = r'[{\u0022number\u0022:1,\u0022name\u0022:\u00221\u0022,\u0022url\u0022:\u0022https:\/\/sadie-shop.site\/e\/7N1LZE\u0022}]'
        sample_html = f'<div x-data="player(JSON.parse(\'{escaped_episodes}\'), 1, \'fc2-ppv-5011531\')"></div>'
        for empty_resp in ({}, None):
            with patch.object(ie, '_download_webpage', return_value=sample_html):
                with patch.object(ie, '_download_json', return_value=empty_resp):
                    with self.assertRaises(ExtractorError):
                        ie._real_extract('https://123av.com/en/v/fc2-ppv-5011531')


class TestJavGuruExtraction(unittest.TestCase):
    """Verifies registration and native extraction of JavGuruIE."""

    def test_javguru_extractor_registered_before_generic(self):
        from yt_dlp.extractor import GenericIE, gen_extractor_classes
        from core.extractor import JavGuruIE, _apply_ytdlp_patches

        _apply_ytdlp_patches()
        classes = gen_extractor_classes()
        self.assertIn(JavGuruIE, classes)
        self.assertLess(classes.index(JavGuruIE), classes.index(GenericIE))
        self.assertTrue(JavGuruIE.suitable('https://jav.guru/1089298/soan-042-sample/'))
        self.assertTrue(JavGuruIE.suitable('https://www.jav.guru/1089298/'))
        self.assertFalse(JavGuruIE.suitable('https://jav.guru/category/jav/'))
        self.assertFalse(JavGuruIE.suitable('https://example.com/1089298/'))

    @staticmethod
    def _build_b64(url: str) -> str:
        import base64
        return base64.b64encode(url.encode('utf-8')).decode('ascii')

    @staticmethod
    def _make_fake_urlh(final_url: str):
        class _FakeUrlh:
            url = final_url
        return _FakeUrlh()

    def test_javguru_extracts_packed_hls_and_metadata(self):
        from core.extractor import JavGuruIE

        ie = JavGuruIE()
        poster = 'https://jav.guru/wp-content/uploads/2026/12/soan042pl.jpg'
        sb_searcho = f'https://jav.guru/searcho/?xd=abc123&bg={poster}'
        lu_searcho = f'https://jav.guru/searcho/?ed=def456&bg={poster}'
        sample_html = (
            '<html><head><title>[SOAN-042] Fallback &#8902; Jav Guru</title></head><body>'
            '<a data-localize="srv_sb">STREAM SB</a>'
            '<a data-localize="srv_lu">STREAM LU</a>'
            f'<script>var srv_sb = {{"iframe_url":"{self._build_b64(sb_searcho)}"}};</script>'
            f'<script>var srv_lu = {{"iframe_url":"{self._build_b64(lu_searcho)}"}};</script>'
            '<h1 class="titl">[SOAN-042] My wife&#8217;s sample title</h1>'
            '<ul>'
            '<li><strong><span>Release Date: </span></strong>2019-10-07</li>'
            '<li><strong>Studio:</strong> <a href="https://jav.guru/maker/mountain-and-sky/">Mountain and Sky</a></li>'
            '</ul>'
            '<span class="javstats"><i class="fas fa-eye"></i> 19,734 views</span>'
            '</body></html>'
        )
        lu_packed = (
            "eval(function(p,a,c,k,e,d){e=function(c){return c};"
            "if(!''.replace(/^/,String)){while(c--){d[c]=k[c]||c}k=[function(e){return d[e]}];"
            "e=function(){return'\\\\w+'};c=1};while(c--){if(k[c]){p=p.replace(new RegExp('\\\\b'+e(c)+'\\\\b','g'),k[c])}}return p}"
            "('0.1({2:[{3:\"4://5.6/7.8\"}],9:\"a.43\"})',11,11,"
            "'jwplayer|setup|sources|file|https|cdn|tnmr|master|m3u8|duration|8520'.split('|'),0,{}))"
        )
        sb_html = '<html><body><script>var x = {sources:[{file:"https://cdn.sb.example/master.m3u8"}]};</script></body></html>'

        def fake_handle(target_url, video_id, note=None, headers=None, fatal=False):
            if '?xr=321cba' in target_url:
                return (sb_html, self._make_fake_urlh('https://javclan.com/e/test1'))
            if '?er=654fed' in target_url:
                return (lu_packed, self._make_fake_urlh('https://streamhihi.com/e/test2'))
            return None

        def fake_m3u8(m3u8_url, video_id, ext, m3u8_id=None, headers=None, fatal=False):
            return [{
                'format_id': f'{m3u8_id}-1000',
                'url': m3u8_url,
                'ext': ext,
                'tbr': 1000,
                'http_headers': dict(headers or {}),
            }]

        with patch.object(ie, '_download_webpage', return_value=sample_html):
            with patch.object(ie, '_download_webpage_handle', side_effect=fake_handle) as mock_handle:
                with patch.object(ie, '_extract_m3u8_formats', side_effect=fake_m3u8) as mock_m3u8:
                    info = ie._real_extract('https://jav.guru/1089298/soan-042-sample/')

        called_targets = [call.args[0] for call in mock_handle.call_args_list]
        self.assertIn('https://jav.guru/searcho/?xr=321cba', called_targets)
        self.assertIn('https://jav.guru/searcho/?er=654fed', called_targets)
        for call in mock_handle.call_args_list:
            self.assertEqual(call.kwargs['headers']['User-Agent'], ie._STREAM_UA)
        for call in mock_m3u8.call_args_list:
            self.assertEqual(call.kwargs['headers']['User-Agent'], ie._STREAM_UA)

        self.assertEqual(info['id'], '1089298')
        self.assertEqual(info['title'], '[SOAN-042] My wife’s sample title')
        self.assertEqual(info['upload_date'], '20191007')
        self.assertEqual(info['uploader'], 'Mountain and Sky')
        self.assertEqual(info['view_count'], 19734)
        self.assertEqual(info['duration'], 8520)
        self.assertEqual(info['thumbnail'], poster)
        self.assertEqual(len(info['formats']), 2)
        origins = {fmt['http_headers']['Origin'] for fmt in info['formats']}
        self.assertEqual(origins, {'https://javclan.com', 'https://streamhihi.com'})
        for fmt in info['formats']:
            self.assertEqual(fmt['http_headers']['User-Agent'], ie._STREAM_UA)
            self.assertTrue(fmt['http_headers']['Referer'].startswith(fmt['http_headers']['Origin'] + '/'))

    def test_javguru_falls_back_when_primary_server_fails(self):
        from core.extractor import JavGuruIE

        ie = JavGuruIE()
        sb_searcho = 'https://jav.guru/searcho/?xd=abc123'
        lu_searcho = 'https://jav.guru/searcho/?ed=def456'
        sample_html = (
            '<a data-localize="srv_sb">STREAM SB</a>'
            '<a data-localize="srv_lu">STREAM LU</a>'
            f'<script>var srv_sb = {{"iframe_url":"{self._build_b64(sb_searcho)}"}};</script>'
            f'<script>var srv_lu = {{"iframe_url":"{self._build_b64(lu_searcho)}"}};</script>'
            '<h1 class="titl">TEST-001</h1>'
        )

        def fake_handle(target_url, video_id, **kwargs):
            if '?xr=321cba' in target_url:
                raise RuntimeError('Network error')
            return (
                '{"file":"https://cdn.lu.example/master.m3u8"}',
                self._make_fake_urlh('https://streamhihi.com/e/ok1'),
            )

        with patch.object(ie, '_download_webpage', return_value=sample_html):
            with patch.object(ie, '_download_webpage_handle', side_effect=fake_handle):
                with patch.object(
                    ie,
                    '_extract_m3u8_formats',
                    return_value=[{'format_id': 'stream_lu-720', 'url': 'https://cdn.lu.example/master.m3u8', 'ext': 'mp4'}],
                ):
                    info = ie._real_extract('https://jav.guru/1089298/test-001/')

        self.assertEqual(len(info['formats']), 1)
        self.assertEqual(info['formats'][0]['format_id'], 'stream_lu-720')

    def test_javguru_raises_on_missing_servers(self):
        from yt_dlp.utils import ExtractorError
        from core.extractor import JavGuruIE

        ie = JavGuruIE()
        with patch.object(ie, '_download_webpage', return_value='<html><body>No servers</body></html>'):
            with self.assertRaises(ExtractorError):
                ie._real_extract('https://jav.guru/1089298/test-001/')

    def test_javguru_raises_when_all_servers_fail(self):
        from yt_dlp.utils import ExtractorError
        from core.extractor import JavGuruIE

        ie = JavGuruIE()
        sb_searcho = 'https://jav.guru/searcho/?xd=abc123'
        sample_html = f'<script>var srv_sb = {{"iframe_url":"{self._build_b64(sb_searcho)}"}};</script>'
        with patch.object(ie, '_download_webpage', return_value=sample_html):
            with patch.object(ie, '_download_webpage_handle', return_value=None):
                with self.assertRaises(ExtractorError):
                    ie._real_extract('https://jav.guru/1089298/test-001/')


class TestCookielessFirstStrategy(unittest.TestCase):
    """Verifica que todas las descargas intenten primero sin cookies y usen cookies solo como fallback."""

    def test_get_raw_info_tries_clean_first_then_cookie_fallback(self):
        """get_raw_info primero intenta sin cookies; si falla, reintenta con cookies."""
        url = "https://kick.com/streamer/videos/12345"
        mock_info = {'title': 'Kick VOD', 'id': '12345', 'entries': []}

        # Simular: intento 1 (sin cookies) -> (None, None); intento 2 (con cookies) -> (mock_info, None)
        with patch('core.extractor.extract_info_with_client_fallback', side_effect=[(None, None), (mock_info, None)]) as mock_extract:
            with patch('core.extractor.get_cookie_opts', return_value={'cookiefile': 'cookies/cookies_kick.txt'}):
                info = get_raw_info(url)
                self.assertIsNotNone(info)
                self.assertTrue(info.get('_used_cookies'))
                self.assertEqual(mock_extract.call_count, 2)
                # La primera llamada debió ser sin cookiefile
                first_opts = mock_extract.call_args_list[0][1]['base_ydl_opts']
                self.assertNotIn('cookiefile', first_opts)
                # La segunda llamada debió incluir cookiefile
                second_opts = mock_extract.call_args_list[1][1]['base_ydl_opts']
                self.assertIn('cookiefile', second_opts)

    def test_download_video_tries_clean_first_then_cookie_fallback(self):
        """download_video primero intenta sin cookies; si falla, reintenta con cookies."""
        url = "https://www.youtube.com/watch?v=mock123"
        downloader = UniversalDownloader(output_path="Descargas_Test")
        mock_info = {
            'id': 'mock123',
            'title': 'Test Video',
            'duration': 60,
            'entries': [{'id': 'mock123', 'title': 'Test Video', 'duration': 60}],
            'formats': [{'format_id': '18', 'ext': 'mp4'}]
        }

        with patch('core.downloader.extract_info_with_client_fallback', side_effect=[(None, None), (mock_info, 'ios')]) as mock_extract:
            with patch.object(downloader, '_get_cookie_opts', return_value={'cookiefile': 'cookies/cookies_youtube.txt'}):
                with patch('yt_dlp.YoutubeDL'):
                    success = downloader.download_video(url, use_archive=False, notify=False)
                    self.assertTrue(success)
                    self.assertEqual(mock_extract.call_count, 2)
                    first_opts = mock_extract.call_args_list[0][1]['base_ydl_opts']
                    self.assertNotIn('cookiefile', first_opts)
                    second_opts = mock_extract.call_args_list[1][1]['base_ydl_opts']
                    self.assertIn('cookiefile', second_opts)


class TestTwitterAndCookieIsolationFixes(unittest.TestCase):
    """Covers isolated cookie copies, Twitter/X output template, check_formats, archived embeds, and error details."""

    def test_isolated_cookie_opts_copies_and_cleans_up(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            orig_file = Path(tmpdir) / "cookies_x.txt"
            orig_file.write_text(SAMPLE_TWITTER_AUTH_COOKIES, encoding='utf-8')
            temp_copy_path = None

            with isolated_cookie_opts({'cookiefile': str(orig_file)}) as safe_opts:
                temp_copy_path = Path(safe_opts['cookiefile'])
                self.assertNotEqual(temp_copy_path.resolve(), orig_file.resolve())
                self.assertEqual(temp_copy_path.name, "cookies_x.txt")
                self.assertTrue(temp_copy_path.exists())
                # Simulate yt-dlp overwriting the cookie file on exit
                temp_copy_path.write_text("MUTATED", encoding='utf-8')

            self.assertFalse(temp_copy_path.exists())
            self.assertFalse(temp_copy_path.parent.exists())
            self.assertEqual(orig_file.read_text(encoding='utf-8'), SAMPLE_TWITTER_AUTH_COOKIES)

    def test_isolated_cookie_opts_passes_through_missing_file(self):
        opts_in = {'cookiefile': 'cookies/nonexistent_mock.txt'}
        with isolated_cookie_opts(opts_in) as safe_opts:
            self.assertEqual(safe_opts['cookiefile'], 'cookies/nonexistent_mock.txt')
            self.assertIsNot(safe_opts, opts_in)

    def test_output_template_twitter_includes_id_and_cap(self):
        downloader = UniversalDownloader(output_path="Descargas_Test")
        target = Path("Descargas_Test/Videos/Twitter")
        self.assertEqual(
            downloader._get_output_template(target, PlatformType.TWITTER),
            str(target / "%(title).120B [%(id)s].%(ext)s"),
        )
        self.assertEqual(
            downloader._get_output_template(target, PlatformType.TWITTER, prefix="001 - "),
            str(target / "001 - %(title).120B [%(id)s].%(ext)s"),
        )
        self.assertEqual(
            downloader._get_output_template(target, PlatformType.YOUTUBE),
            str(target / "%(title)s.%(ext)s"),
        )
        self.assertEqual(
            downloader._get_output_template(target, PlatformType.GENERIC),
            str(target / "%(title).160B.%(ext)s"),
        )

    def test_download_video_twitter_sets_check_formats_and_skips_archived_embed(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            downloader = UniversalDownloader(output_path=tmpdir, use_archive=True)
            downloader.archive_file.write_text("twitter 2113685376871325696\n", encoding='utf-8')
            url = "https://x.com/anston_nicholas/status/2113694501671961044/video/1"
            archived_info = {
                'id': '2113685376871325696',
                'title': 'Archived embedded video',
                'ext': None,
            }
            test_console = Console(file=StringIO(), force_terminal=False)
            downloader.console = test_console

            with patch('core.downloader.extract_info_with_client_fallback', return_value=(archived_info, None)) as mock_extract:
                with patch('yt_dlp.YoutubeDL') as mock_ydl:
                    ok = downloader.download_video(url, use_archive=True, notify=False)

            self.assertTrue(ok)
            opts_passed = mock_extract.call_args.kwargs['base_ydl_opts']
            self.assertEqual(opts_passed.get('check_formats'), 'selected')
            mock_ydl.return_value.__enter__.return_value.process_ie_result.assert_not_called()
            self.assertIn("Descarga Omitida", test_console.file.getvalue())

    def test_twitter_error_displays_technical_detail(self):
        test_console = Console(file=StringIO(), force_terminal=False)
        fake_err = Exception("HTTP Error 503: Response object too large")
        handle_download_error(
            fake_err,
            "https://x.com/Arief98350545/status/2133578223518937564/video/1",
            console_instance=test_console,
        )
        output = test_console.file.getvalue()
        self.assertIn("cookies_x.txt", output)
        self.assertIn("cookies_twitter.txt", output)
        self.assertIn("HTTP Error 503: Response object too large", output)


if __name__ == '__main__':
    unittest.main()

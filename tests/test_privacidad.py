"""Privacidad: aviso, borrado de datos desde el bot y desde la web, retención y páginas legales. Sin red."""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "api"))
os.environ.setdefault("SUPABASE_URL", "x")
os.environ.setdefault("SUPABASE_SERVICE_KEY", "x")
os.environ.setdefault("TELEGRAM_BOT_TOKEN", "tok")

import cuotas as cu  # noqa: E402
import main  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


def sb_espia():
    """Supabase de mentira que anota qué tablas y operaciones se usan."""
    sb = mock.MagicMock()
    sb.llamadas = []

    def tabla(nombre):
        t = mock.MagicMock()
        t.select.return_value.eq.return_value.order.return_value.limit.return_value.execute.return_value.data = []
        t.select.return_value.eq.return_value.limit.return_value.execute.return_value.data = []
        t.select.return_value.execute.return_value.data = []
        t.delete.side_effect = lambda: (sb.llamadas.append((nombre, "delete")), t.delete.return_value)[1]
        t.update.side_effect = lambda c: (sb.llamadas.append((nombre, "update", c)), t.update.return_value)[1]
        t.insert.side_effect = lambda f: (sb.llamadas.append((nombre, "insert")), t.insert.return_value)[1]
        return t

    sb.table.side_effect = tabla
    return sb


class BotPrivacidad(unittest.TestCase):
    def setUp(self):
        cu._MEM.clear()
        self.enviados = []
        self.sb = sb_espia()
        for p in (mock.patch.dict(os.environ, {"TELEGRAM_CHAT_ID": "999"}),
                  mock.patch.object(main, "create_client", return_value=self.sb),
                  mock.patch.object(main, "enviar_progreso_tg", return_value=1),
                  mock.patch.object(main, "enviar_respuesta_tg",
                                    side_effect=lambda t, c, m, r, b=None: self.enviados.append((r, b)))):
            p.start()

    def tearDown(self):
        mock.patch.stopall()

    def preguntar(self, texto):
        main.procesar_consulta_telegram("tok", "42", texto, 1)

    def test_privacidad_resume_retencion_y_da_enlaces_y_contacto(self):
        self.preguntar("/privacidad")
        texto = self.enviados[-1][0]
        for esperado in ("7 días", "privacidad.html", "terminos.html", "Giancarlo_2810@hotmail.com", "/borrarmisdatos"):
            self.assertIn(esperado, texto)

    def test_borrar_pide_confirmacion_y_no_borra_nada_antes(self):
        self.preguntar("/borrarmisdatos")
        texto, botones = self.enviados[-1]
        self.assertEqual([b["callback_data"] for b in botones[0]], ["priv:borrar", "priv:no"])
        # (memoria_chat sí tiene un delete rutinario de lo caducado: no cuenta)
        self.assertFalse([c for c in self.sb.llamadas if c[0] in ("pais_chat", "vinculos_telegram", "cuota_chat")])

    def test_confirmar_borra_todo_y_no_vuelve_a_guardar_la_conversacion(self):
        self.sb.llamadas.clear()
        self.preguntar("/borrarmisdatos confirmar")
        hechas = {(c[0], c[1]) for c in self.sb.llamadas}
        self.assertIn(("memoria_chat", "delete"), hechas)
        self.assertIn(("pais_chat", "delete"), hechas)
        self.assertIn(("vinculos_telegram", "update"), hechas)
        cuota = [c for c in self.sb.llamadas if c[0] == "cuota_chat" and c[1] == "update"]
        self.assertEqual(cuota[0][2], {"nombre": None, "solicitud_pendiente": False})
        self.assertNotIn(("memoria_chat", "insert"), hechas)  # tras borrar, no se escribe la conversación de nuevo
        self.assertIn("borré tu historial", self.enviados[-1][0])

    def test_cancelar_no_toca_nada(self):
        self.sb.llamadas.clear()
        self.preguntar("/cancelar")
        self.assertFalse([c for c in self.sb.llamadas if c[0] in ("pais_chat", "vinculos_telegram", "cuota_chat")])

    def test_botones_del_webhook(self):
        with mock.patch.object(main, "procesar_consulta_telegram") as proc, mock.patch.object(main.requests, "post"):
            c = TestClient(main.app)
            for dato, esperado in (("priv:borrar", "/borrarmisdatos confirmar"), ("priv:no", "/cancelar")):
                c.post("/telegram-webhook", json={"callback_query": {"id": "c", "data": dato, "message": {"chat": {"id": 5}}}})
                self.assertEqual(proc.call_args[0][2], esperado)


class RetencionYMinimizacion(unittest.TestCase):
    def setUp(self):
        cu._MEM.clear()
        self.sb = mock.Mock()
        self.sb.table.side_effect = RuntimeError("sin tabla: se usa el respaldo en memoria")

    def test_las_conversaciones_se_guardan_7_dias(self):
        self.assertEqual(main.MEMORIA_DIAS, 7)

    def test_el_nombre_solo_se_guarda_al_pedir_mas_y_se_borra_al_resolver(self):
        with mock.patch.dict(os.environ, {"TELEGRAM_CHAT_ID": "999"}):
            for _ in range(10):
                cu.consumir(self.sb, "1", "Ana (@ana)")
            self.assertIsNone(cu._MEM["1"].get("nombre"))
            cu.pedir_mas(self.sb, "1", "Ana (@ana)")
            self.assertEqual(cu._MEM["1"]["nombre"], "Ana (@ana)")
            previa = cu.resolver(self.sb, "1", aprobar=True)
            self.assertEqual(previa["nombre"], "Ana (@ana)")  # el admin sí ve quién era
            self.assertIsNone(cu._MEM["1"]["nombre"])


class RetencionDelCupo(unittest.TestCase):
    def test_se_purgan_los_contadores_inactivos_en_cada_uso(self):
        cu._MEM.clear()
        sb = sb_espia()
        with mock.patch.dict(os.environ, {"TELEGRAM_CHAT_ID": "999"}):
            cu.consumir(sb, "1")
        borrados = [c for c in sb.llamadas if c[0] == "cuota_chat" and c[1] == "delete"]
        self.assertEqual(len(borrados), 1)
        self.assertEqual(cu.RETENCION_DIAS, 365)


class EliminarCuenta(unittest.TestCase):
    def _post(self, vinculos, token="bueno", falla_borrado=False):
        sb = sb_espia()
        sb.table.side_effect = None
        base = sb_espia().table

        def tabla(nombre):
            t = base(nombre)
            if nombre == "vinculos_telegram":
                t.select.return_value.eq.return_value.execute.return_value.data = vinculos
            return t
        sb.table.side_effect = tabla

        def get_user(t):
            if t == "malo":
                raise RuntimeError("sesión inválida")
            return mock.Mock(user=mock.Mock(id="u1"))
        sb.auth.get_user.side_effect = get_user
        if falla_borrado:
            sb.auth.admin.delete_user.side_effect = RuntimeError("fallo")
        with mock.patch.object(main, "create_client", return_value=sb), mock.patch.object(main, "borrar_datos_chat") as borrar:
            headers = {"Authorization": "Bearer " + token} if token else {}
            r = TestClient(main.app).post("/cuenta/eliminar", headers=headers)
        return r, sb, borrar

    def test_borra_la_cuenta_y_los_datos_del_chat_vinculado(self):
        r, sb, borrar = self._post([{"chat_id": "42"}])
        self.assertEqual((r.status_code, r.json()), (200, {"eliminada": True}))
        borrar.assert_called_once()
        self.assertEqual(borrar.call_args[0][1], "42")
        sb.auth.admin.delete_user.assert_called_once_with("u1")

    def test_sin_telegram_vinculado_borra_solo_la_cuenta(self):
        r, sb, borrar = self._post([])
        self.assertEqual(r.status_code, 200)
        borrar.assert_not_called()
        sb.auth.admin.delete_user.assert_called_once_with("u1")

    def test_sin_sesion_o_con_sesion_falsa_no_borra_nada(self):
        for token in ("", "malo"):
            r, sb, borrar = self._post([{"chat_id": "42"}], token=token)
            self.assertEqual(r.status_code, 401)
            sb.auth.admin.delete_user.assert_not_called()
            borrar.assert_not_called()

    def test_si_falla_el_borrado_responde_error_y_no_dice_que_se_elimino(self):
        r, _, _ = self._post([], falla_borrado=True)
        self.assertEqual(r.status_code, 500)


class PaginasLegales(unittest.TestCase):
    def leer(self, nombre):
        return (ROOT / "public" / nombre).read_text(encoding="utf-8")

    def test_aviso_de_privacidad_tiene_lo_esencial(self):
        t = self.leer("privacidad.html")
        for esperado in ("Giancarlo De Las Casas", "Giancarlo_2810@hotmail.com", "España", "7 días", "aepd.es",
                         "14 años", "OpenAI", "Gemini", "Supabase", "Irlanda", "/borrarmisdatos", "Eliminar mi cuenta",
                         "proyecto académico"):
            self.assertIn(esperado, t, esperado)

    def test_terminos_aclaran_que_no_es_un_sistema_oficial(self):
        t = self.leer("terminos.html")
        for esperado in ("no es un sistema oficial de alerta", "no predice terremotos", "protección civil", "14 años"):
            self.assertIn(esperado, t, esperado)

    def test_la_web_exige_aceptar_y_enlaza_las_paginas(self):
        t = self.leer("index.html")
        for esperado in ('id="acepto"', "/privacidad.html", "/terminos.html", "acepta_aviso", "eliminarCuenta", "/cuenta/eliminar",
                         'id="aviso-fondo"', "exigirAceptacion", "VERSION_AVISO", "aceptarAviso", "rechazarAviso",
                         "TURNSTILE_SITE_KEY", "captchaToken", 'id="captcha-box"', "exigeCaptcha"):
            self.assertIn(esperado, t, esperado)


if __name__ == "__main__":
    unittest.main()

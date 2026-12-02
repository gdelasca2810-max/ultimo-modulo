"""Tope global diario de preguntas con IA: protege el gasto aunque alguien cree muchas cuentas de Telegram. Sin red."""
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

ADMIN = "999"


def sin_tabla():
    """Supabase sin la tabla de cupo: todo el estado va al respaldo en memoria."""
    sb = mock.MagicMock()
    sb.table.side_effect = lambda n: (_ for _ in ()).throw(RuntimeError("sin tabla")) if n == "cuota_chat" else mock.DEFAULT
    return sb


class Contador(unittest.TestCase):
    def setUp(self):
        cu._MEM.clear()
        cu._TOPE_AVISADO["dia"] = None
        self.sb = sin_tabla()
        for p in (mock.patch.dict(os.environ, {"TELEGRAM_CHAT_ID": ADMIN}), mock.patch.object(cu, "LIMITE_DIARIO", 3)):
            p.start()

    def tearDown(self):
        mock.patch.stopall()

    def test_el_tope_corta_aunque_cada_chat_tenga_cupo_propio(self):
        for chat in ("a", "b", "c"):
            self.assertTrue(cu.ia_disponible(self.sb))
            self.assertTrue(cu.consumir(self.sb, chat))
        self.assertFalse(cu.ia_disponible(self.sb))  # un 4.º chat, con sus 10 preguntas intactas, ya no puede
        self.assertEqual(cu.restantes(self.sb, "d"), 10)

    def test_el_admin_no_cuenta_ni_se_bloquea(self):
        for _ in range(10):
            self.assertTrue(cu.consumir(self.sb, ADMIN))
        self.assertTrue(cu.ia_disponible(self.sb))

    def test_reembolsar_tambien_libera_el_contador_global(self):
        cu.consumir(self.sb, "a")
        cu.consumir(self.sb, "b")
        cu.consumir(self.sb, "c")
        self.assertFalse(cu.ia_disponible(self.sb))
        cu.devolver(self.sb, "c")
        self.assertTrue(cu.ia_disponible(self.sb))

    def test_avisa_una_sola_vez_al_llegar_al_tope(self):
        cu.consumir(self.sb, "a")
        self.assertFalse(cu.tope_recien_alcanzado(self.sb))
        cu.consumir(self.sb, "b")
        cu.consumir(self.sb, "c")
        self.assertTrue(cu.tope_recien_alcanzado(self.sb))
        self.assertFalse(cu.tope_recien_alcanzado(self.sb))

    def test_el_contador_es_por_dia(self):
        self.assertRegex(cu._fila_global(self.sb)["chat_id"], r"^global:\d{4}-\d{2}-\d{2}$")

    def test_tope_cero_significa_sin_tope(self):
        with mock.patch.object(cu, "LIMITE_DIARIO", 0):
            for i in range(30):
                self.assertTrue(cu.consumir(self.sb, f"x{i}"))
            self.assertTrue(cu.ia_disponible(self.sb))


class FlujoEnElBot(unittest.TestCase):
    def setUp(self):
        cu._MEM.clear()
        cu._TOPE_AVISADO["dia"] = None
        main._USO_CHATS.clear()
        self.sb = sin_tabla()
        self.enviados = []  # (chat, texto)
        for p in (mock.patch.dict(os.environ, {"TELEGRAM_CHAT_ID": ADMIN, "OPENAI_API_KEY": "x"}),
                  mock.patch.object(cu, "LIMITE_DIARIO", 2),
                  mock.patch.object(main, "create_client", return_value=self.sb),
                  mock.patch.object(main, "enviar_progreso_tg", return_value=1),
                  mock.patch.object(main, "enviar_respuesta_tg",
                                    side_effect=lambda tok, chat, msg, texto, botones=None: self.enviados.append((chat, texto))),
                  mock.patch.object(main, "evaluar_zonas_db", return_value=[]),
                  mock.patch.object(main, "recuperar_conocimiento", return_value=[])):
            p.start()
        self.llm = mock.patch.object(main, "llamar_llm", return_value=("RESPUESTA IA", [])).start()

    def tearDown(self):
        mock.patch.stopall()

    def preguntar(self, chat, texto):
        main.procesar_consulta_telegram("tok", chat, texto, 1)

    def test_con_el_tope_alcanzado_la_ia_se_pausa_sin_gastar_el_cupo_del_usuario(self):
        self.preguntar("1", "explícame qué es una falla geológica")
        self.preguntar("2", "explícame qué es una subducción")
        self.assertEqual(self.llm.call_count, 2)
        avisos = [e for e in self.enviados if e[0] == ADMIN]
        self.assertEqual(len(avisos), 1)
        self.assertIn("tope diario", avisos[0][1])
        self.preguntar("3", "explícame qué es un tsunami")
        self.assertIn("en pausa por hoy", self.enviados[-1][1])
        self.assertEqual(self.llm.call_count, 2)  # no se llamó a la IA
        self.assertEqual(cu.restantes(self.sb, "3"), 10)  # y no se le descontó nada

    def test_lo_gratis_sigue_funcionando_con_la_ia_en_pausa(self):
        self.preguntar("1", "explícame qué es una falla geológica")
        self.preguntar("2", "explícame qué es una subducción")
        for texto in ("/ayuda", "/seguridad", "qué hacer antes durante y después de un sismo"):
            self.preguntar("3", texto)
            self.assertNotIn("en pausa", self.enviados[-1][1], texto)

    def test_el_admin_sigue_pudiendo_preguntar_con_el_tope_alcanzado(self):
        self.preguntar("1", "explícame qué es una falla geológica")
        self.preguntar("2", "explícame qué es una subducción")
        self.preguntar(ADMIN, "explícame qué es un volcán submarino")
        self.assertIn("RESPUESTA IA", self.enviados[-1][1])


if __name__ == "__main__":
    unittest.main()

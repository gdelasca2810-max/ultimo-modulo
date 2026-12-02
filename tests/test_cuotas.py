"""Cupo de 10 preguntas con IA por chat, solicitud de más y aprobación del admin por Telegram. Sin red."""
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


class _Q:
    """Tabla en memoria con la parte de la API de Supabase que usa cuotas.py."""
    def __init__(self, filas):
        self.filas, self.modo, self.filtro, self.cambios = filas, None, None, None

    def select(self, *a):
        self.modo = "select"
        return self

    def insert(self, fila):
        self.modo, self.cambios = "insert", fila
        return self

    def update(self, cambios):
        self.modo, self.cambios = "update", cambios
        return self

    def eq(self, col, val):
        self.filtro = (col, val)
        return self

    def limit(self, n):
        return self

    def execute(self):
        if self.modo == "insert":
            self.filas.append(dict(self.cambios))
            return mock.Mock(data=[self.cambios])
        donde = [f for f in self.filas if f.get(self.filtro[0]) == self.filtro[1]] if self.filtro else list(self.filas)
        if self.modo == "update":
            for f in donde:
                f.update(self.cambios)
        return mock.Mock(data=[dict(f) for f in donde])


class SBMemoria:
    def __init__(self):
        self.cuota_chat = []

    def table(self, nombre):
        if nombre == "cuota_chat":
            return _Q(self.cuota_chat)
        q = mock.MagicMock()
        q.select.return_value.eq.return_value.order.return_value.limit.return_value.execute.return_value.data = []
        q.select.return_value.eq.return_value.limit.return_value.execute.return_value.data = []
        q.select.return_value.execute.return_value.data = []
        return q


class Logica(unittest.TestCase):
    def setUp(self):
        cu._MEM.clear()
        self.sb = SBMemoria()
        self.env = mock.patch.dict(os.environ, {"TELEGRAM_CHAT_ID": ADMIN})
        self.env.start()

    def tearDown(self):
        self.env.stop()

    def test_diez_preguntas_y_la_once_se_niega(self):
        resultados = [cu.consumir(self.sb, "1") for _ in range(11)]
        self.assertEqual(resultados, [True] * 10 + [False])
        self.assertEqual(cu.restantes(self.sb, "1"), 0)

    def test_cada_chat_tiene_su_cupo_y_el_admin_no_tiene_limite(self):
        for _ in range(10):
            cu.consumir(self.sb, "1")
        self.assertTrue(cu.consumir(self.sb, "2"))
        for _ in range(50):
            self.assertTrue(cu.consumir(self.sb, ADMIN))
        self.assertIsNone(cu.restantes(self.sb, ADMIN))

    def test_solicitud_aprobada_suma_diez_y_solo_una_vez(self):
        for _ in range(10):
            cu.consumir(self.sb, "1")
        self.assertFalse(cu.pedir_mas(self.sb, "1", "Ana")["ya_pendiente"])
        self.assertTrue(cu.pedir_mas(self.sb, "1", "Ana")["ya_pendiente"])  # no se duplica
        self.assertIsNotNone(cu.resolver(self.sb, "1", aprobar=True))
        self.assertIsNone(cu.resolver(self.sb, "1", aprobar=True))  # boton repetido: no suma otra vez
        self.assertEqual(cu.restantes(self.sb, "1"), 10)

    def test_rechazo_no_suma_y_permite_volver_a_pedir(self):
        for _ in range(10):
            cu.consumir(self.sb, "1")
        cu.pedir_mas(self.sb, "1", "Ana")
        cu.resolver(self.sb, "1", aprobar=False)
        self.assertEqual(cu.restantes(self.sb, "1"), 0)
        self.assertFalse(cu.pedir_mas(self.sb, "1", "Ana")["ya_pendiente"])

    def test_sin_la_tabla_usa_el_respaldo_en_memoria(self):
        roto = mock.Mock()
        roto.table.side_effect = RuntimeError("no existe la tabla")
        resultados = [cu.consumir(roto, "5") for _ in range(11)]
        self.assertEqual(resultados, [True] * 10 + [False])

    def test_aviso_de_pocas_restantes(self):
        for _ in range(7):
            cu.consumir(self.sb, "1")
        self.assertIn("Te quedan 3", cu.nota_restantes(self.sb, "1"))
        for _ in range(3):
            cu.consumir(self.sb, "1")
        self.assertIn("última pregunta", cu.nota_restantes(self.sb, "1"))


class FlujoEnElBot(unittest.TestCase):
    def setUp(self):
        cu._MEM.clear()
        self.sb = SBMemoria()
        self.enviados = []  # (chat_id, texto, botones)
        main._USO_CHATS.clear()
        parches = [
            mock.patch.dict(os.environ, {"TELEGRAM_CHAT_ID": ADMIN, "OPENAI_API_KEY": "x"}),
            mock.patch.object(main, "create_client", return_value=self.sb),
            mock.patch.object(main, "enviar_progreso_tg", return_value=1),
            mock.patch.object(main, "enviar_respuesta_tg",
                              side_effect=lambda tok, chat, msg, texto, botones=None: self.enviados.append((chat, texto, botones))),
            mock.patch.object(main, "evaluar_zonas_db", return_value=[]),
            mock.patch.object(main, "recuperar_conocimiento", return_value=[]),
        ]
        for p in parches:
            p.start()
        self.llm = mock.patch.object(main, "llamar_llm", return_value=("RESPUESTA IA", [])).start()

    def tearDown(self):
        mock.patch.stopall()

    def preguntar(self, chat, texto, remitente=""):
        main.procesar_consulta_telegram("tok", chat, texto, 1, None, remitente)
        return self.enviados[-1]

    def test_diez_preguntas_con_ia_y_luego_pide_aprobacion(self):
        for i in range(10):
            self.assertIn("RESPUESTA IA", self.preguntar("1", f"explícame qué es la subducción {i}", "Ana")[1])
        chat, texto, botones = self.preguntar("1", "y qué es un tsunami?")
        self.assertIn("Ya usaste tus 10 preguntas con IA", texto)
        self.assertEqual(botones[0][0]["callback_data"], "cuota:pedir")
        self.assertEqual(self.llm.call_count, 10)  # la 11 no gastó IA

    def test_lo_gratis_sigue_funcionando_sin_cupo(self):
        for _ in range(10):
            cu.consumir(self.sb, "1")
        for texto in ("/ayuda", "/seguridad", "/cuota", "qué hacer antes durante y después de un sismo"):
            chat, respuesta, _ = self.preguntar("1", texto)
            self.assertNotIn("Ya usaste tus 10", respuesta, texto)
        self.assertEqual(self.llm.call_count, 0)

    def test_pedir_mas_avisa_al_admin_que_aprueba_y_se_notifica_al_usuario(self):
        for _ in range(10):
            cu.consumir(self.sb, "1", "Ana (@ana)")
        self.preguntar("1", "/pedirmas", "Ana (@ana)")
        aviso = [e for e in self.enviados if e[0] == ADMIN][-1]
        self.assertIn("Solicitud de 10 preguntas más", aviso[1])
        self.assertIn("Ana (@ana)", aviso[1])
        self.assertEqual([b["callback_data"] for b in aviso[2][0]], ["adm:ok:1", "adm:no:1"])
        self.preguntar(ADMIN, "/admin ok 1")
        self.assertIn("Aprobadas 10", [e for e in self.enviados if e[0] == ADMIN][-1][1])
        self.assertIn("Aprobado", [e for e in self.enviados if e[0] == "1"][-1][1])
        self.assertEqual(cu.restantes(self.sb, "1"), 10)

    def test_solo_el_admin_puede_aprobar(self):
        for _ in range(10):
            cu.consumir(self.sb, "1")
        cu.pedir_mas(self.sb, "1", "Ana")
        main.procesar_consulta_telegram("tok", "2", "/admin ok 1", 1)  # otro usuario intenta aprobarla: se ignora en silencio
        self.assertEqual(self.enviados, [])
        self.assertEqual(cu.restantes(self.sb, "1"), 0)

    def test_rechazo_avisa_al_usuario(self):
        for _ in range(10):
            cu.consumir(self.sb, "1")
        cu.pedir_mas(self.sb, "1", "Ana")
        self.preguntar(ADMIN, "/admin no 1")
        self.assertIn("no pude darte más", [e for e in self.enviados if e[0] == "1"][-1][1])
        self.assertEqual(cu.restantes(self.sb, "1"), 0)

    def test_olvidar_no_reinicia_el_cupo(self):
        for _ in range(10):
            cu.consumir(self.sb, "1")
        main.olvidar_memoria(self.sb, "1")
        self.assertEqual(cu.restantes(self.sb, "1"), 0)

    def test_el_admin_pregunta_sin_limite(self):
        for i in range(15):
            self.assertIn("RESPUESTA IA", self.preguntar(ADMIN, f"explícame algo distinto {i}")[1])

    def test_botones_del_webhook(self):
        with mock.patch.object(main, "procesar_consulta_telegram") as proc, \
                mock.patch.object(main.requests, "post"):
            from fastapi.testclient import TestClient
            c = TestClient(main.app)
            for dato, esperado in (("cuota:pedir", "/pedirmas"), ("adm:ok:1", "/admin ok 1"), ("adm:no:1", "/admin no 1")):
                c.post("/telegram-webhook", json={"callback_query": {"id": "c", "data": dato,
                       "from": {"first_name": "Ana", "username": "ana"}, "message": {"chat": {"id": 5}}}})
                self.assertEqual(proc.call_args[0][2], esperado)
            self.assertEqual(proc.call_args[0][5], "Ana (@ana)")


if __name__ == "__main__":
    unittest.main()

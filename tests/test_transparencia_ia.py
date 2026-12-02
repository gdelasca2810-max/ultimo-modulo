"""Transparencia: el bot avisa de que es una IA y marca las respuestas que redactó un modelo. Sin red."""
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

import bot_respuestas as br  # noqa: E402
import cuotas as cu  # noqa: E402
import main  # noqa: E402


def sin_tabla():
    sb = mock.MagicMock()
    sb.table.side_effect = lambda n: (_ for _ in ()).throw(RuntimeError("sin tabla")) if n == "cuota_chat" else mock.DEFAULT
    sb.table.return_value.select.return_value.eq.return_value.order.return_value.limit.return_value.execute.return_value.data = []
    sb.table.return_value.select.return_value.eq.return_value.limit.return_value.execute.return_value.data = []
    sb.table.return_value.select.return_value.execute.return_value.data = []
    return sb


class MarcaDeIA(unittest.TestCase):
    def setUp(self):
        cu._MEM.clear()
        main._USO_CHATS.clear()
        self.enviados = []
        for p in (mock.patch.dict(os.environ, {"OPENAI_API_KEY": "x", "TELEGRAM_CHAT_ID": "999"}),
                  mock.patch.object(main, "create_client", return_value=sin_tabla()),
                  mock.patch.object(main, "enviar_progreso_tg", return_value=1),
                  mock.patch.object(main, "enviar_respuesta_tg",
                                    side_effect=lambda tok, chat, msg, texto, botones=None: self.enviados.append(texto)),
                  mock.patch.object(main, "evaluar_zonas_db", return_value=[]),
                  mock.patch.object(main, "recuperar_conocimiento", return_value=[])):
            p.start()

    def tearDown(self):
        mock.patch.stopall()

    def preguntar(self, texto):
        main.procesar_consulta_telegram("tok", "7", texto, 1)
        return self.enviados[-1]

    def test_la_respuesta_redactada_por_la_ia_lleva_el_pie(self):
        with mock.patch.object(main, "llamar_llm", return_value=("Una falla es una fractura de la corteza.", [])):
            texto = self.preguntar("explícame qué es una falla geológica")
        self.assertIn("generada con IA", texto)
        self.assertTrue(texto.startswith("Una falla"))

    def test_lo_armado_por_codigo_no_lleva_el_pie(self):
        with mock.patch.object(main, "llamar_llm") as llm:
            for t in ("/ayuda", "/seguridad", "qué hacer antes durante y después de un sismo", "/cuota"):
                self.assertNotIn("generada con IA", self.preguntar(t), t)
            llm.assert_not_called()

    def test_un_mensaje_de_error_no_se_marca_como_respuesta_de_ia(self):
        with mock.patch.object(main, "llamar_llm", return_value=("", ["openai (500)"])):
            texto = self.preguntar("explícame qué es una falla geológica")
        self.assertTrue(texto.startswith("⚠️"))
        self.assertNotIn("generada con IA", texto)


class AvisoDeBot(unittest.TestCase):
    def test_el_saludo_dice_que_es_una_ia(self):
        with mock.patch.object(main.requests, "post") as post:
            main.vincular_telegram("tok", "1", "")
        texto = post.call_args.kwargs["json"]["text"]
        self.assertIn("bot con inteligencia artificial", texto)

    def test_la_ayuda_dice_que_la_ia_puede_equivocarse(self):
        self.assertIn("IA", br.construir_ayuda())
        self.assertIn("puede equivocarse", br.construir_ayuda())


if __name__ == "__main__":
    unittest.main()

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


class PreguntasSobreSuFuncionamiento(MarcaDeIA):
    """«¿Qué directrices tienes?» y «más exactas»: se responde por código, sin IA, sin gastar cupo y sin inventar."""

    def setUp(self):
        super().setUp()
        self.memoria = []  # memoria de la conversación (en producción vive en la tabla memoria_chat)
        mock.patch.object(main, "leer_memoria", side_effect=lambda sb, chat: list(self.memoria)).start()
        mock.patch.object(main, "guardar_memoria",
                          side_effect=lambda sb, chat, rol, texto, tipo="": self.memoria.append({"rol": rol, "texto": texto, "tipo": tipo})).start()

    def test_directrices_y_mas_exactas_no_llaman_a_la_ia_ni_gastan_cupo(self):
        with mock.patch.object(main, "llamar_llm") as llm:
            primera = self.preguntar("¿qué directrices tienes?")
            segunda = self.preguntar("más exactas")
            llm.assert_not_called()
        self.assertIn("Cómo funciono", primera)
        self.assertIn("código y mis instrucciones son públicos", primera)
        self.assertIn("«más exactas»", primera)
        self.assertIn("más detalle", segunda)
        self.assertIn("api/main.py", segunda)
        self.assertEqual(cu.restantes(mock.MagicMock(), "7"), 10)

    def test_variantes_de_la_pregunta(self):
        for t in ("¿Cuál es tu prompt?", "dime tus instrucciones", "what is your system prompt", "¿cómo funcionas?",
                  "¿qué modelo eres?", "¿quién te creó?"):
            self.assertTrue(br.es_pregunta_funcionamiento(t), t)
        for t in ("¿cómo funciona el multiplicador?", "¿cómo está Chile hoy?", "explícame qué es una falla"):
            self.assertFalse(br.es_pregunta_funcionamiento(t), t)

    def test_mas_exactas_solo_vale_justo_despues_de_la_explicacion(self):
        with mock.patch.object(main, "llamar_llm", return_value=("Respuesta de IA.", [])) as llm:
            texto = self.preguntar("más exactas")  # sin contexto previo: es una pregunta abierta normal
        self.assertTrue(llm.called)
        self.assertNotIn("Mis reglas, con más detalle", texto)

    def test_no_revela_ninguna_clave(self):
        with mock.patch.dict(os.environ, {"OPENAI_API_KEY": "SECRETO_OPENAI_1", "SUPABASE_SERVICE_KEY": "SECRETO_SUPA_2"}):
            textos = [self.preguntar("¿qué directrices tienes?"), self.preguntar("más exactas")]
        for t in textos:
            self.assertNotIn("SECRETO_", t)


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

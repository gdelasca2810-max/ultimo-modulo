"""Respuestas cortas del bot: enrutado de preguntas, ranking «ahora» (por multiplicador, no por probabilidad absoluta),
ficha de zona, botones y comandos. Sin red: Supabase, Telegram y el LLM se simulan.
"""
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "api"))

import bot_respuestas as br  # noqa: E402
import main  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

NOMBRES = list(main.artefacto["tasas_zona"].keys())


def ev(zona, mult, prob, base, estado="🟢 NORMAL (Dentro de lo habitual)", loc200=0, sin45=0, actualizado=None):
    return {"zona": zona, "mult": mult, "prob": prob, "base": base, "estado": estado, "loc200": loc200, "sin45": sin45,
            "loc500": loc200, "prof70": 0, "actualizado": actualizado}


class Deteccion(unittest.TestCase):
    def test_zonas(self):
        self.assertEqual(br.detectar_zonas("¿Cómo está Japon NE?", NOMBRES), ["Japon NE"])
        self.assertEqual(sorted(br.detectar_zonas("riesgo en Chile", NOMBRES)),
                         ["Chile Central/Sur", "Chile/Peru (Lima-Valpo)"])
        self.assertEqual(br.detectar_zonas("¿y Centroamérica?", NOMBRES), ["Mexico/Centroam"])
        self.assertEqual(br.detectar_zonas("¿qué es un tsunami?", NOMBRES), [])
        self.assertEqual(br.detectar_zonas("detalle de la zona Chile Central/Sur", NOMBRES), ["Chile Central/Sur"])

    def test_intenciones(self):
        for t in ("¿Qué zona tiene mayor riesgo de sismo fuerte?", "top 3", "¿cuáles son las zonas más activas?"):
            self.assertTrue(br.es_ranking(t), t)
        self.assertFalse(br.es_ranking("¿qué zonas vigilas?"))
        self.assertTrue(br.es_lista_zonas("¿qué zonas vigilas?"))
        self.assertFalse(br.es_ranking("¿qué es un tsunami?"))
        self.assertTrue(br.quiere_detalle("explícame a fondo la zona de Taiwan"))
        self.assertTrue(br.pregunta_estado("¿hay riesgo en Taiwan hoy?"))
        self.assertFalse(br.pregunta_estado("¿por qué se produce la subducción de placas en la costa de Taiwan?"))


class Ranking(unittest.TestCase):
    def test_ordena_por_multiplicador_y_aclara_la_de_mayor_probabilidad_de_base(self):
        evals = [ev("Tonga/Kermadec/NZ", 1.0, 0.0702, 0.0702),  # la más probable por naturaleza, hoy normal
                 ev("Japon NE", 1.6, 0.0286, 0.0179, "🟡 MODERADO (Actividad en observación)", 3, 3),
                 ev("Taiwan", 0.9, 0.0066, 0.0073)]
        texto, botones = br.construir_ranking(evals)
        self.assertIn("Japón (noreste)", texto)
        self.assertIn("más activas de lo normal", texto)
        self.assertNotIn("2. <b>", texto)  # solo una zona está realmente elevada: no se rellena con zonas normales
        self.assertNotIn("Tonga", texto)  # la más probable por naturaleza pero hoy normal no se menciona
        self.assertNotIn("×", texto)  # sin jerga: «veces lo habitual»
        self.assertEqual(botones[0][0]["callback_data"], "det:Japon NE")

    def test_todo_normal_se_dice_sin_dramatizar(self):
        texto, _ = br.construir_ranking([ev("Taiwan", 1.0, 0.007, 0.007), ev("Japon NE", 0.98, 0.0178, 0.0179)])
        self.assertIn("Todo tranquilo", texto)

    def test_zona_en_alerta(self):
        texto, _ = br.construir_ranking([ev("Japon NE", 3.1, 0.05, 0.0179, "🔴 ELEVADO (Enjambre sísmico local activo)", 6, 5),
                                         ev("Taiwan", 1.0, 0.007, 0.007)])
        self.assertIn("1 zona(s) con actividad inusual", texto)

    def test_edad_de_los_datos(self):
        ahora = datetime(2026, 11, 30, 12, tzinfo=timezone.utc)
        self.assertIn("hace 14 h", br.edad_datos((ahora - timedelta(hours=14)).isoformat(), ahora))
        self.assertIn("hace 2 días", br.edad_datos((ahora - timedelta(days=2)).isoformat(), ahora))
        self.assertIn("No sé", br.edad_datos(None, ahora))


class FakeSB:
    """Supabase mínimo: zonas_sismicas con datos y memoria_chat vacía."""
    def __init__(self, filas):
        self.filas = filas

    def table(self, nombre):
        t = mock.MagicMock()
        data = self.filas if nombre == "zonas_sismicas" else []
        t.select.return_value.execute.return_value.data = data
        t.select.return_value.eq.return_value.order.return_value.limit.return_value.execute.return_value.data = []
        return t


FILAS = [
    {"zona": "Tonga/Kermadec/NZ", "loc200_n96_con": 0, "loc200_n96_sin45": 0, "loc500_n96_con": 0,
     "lat_n96_prof70_150": 0, "actualizado_en": "2026-11-30T20:00:00+00:00"},
    {"zona": "Japon NE", "loc200_n96_con": 6, "loc200_n96_sin45": 5, "loc500_n96_con": 6,
     "lat_n96_prof70_150": 0, "actualizado_en": "2026-11-30T20:00:00+00:00"},
    {"zona": "Taiwan", "loc200_n96_con": 0, "loc200_n96_sin45": 0, "loc500_n96_con": 0,
     "lat_n96_prof70_150": 0, "actualizado_en": "2026-11-30T20:00:00+00:00"},
    {"zona": "Chile Central/Sur", "loc200_n96_con": 0, "loc200_n96_sin45": 0, "loc500_n96_con": 0,
     "lat_n96_prof70_150": 0, "actualizado_en": "2026-11-30T20:00:00+00:00"},
    {"zona": "Chile/Peru (Lima-Valpo)", "loc200_n96_con": 0, "loc200_n96_sin45": 0, "loc500_n96_con": 0,
     "lat_n96_prof70_150": 0, "actualizado_en": "2026-11-30T20:00:00+00:00"},
]


class Enrutado(unittest.TestCase):
    def setUp(self):
        main.cu._MEM.clear()  # el cupo de preguntas con IA no debe filtrarse entre pruebas

    def _preguntar(self, texto):
        enviados = []
        with mock.patch.object(main, "create_client", return_value=FakeSB(FILAS)), \
                mock.patch.object(main, "enviar_respuesta_tg", side_effect=lambda t, c, m, r, b=None: enviados.append((r, b))), \
                mock.patch.object(main, "enviar_progreso_tg", return_value=1), \
                mock.patch.object(main, "llamar_llm", return_value=("RESPUESTA_LLM", [])) as llm, \
                mock.patch.object(main, "recuperar_conocimiento", return_value=[]), \
                mock.patch.dict(os.environ, {"SUPABASE_URL": "x", "SUPABASE_SERVICE_KEY": "x", "OPENAI_API_KEY": "x"}):
            main.procesar_consulta_telegram("tok", "42", texto, 1)
        return enviados, llm

    def test_ranking_sin_llm_con_la_zona_activa_primero(self):
        env, llm = self._preguntar("¿Qué zona tiene mayor riesgo de sismo fuerte?")
        llm.assert_not_called()
        texto, botones = env[0]
        self.assertIn("Japón (noreste)", texto)
        self.assertTrue(botones)

    def test_comando_riesgo_y_ayuda_y_zonas(self):
        env, llm = self._preguntar("/riesgo")
        self.assertIn("Japón (noreste)", env[0][0])
        env, _ = self._preguntar("/ayuda")
        self.assertIn("/riesgo", env[0][0])
        env, _ = self._preguntar("/zonas")
        self.assertIn("Taiwán", env[0][0])
        llm.assert_not_called()

    def test_zona_concreta_da_ficha_corta(self):
        env, llm = self._preguntar("/zona Taiwan")
        llm.assert_not_called()
        texto, botones = env[0]
        self.assertIn("Taiwán", texto)
        self.assertLess(len(texto.splitlines()), 12)
        self.assertEqual(botones[0][0]["callback_data"], "det:Taiwan")

    def test_pais_con_varias_zonas_las_muestra_todas_sin_preguntar(self):
        env, llm = self._preguntar("/zona Chile")
        llm.assert_not_called()
        texto = env[0][0]
        self.assertIn("Perú y Chile (de Lima a Valparaíso)", texto)
        self.assertIn("Chile centro-sur", texto)
        self.assertNotIn("¿A cuál", texto)

    def test_boton_detalle_es_en_palabras_simples_y_sin_llm(self):
        env, llm = self._preguntar("/detalle Japon NE")
        llm.assert_not_called()
        texto, botones = env[0]
        self.assertIn("En palabras simples", texto)
        self.assertIn("Japón (noreste)", texto)
        self.assertNotIn("multiplicador", texto.lower())
        self.assertNotIn("×", texto)
        self.assertTrue(any(b["callback_data"] == "seg:todo" for fila in botones for b in fila))
        env, llm = self._preguntar("/detalle Zona Inventada")
        self.assertIn("No encuentro esa zona", env[0][0])

    def test_detalle_nunca_habla_de_enjambre_sin_sismos_cercanos(self):
        e = ev("Taiwan", 1.6, 0.03, 0.02, "🟡 MODERADO (Actividad en observación)", loc200=0)
        texto, _ = br.construir_detalle_zona(e)
        self.assertIn("No hay temblores cercanos", texto)
        self.assertNotIn("enjambre", texto)

    def test_hola_y_que_puedo_preguntar_dan_el_menu_sin_llm(self):
        for t in ("hola", "¿Qué te puedo preguntar?", "ayuda"):
            env, llm = self._preguntar(t)
            llm.assert_not_called()
            self.assertIn("Puedo ayudarte con esto", env[0][0], t)

    def test_detalle_usa_el_prompt_largo_solo_con_esa_zona(self):
        _, llm = self._preguntar("Dame el detalle completo de la zona Japon NE")
        prompt = llm.call_args[0][0]
        self.assertIn("EXACTAMENTE esta estructura", prompt)
        self.assertIn("- Japon NE:", prompt)
        self.assertNotIn("- Taiwan:", prompt)

    def test_pregunta_abierta_usa_prompt_breve_con_todos_los_datos(self):
        env, llm = self._preguntar("¿qué es un tsunami?")
        prompt = llm.call_args[0][0]
        self.assertIn("1 a 5 líneas", prompt)
        self.assertNotIn("EXACTAMENTE esta estructura", prompt)
        self.assertTrue(env[0][0].startswith("RESPUESTA_LLM"))
        self.assertIn("generada con IA", env[0][0])  # la respuesta la redactó un modelo: se avisa


class Botones(unittest.TestCase):
    def test_pulsar_un_boton_lanza_la_consulta_correspondiente(self):
        cliente = TestClient(main.app)
        casos = {"top": "/riesgo", "det:Japon NE": "/detalle Japon NE", "ayuda": "/ayuda",
                 "zona:Taiwan": "/zona Taiwan"}
        for dato, esperado in casos.items():
            with mock.patch.object(main, "procesar_consulta_telegram") as proc, \
                    mock.patch.object(main, "enviar_progreso_tg", return_value=5), \
                    mock.patch.object(main.requests, "post"), \
                    mock.patch.dict(os.environ, {"TELEGRAM_BOT_TOKEN": "tok"}):
                r = cliente.post("/telegram-webhook", json={"callback_query": {
                    "id": "1", "data": dato, "message": {"chat": {"id": 42}}}})
            self.assertEqual(r.status_code, 200)
            self.assertEqual(proc.call_args[0][2], esperado)


if __name__ == "__main__":
    unittest.main()

"""Bot de Telegram: preguntas sobre sismos pasados, análisis retrospectivo de 96 h y memoria por chat.

Sin red: USGS y Supabase se simulan. Ejecutar: python -m unittest discover -s tests -v
"""
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "api"))

import main  # noqa: E402
from features_t3 import centroide  # noqa: E402

ZONA = "Japon NE"


class FiltroDePalabras(unittest.TestCase):
    def test_preguntas_recientes_y_retrospectivas_se_reconocen(self):
        for t in ("¿Hubo un sismo fuerte ayer?", "qué pasó anoche", "terremotos recientes",
                  "mira las 96 horas un día antes de ese sismo", "¿se habría activado una alerta antes de ese sismo?"):
            self.assertTrue(main.PALABRAS_HIST.search(t) or main.PALABRAS_RETRO.search(t), t)

    def test_pregunta_de_riesgo_normal_no_salta(self):
        t = "cómo está el riesgo en Chile hoy"
        self.assertFalse(main.PALABRAS_HIST.search(t) or main.PALABRAS_RETRO.search(t))

    def test_seguimiento_corto_tras_respuesta_historica(self):
        mem = [{"rol": "bot", "texto": "x", "tipo": "historico"}]
        self.assertTrue(main.es_seguimiento("¿y en Chile?", mem))
        self.assertFalse(main.es_seguimiento("¿y en Chile?", []))
        self.assertFalse(main.es_seguimiento("¿y en Chile?", [{"rol": "bot", "texto": "x", "tipo": "riesgo"}]))


class ZonaDelSismo(unittest.TestCase):
    def test_centroide_cae_en_su_zona_y_el_oceano_vacio_en_ninguna(self):
        lat, lon = centroide(main.ZONAS_T3[ZONA]["dest"])
        self.assertEqual(main.zona_del_sismo(lat, lon), ZONA)
        self.assertIsNone(main.zona_del_sismo(-50.0, -140.0))
        self.assertIsNone(main.zona_del_sismo(None, None))


class RetrospectivoConUsgsSimulado(unittest.TestCase):
    def setUp(self):
        self.lat, self.lon = centroide(main.ZONAS_T3[ZONA]["dest"])
        self.t_sismo = datetime(2024, 6, 10, 12, 0, tzinfo=timezone.utc)
        self.fila = {"fecha": self.t_sismo.isoformat(), "mag": 7.0, "lugar": "cerca de la zona", "prof": 20,
                     "lat": self.lat, "lon": self.lon}

    def _usgs(self, eventos):
        def falso(inicio, fin, min_mag):
            a, b = int(inicio.timestamp()), int(fin.timestamp())
            return [e for e in eventos if a <= e[1] <= b and e[5] >= min_mag]
        return falso

    def _analizar(self, eventos, dias_antes=1):
        f = {"desde": "2024-06-10", "hasta": "2024-06-10", "min_mag": 5.5, "lugar": "", "limite": 1,
             "retro": True, "dias_antes": dias_antes}
        with mock.patch.object(main, "buscar_sismos_pasados", return_value=([self.fila], "🌐 Fuente: USGS")), \
                mock.patch.object(main, "descargar_eventos_usgs", side_effect=self._usgs(eventos)):
            return main.analizar_retrospectivo(None, f)

    def test_enjambre_en_las_96h_previas_activa_la_alerta(self):
        t_eval = self.t_sismo - timedelta(days=1)
        enjambre = [(f"e{i}", int((t_eval - timedelta(hours=10 + 6 * i)).timestamp()), self.lat + 0.1 * i, self.lon,
                     20.0, 4.3 + 0.05 * i) for i in range(10)]
        # lejos unos de otros en el tiempo y el espacio para que ninguno sea réplica de otro
        msg = self._analizar(enjambre)
        self.assertIn("Zona de vigilancia", msg)
        self.assertIn(ZONA, msg)
        self.assertIn("ventana de 96 h", msg)
        self.assertIn("Sí se habría activado una alerta", msg)
        self.assertIn("10 sin réplicas", msg)

    def test_sin_actividad_previa_no_hay_alerta(self):
        msg = self._analizar([])
        self.assertIn("No se habría activado una alerta", msg)

    def test_el_propio_sismo_no_cuenta_en_su_ventana(self):
        propio = [("fuerte", int(self.t_sismo.timestamp()), self.lat, self.lon, 20.0, 7.0)]
        msg = self._analizar(propio, dias_antes=0)
        self.assertIn("No se habría activado una alerta", msg)
        self.assertIn("0 sin réplicas", msg)

    def test_epicentro_fuera_de_las_zonas_lo_dice_sin_inventar(self):
        self.fila.update(lat=-50.0, lon=-140.0)
        msg = self._analizar([])
        self.assertIn("ninguna de las zonas", msg)


class MemoriaPorChat(unittest.TestCase):
    def test_lee_solo_el_chat_pedido_en_orden_cronologico(self):
        sb = mock.MagicMock()
        tabla = sb.table.return_value
        tabla.select.return_value.eq.return_value.order.return_value.limit.return_value.execute.return_value.data = [
            {"rol": "bot", "texto": "b", "tipo": "retro"}, {"rol": "usuario", "texto": "a", "tipo": "retro"}]
        mem = main.leer_memoria(sb, "123")
        tabla.select.return_value.eq.assert_called_once_with("chat_id", "123")
        self.assertEqual([m["texto"] for m in mem], ["a", "b"])

    def test_sin_tabla_el_bot_sigue_funcionando(self):
        sb = mock.MagicMock()
        sb.table.side_effect = RuntimeError("no existe la tabla")
        self.assertEqual(main.leer_memoria(sb, "1"), [])
        main.guardar_memoria(sb, "1", "usuario", "hola")  # no lanza
        self.assertFalse(main.olvidar_memoria(sb, "1"))

    def test_guardar_quita_html_y_limita_longitud(self):
        sb = mock.MagicMock()
        main.guardar_memoria(sb, "9", "bot", "<b>hola</b> " + "x" * 3000, "riesgo")
        fila = sb.table.return_value.insert.call_args[0][0]
        self.assertEqual(fila["chat_id"], "9")
        self.assertNotIn("<b>", fila["texto"])
        self.assertLessEqual(len(fila["texto"]), 1500)


class TokenMcp(unittest.TestCase):
    def _req(self, auth="", token=""):
        r = mock.MagicMock()
        r.headers = {"authorization": auth}
        r.query_params = {"token": token} if token else {}
        return r

    def test_sin_token_configurado_el_mcp_queda_cerrado(self):
        with mock.patch.object(main, "_MCP_TOKEN", ""):
            self.assertFalse(main._verificar_token(self._req("Bearer ")))
            self.assertFalse(main._verificar_token(self._req("Bearer sismo_evaluador_2026")))

    def test_token_correcto_y_erroneo(self):
        with mock.patch.object(main, "_MCP_TOKEN", "abc123"):
            self.assertTrue(main._verificar_token(self._req("Bearer abc123")))
            self.assertTrue(main._verificar_token(self._req(token="abc123")))
            self.assertFalse(main._verificar_token(self._req("Bearer otro")))
            self.assertFalse(main._verificar_token(self._req()))


class ElegirSismoYUsgs(unittest.TestCase):
    FILAS = [{"fecha": "2026-11-28T13:15:07+00:00", "mag": 6.7, "lugar": "Yelizovo, Russia"},
             {"fecha": "2026-11-30T03:07:41+00:00", "mag": 7.4, "lugar": "Attu, Alaska"}]

    def test_elige_por_magnitud_aproximada_no_por_la_mayor(self):
        f = {"desde": "2026-11-27", "hasta": "2026-11-29", "fecha_pedida": "2026-11-28", "mag_aprox": 6.7}
        self.assertEqual(main.elegir_sismo(self.FILAS, f)["lugar"], "Yelizovo, Russia")
        f = {"desde": "2026-11-28", "hasta": "2026-11-30", "fecha_pedida": "2026-11-29", "mag_aprox": 7.4}
        self.assertEqual(main.elegir_sismo(self.FILAS, f)["lugar"], "Attu, Alaska")

    def test_usgs_recibe_endtime_exclusivo_un_dia_despues(self):
        resp = mock.MagicMock()
        resp.json.return_value = {"features": []}
        with mock.patch.object(main.requests, "get", return_value=resp) as g:
            main.buscar_sismos_pasados(None, {"desde": "2026-11-28", "hasta": "2026-11-28", "min_mag": 6.0,
                                              "lugar": "", "limite": 5})
        params = g.call_args.kwargs["params"]
        self.assertEqual((params["starttime"], params["endtime"]), ("2026-11-28", "2026-11-29"))


if __name__ == "__main__":
    unittest.main()

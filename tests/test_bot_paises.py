"""Preguntas por país del bot: intención, país, umbrales, tarjetas y «mi país». Sin red: USGS se simula."""
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "api"))

import bot_paises as bp  # noqa: E402

AHORA = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)


def evento(mag=6.1, dias=3, lugar="12 km SW of Norcia, Italy"):
    return {"mag": mag, "lugar": lugar, "lat": 42.8, "lon": 13.1, "prof": 10.0, "fecha": AHORA - timedelta(days=dias)}


class Intencion(unittest.TestCase):
    def test_preguntas_del_usuario(self):
        i = bp.detectar_intencion("¿Cuál fue el último terremoto en mi país?")
        self.assertEqual((i["tipo"], i["n"], i["mi_pais"]), ("ultimos", 1, True))
        i = bp.detectar_intencion("cuales fueron los 3 ultimos terremotos que ocurrieron en italia y donde?")
        self.assertEqual((i["tipo"], i["n"], i["pais"]), ("ultimos", 3, "italia"))
        i = bp.detectar_intencion("hace cuanto tiempo que no hay un terremoto en Chile")
        self.assertEqual((i["tipo"], i["pais"]), ("hace_cuanto", "chile"))
        i = bp.detectar_intencion("Que cosas deberia tener en cuenta previo a un sismo, durante o despues?")
        self.assertEqual((i["tipo"], i["fase"]), ("seguridad", ["antes", "durante", "despues"]))

    def test_numero_en_palabras_y_plural(self):
        self.assertEqual(bp.detectar_intencion("los cinco ultimos sismos en Japón")["n"], 5)
        self.assertEqual(bp.detectar_intencion("últimos terremotos en Perú")["n"], 3)

    def test_no_roba_preguntas_historicas_ni_de_riesgo(self):
        for t in ("¿Hubo un sismo fuerte ayer?", "terremotos del último mes en Chile", "último año de sismos",
                  "¿Qué zona tiene más riesgo?", "terremoto en Chile en 2010", "/riesgo"):
            self.assertIsNone(bp.detectar_intencion(t), t)

    def test_fase_unica(self):
        self.assertEqual(bp.detectar_intencion("¿qué hacer durante un terremoto?")["fase"], ["durante"])

    def test_mag_pedida_y_tipo_de_evento(self):
        self.assertEqual(bp.detectar_intencion("últimos sismos de 5+ en México")["mag"], 5.0)
        self.assertTrue(bp.detectar_intencion("último terremoto en México")["terremoto"])
        self.assertFalse(bp.detectar_intencion("último sismo en México")["terremoto"])


class Paises(unittest.TestCase):
    def test_alias_mas_largo_gana(self):
        self.assertEqual(bp.detectar_pais("sismos en Estados Unidos"), "estados_unidos")
        self.assertEqual(bp.detectar_pais("temblor en California"), "california")
        self.assertEqual(bp.detectar_pais("terremoto en El Salvador"), "el_salvador")
        self.assertIsNone(bp.detectar_pais("hola"))

    def test_umbral_por_pais(self):
        self.assertEqual(bp.umbral_terremoto("chile"), 6.5)
        self.assertEqual(bp.umbral_terremoto("california"), 5.0)
        self.assertEqual(bp.umbral_terremoto("italia"), 5.5)

    def test_todas_las_cajas_validas(self):
        for k, p in bp.PAISES.items():
            if p["caja"]:
                a, b, c, d = p["caja"]
                self.assertTrue(-90 <= a < b <= 90 and -360 <= c < d <= 360, k)


class Formato(unittest.TestCase):
    def test_lugar_legible(self):
        self.assertEqual(bp.lugar_legible("12 km SW of Norcia, Italy"), "a 12 km al suroeste de Norcia, Italy")
        self.assertEqual(bp.lugar_legible("Central Mediterranean Sea"), "Central Mediterranean Sea")

    def test_hace_cuanto(self):
        h = lambda **k: bp.hace_cuanto(AHORA - timedelta(**k), AHORA)  # noqa: E731
        self.assertEqual(h(minutes=20), "hace menos de 1 h")
        self.assertEqual(h(hours=5), "hace 5 h")
        self.assertEqual(h(days=10), "hace 10 días")
        self.assertEqual(h(days=200), "hace 6 meses")
        self.assertEqual(h(days=365 * 3 + 40), "hace 3 años y 1 mes")

    def test_tarjeta(self):
        t = bp.tarjeta(evento(), AHORA)
        self.assertIn("<b>M6,1</b>", t)
        self.assertIn("hace 3 días", t)
        self.assertIn("google.com/maps?q=42.8,13.1", t)


class Respuestas(unittest.TestCase):
    def test_ultimos_en_italia(self):
        with mock.patch.object(bp, "consultar_usgs", return_value=[evento(), evento(5.7, 20)]) as q:
            r = bp.resolver("los 2 ultimos terremotos en italia", None)
        q.assert_called_once_with("italia", 2, 5.5)
        texto, botones = r["resp"]
        self.assertEqual(r["tipo"], "pais_ultimos")
        self.assertIn("Últimos 2 terremotos en Italia", texto)
        self.assertIn("M5,5+", texto)
        self.assertEqual(botones[0][0]["callback_data"], "ult:italia:5")

    def test_sin_pais_guardado_pregunta(self):
        with mock.patch.object(bp, "consultar_usgs") as q:
            r = bp.resolver("último terremoto en mi país", None)
        q.assert_not_called()
        self.assertTrue(r["pedir_pais"])
        self.assertEqual(r["tipo"], "pais_pregunta")
        self.assertTrue(any(b["callback_data"] == "pais:chile" for fila in r["resp"][1] for b in fila))

    def test_mi_pais_guardado(self):
        with mock.patch.object(bp, "consultar_usgs", return_value=[evento(6.8, 400, "50 km W of Valparaiso, Chile")]) as q:
            r = bp.resolver("último terremoto en mi país", "chile")
        q.assert_called_once_with("chile", 1, 6.5)
        self.assertIn("Último terremoto en Chile", r["resp"][0])

    def test_hace_cuanto_y_sin_eventos(self):
        with mock.patch.object(bp, "consultar_usgs", return_value=[evento(6.6, 800)]):
            texto, _ = bp.resolver("hace cuanto no hay un terremoto en Chile", None)["resp"]
        self.assertIn("hace 2 años", texto)
        with mock.patch.object(bp, "consultar_usgs", return_value=[]):
            texto, _ = bp.resolver("hace cuanto no hay un terremoto en Alemania", None)["resp"]
        self.assertIn("no hay ningún sismo de M4,5+", texto)

    def test_usgs_caido_da_mensaje_claro(self):
        with mock.patch.object(bp, "consultar_usgs", side_effect=TimeoutError("x")):
            texto, _ = bp.resolver("último terremoto en Perú", None)["resp"]
        self.assertIn("No pude consultar USGS", texto)

    def test_seguimiento_y_en_chile(self):
        with mock.patch.object(bp, "consultar_usgs", return_value=[evento()]) as q:
            r = bp.resolver("¿y en Perú?", None, ultima_tipo="pais_ultimos")
        q.assert_called_once_with("peru", 3, 6.5)
        self.assertEqual(r["tipo"], "pais_ultimos")

    def test_seguridad_todas_las_fases_y_comando(self):
        texto, botones = bp.resolver("qué hacer antes, durante y después de un sismo", None)["resp"]
        for t in ("Antes del temblor", "Durante el temblor", "Después del temblor"):
            self.assertIn(t, texto)
        self.assertIsNone(botones)
        texto, botones = bp.resolver("/seguridad durante", None)["resp"]
        self.assertIn("Agáchate", texto)
        self.assertNotIn("mochila", texto)
        self.assertEqual({b["callback_data"] for b in botones[0]}, {"seg:antes", "seg:despues"})

    def test_comandos_de_botones(self):
        with mock.patch.object(bp, "consultar_usgs", return_value=[evento()]) as q:
            bp.resolver("/ultimos estados_unidos 5", None)
        q.assert_called_once_with("estados_unidos", 5, 5.5)
        with mock.patch.object(bp, "consultar_usgs", return_value=[evento()]) as q:
            bp.resolver("/hacecuanto japon", None)
        self.assertEqual(q.call_args.args[:3], ("japon", 1, 6.5))

    def test_victimas_no_inventa_cifras(self):
        ev = {**evento(6.2, 30, "5 km S of Amatrice, Italy"), "alert": "yellow", "url": "https://earthquake.usgs.gov/x"}
        with mock.patch.object(bp, "consultar_usgs", return_value=[ev]):
            texto, _ = bp.resolver("cuando fue el ultimo terremoto en italia y cuantos fallecidos hubo", None)["resp"]
        self.assertIn("El último terremoto", texto)
        self.assertIn("no registra fallecidos confirmados", texto)
        self.assertIn("amarilla", texto)
        self.assertIn("ficha de USGS", texto)
        with mock.patch.object(bp, "consultar_usgs", return_value=[evento()]):
            texto, _ = bp.resolver("ultimo terremoto en italia", None)["resp"]
        self.assertNotIn("Víctimas", texto)

    def test_extra_con_busqueda_web(self):
        ev = {**evento(6.2, 30, "5 km S of Amatrice, Italy"), "alert": "yellow", "url": "https://earthquake.usgs.gov/x"}
        visto = []
        def extra(pregunta, descripcion):
            visto.append((pregunta, descripcion))
            return "Hubo 3 fallecidos según la prensa."
        with mock.patch.object(bp, "consultar_usgs", return_value=[ev]):
            texto, _ = bp.resolver("cuando fue el ultimo terremoto en italia y cuantos fallecidos hubo", None, extra_fn=extra)["resp"]
        self.assertIn("Información adicional", texto)
        self.assertIn("Hubo 3 fallecidos", texto)
        self.assertNotIn("no registra fallecidos", texto)
        self.assertIn("cuantos fallecidos", visto[0][0])
        self.assertIn("magnitud 6,2", visto[0][1])
        self.assertIn("a 5 km al sur de Amatrice", visto[0][1])

    def test_extra_sin_datos_o_con_error_cae_a_la_nota_pager(self):
        ev = {**evento(), "alert": "green"}
        for fn in (lambda p, d: None, mock.Mock(side_effect=RuntimeError("x"))):
            with mock.patch.object(bp, "consultar_usgs", return_value=[ev]):
                texto, _ = bp.resolver("ultimo terremoto en italia y cuantos muertos", None, extra_fn=fn)["resp"]
            self.assertIn("no registra fallecidos", texto)

    def test_sin_pregunta_extra_no_llama_a_la_busqueda(self):
        fn = mock.Mock(return_value="x")
        with mock.patch.object(bp, "consultar_usgs", return_value=[evento()]):
            bp.resolver("ultimo terremoto en italia", None, extra_fn=fn)
        fn.assert_not_called()

    def _evals(self):
        base = dict(prob=0.012, base=0.010, mult=1.2, estado="🟢 NORMAL", loc200=1, sin45=0, loc500=2, prof70=0, actualizado=None)
        return [{"zona": "Mexico/Centroam", **base}, {"zona": "Taiwan", **base}]

    def test_riesgo_el_salvador_usa_su_zona(self):
        r = bp.resolver("dime el riesgo en El Salvador", None, evals_fn=self._evals)
        texto, botones = r["resp"]
        self.assertEqual(r["tipo"], "pais_riesgo")
        self.assertIn("El Salvador", texto)
        self.assertIn("México y Centroamérica", texto)
        self.assertNotIn("Taiwán", texto)
        self.assertIn("dentro de esta zona", texto)
        self.assertNotIn("×", texto)  # sin jerga técnica

    def test_riesgo_proximo_ano_con_mi_pais_guardado(self):
        texto, _ = bp.resolver("dime el riesgo para el proximo año", "el_salvador", evals_fn=self._evals)["resp"]
        self.assertIn("nadie puede predecir", texto)
        self.assertIn("próximos 7 días", texto)
        self.assertNotIn("~", texto)  # sin cifras anuales alarmantes

    def test_riesgo_pais_sin_zona_no_inventa(self):
        texto, _ = bp.resolver("cual es el riesgo en Italia", None, evals_fn=self._evals)["resp"]
        self.assertIn("no tiene una zona que cubra Italia", texto)
        self.assertNotIn("%", texto)

    def test_riesgo_sin_pais_ni_plazo_largo_sigue_el_flujo_normal(self):
        for t in ("¿qué zona tiene más riesgo?", "riesgo hoy", "¿hubo riesgo en Chile ayer?"):
            self.assertIsNone(bp.resolver(t, "chile", evals_fn=self._evals), t)

    def test_ciudad_a_secas_da_el_riesgo_de_su_pais(self):
        r = bp.resolver("MAdrid", None, evals_fn=self._evals)
        self.assertEqual(r["tipo"], "pais_riesgo")
        self.assertIn("no tiene una zona que cubra España", r["resp"][0])
        texto, _ = bp.resolver("San Salvador", None, evals_fn=self._evals)["resp"]
        self.assertIn("México y Centroamérica", texto)

    def test_y_en_peru_tras_ultimos_repite_ultimos(self):
        with mock.patch.object(bp, "consultar_usgs", return_value=[evento()]):
            r = bp.resolver("¿y en Perú?", None, ultima_tipo="pais_ultimos", evals_fn=self._evals)
        self.assertEqual(r["tipo"], "pais_ultimos")

    def test_zonas_de_paises_existen_en_el_modelo(self):
        import json
        z = set(json.load(open(ROOT / "config" / "zonas_t3_historicas.json", encoding="utf-8")).keys())
        for k, p in bp.PAISES.items():
            for nombre in p.get("zonas", []):
                self.assertIn(nombre, z, f"{k}: {nombre}")

    def test_no_es_de_este_modulo(self):
        self.assertIsNone(bp.resolver("¿Cómo está Chile hoy?", None))


class FiltroPorNombre(unittest.TestCase):
    def test_descarta_sismos_de_paises_vecinos(self):
        feats = [{"properties": {"mag": 6.6, "time": 1_700_000_000_000, "place": "40 km W of Salta, Argentina"},
                  "geometry": {"coordinates": [-65.0, -24.0, 10]}},
                 {"properties": {"mag": 6.9, "time": 1_750_000_000_000, "place": "30 km N of Calama, Chile"},
                  "geometry": {"coordinates": [-68.9, -22.2, 100]}}]
        resp = mock.Mock(json=lambda: {"features": feats}, raise_for_status=lambda: None)
        with mock.patch.object(bp.requests, "get", return_value=resp) as g:
            filas = bp.consultar_usgs("argentina", 3, 6.0)
        self.assertEqual([f["lugar"] for f in filas], ["40 km W of Salta, Argentina"])
        self.assertEqual(g.call_args.kwargs["params"]["limit"], 300)

    def test_fecha_anterior_a_1970(self):
        feats = [{"properties": {"mag": 7.0, "time": -500_000_000_000, "place": "Chile"}, "geometry": {"coordinates": [-70, -30, 10]}}]
        resp = mock.Mock(json=lambda: {"features": feats}, raise_for_status=lambda: None)
        with mock.patch.object(bp.requests, "get", return_value=resp):
            self.assertEqual(bp.consultar_usgs("chile", 1, 6.5)[0]["fecha"].year, 1954)


class FlujoMiPais(unittest.TestCase):
    """procesar_consulta_telegram: pregunta el país una vez, lo guarda y repite la pregunta pendiente."""

    def test_pregunta_guarda_y_repite(self):
        import os
        os.environ.setdefault("SUPABASE_URL", "http://x")
        os.environ.setdefault("SUPABASE_SERVICE_KEY", "x")
        import main
        memoria, enviados, guardado = [], [], {}

        def guardar(sb, chat, rol, texto, tipo=""):
            memoria.append({"rol": rol, "texto": texto, "tipo": tipo})

        with mock.patch.object(main, "create_client"),              mock.patch.object(main, "leer_memoria", side_effect=lambda *a: list(memoria)),              mock.patch.object(main, "guardar_memoria", side_effect=guardar),              mock.patch.object(main, "leer_pais", side_effect=lambda *a: guardado.get("p")),              mock.patch.object(main, "guardar_pais", side_effect=lambda sb, c, p: guardado.update(p=p)),              mock.patch.object(main, "enviar_progreso_tg", return_value=1),              mock.patch.object(main, "enviar_respuesta_tg", side_effect=lambda *a: enviados.append(a[3])),              mock.patch.object(bp, "consultar_usgs", return_value=[evento(6.8, 400, "50 km W of Valparaiso, Chile")]):
            main.procesar_consulta_telegram("t", "1", "¿cuál fue el último terremoto en mi país?", 1)
            self.assertIn("¿De qué país", enviados[-1])
            main.procesar_consulta_telegram("t", "1", "Chile", 1)
            self.assertEqual(guardado["p"], "chile")
            self.assertIn("Último terremoto en Chile", enviados[-1])
            main.procesar_consulta_telegram("t", "1", "y el ultimo terremoto en mi pais?", 1)  # ya guardado: sin preguntar
            self.assertIn("Último terremoto en Chile", enviados[-1])

    def test_boton_elegir_mi_pais_no_entra_en_bucle(self):
        """Regresión: pulsar «Elegir mi país» y luego un país no debe volver a preguntar el país (bug 2026-12-03)."""
        import os
        os.environ.setdefault("SUPABASE_URL", "http://x")
        os.environ.setdefault("SUPABASE_SERVICE_KEY", "x")
        import main
        memoria, enviados, guardado = [], [], {}

        def guardar(sb, chat, rol, texto, tipo=""):
            memoria.append({"rol": rol, "texto": texto, "tipo": tipo})

        with mock.patch.object(main, "create_client"), \
             mock.patch.object(main, "leer_memoria", side_effect=lambda *a: list(memoria)), \
             mock.patch.object(main, "guardar_memoria", side_effect=guardar), \
             mock.patch.object(main, "leer_pais", side_effect=lambda *a: guardado.get("p")), \
             mock.patch.object(main, "guardar_pais", side_effect=lambda sb, c, p: guardado.update(p=p)), \
             mock.patch.object(main, "enviar_progreso_tg", return_value=1), \
             mock.patch.object(main, "enviar_respuesta_tg", side_effect=lambda *a: enviados.append(a[3])):
            main.procesar_consulta_telegram("t", "1", "paismenu", 1)  # botón «📍 Elegir mi país»
            self.assertIn("¿De qué país", enviados[-1])
            main.procesar_consulta_telegram("t", "1", "/pais chile", 1)  # botón del país
            self.assertEqual(guardado["p"], "chile")
            self.assertNotIn("¿De qué país", enviados[-1])  # no debe repetir la pregunta (antes entraba en bucle)
            self.assertIn("Listo: tu país es", enviados[-1])


if __name__ == "__main__":
    unittest.main()

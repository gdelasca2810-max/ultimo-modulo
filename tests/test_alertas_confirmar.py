"""Confirmación por Telegram al crear/borrar una alerta desde la web (POST /alertas/confirmar). Sin red."""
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

import main  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

EVAL = [{"zona": "Mexico/Centroam", "prob": .019, "base": .0196, "mult": .98, "estado": "🟢 NORMAL", "loc200": 0,
         "sin45": 0, "loc500": 0, "prof70": 0, "actualizado": None}]


class _Q:
    def __init__(self, data):
        self.data = data

    def select(self, *a):
        return self

    def eq(self, *a):
        return self

    def execute(self):
        return mock.Mock(data=self.data)


class _SB:
    def __init__(self, vinculo, alertas):
        self.vinculo, self.alertas = vinculo, alertas

        class _Auth:
            @staticmethod
            def get_user(token):
                if token == "malo":
                    raise RuntimeError("sesión inválida")
                return mock.Mock(user=mock.Mock(id="u1"))
        self.auth = _Auth()

    def table(self, nombre):
        return _Q(self.vinculo if nombre == "vinculos_telegram" else self.alertas)


class ConfirmarAlerta(unittest.TestCase):
    def _post(self, vinculo, alertas, body, token="bueno"):
        with mock.patch.object(main, "create_client", return_value=_SB(vinculo, alertas)), \
                mock.patch.object(main, "evaluar_zonas_db", return_value=EVAL), \
                mock.patch.object(main.requests, "post", return_value=mock.Mock(ok=True)) as tg:
            headers = {"Authorization": "Bearer " + token} if token else {}
            r = TestClient(main.app).post("/alertas/confirmar", json=body, headers=headers)
        return r, tg

    CREAR = {"accion": "crear", "zona": "Mexico/Centroam"}

    def test_crear_manda_confirmacion_en_lenguaje_llano(self):
        r, tg = self._post([{"chat_id": "9"}], [{"umbral_multiplicador": 2.0}], self.CREAR)
        self.assertEqual(r.json(), {"enviado": True, "motivo": ""})
        env = tg.call_args.kwargs["json"]
        self.assertEqual(env["chat_id"], "9")
        self.assertIn("Alerta activada", env["text"])
        self.assertIn("México y Centroamérica", env["text"])
        self.assertIn("al doble de lo normal", env["text"])
        self.assertNotIn("Mexico/Centroam", env["text"])

    def test_borrar_confirma_la_desactivacion(self):
        r, tg = self._post([{"chat_id": "9"}], [], {"accion": "borrar", "zona": "Mexico/Centroam"})
        self.assertTrue(r.json()["enviado"])
        self.assertIn("Alerta desactivada", tg.call_args.kwargs["json"]["text"])

    def test_sin_telegram_vinculado_no_envia(self):
        r, tg = self._post([{"chat_id": None}], [{"umbral_multiplicador": 2.0}], self.CREAR)
        self.assertEqual(r.json(), {"enviado": False, "motivo": "sin_telegram"})
        tg.assert_not_called()

    def test_no_confirma_una_alerta_que_no_existe(self):
        r, tg = self._post([{"chat_id": "9"}], [], self.CREAR)
        self.assertEqual(r.json()["motivo"], "sin_alerta")
        tg.assert_not_called()

    def test_sesion_y_zona_invalidas(self):
        self.assertEqual(self._post([{"chat_id": "9"}], [], self.CREAR, token="malo")[0].status_code, 401)
        self.assertEqual(self._post([{"chat_id": "9"}], [], self.CREAR, token="")[0].status_code, 401)
        r, tg = self._post([{"chat_id": "9"}], [], {"accion": "crear", "zona": "Inventada"})
        self.assertEqual(r.status_code, 400)
        tg.assert_not_called()


if __name__ == "__main__":
    unittest.main()

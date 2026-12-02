"""Seguridad de la API: clave de cron, firma del webhook de Telegram y límite de uso por chat. Sin red."""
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

cliente = TestClient(main.app)


class ClaveDeCron(unittest.TestCase):
    def test_con_secreto_definido_rechaza_sin_clave_o_con_clave_mala(self):
        with mock.patch.dict(os.environ, {"CRON_SECRET": "s3cr3t"}):
            for url in ("/vigilar", "/vigilar?key=mala", "/rag/ingestar", "/rag/ingestar?key=mala",
                        "/historial/cargar?desde=2026-01-01&hasta=2026-01-02",
                        "/historial/cargar?desde=2026-01-01&hasta=2026-01-02&key=mala"):
                self.assertEqual(cliente.get(url).status_code, 401, url)

    def test_con_la_clave_correcta_pasa(self):
        with mock.patch.dict(os.environ, {"CRON_SECRET": "s3cr3t"}), \
                mock.patch.object(main, "_ingestar", return_value={"fragmentos_indexados": 1}):
            r = cliente.get("/rag/ingestar?key=s3cr3t")
        self.assertEqual((r.status_code, r.json()), (200, {"fragmentos_indexados": 1}))


class FirmaDelWebhook(unittest.TestCase):
    def _post(self, cabeceras=None):
        return cliente.post("/telegram-webhook", json={}, headers=cabeceras or {})

    def test_con_secreto_exige_la_cabecera_correcta(self):
        with mock.patch.dict(os.environ, {"TELEGRAM_WEBHOOK_SECRET": "firma-ok"}):
            self.assertEqual(self._post().status_code, 403)
            self.assertEqual(self._post({"X-Telegram-Bot-Api-Secret-Token": "otra"}).status_code, 403)
            self.assertEqual(self._post({"X-Telegram-Bot-Api-Secret-Token": "firma-ok"}).status_code, 200)

    def test_sin_secreto_configurado_sigue_funcionando(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("TELEGRAM_WEBHOOK_SECRET", None)
            self.assertEqual(self._post().status_code, 200)


class LimitePorChat(unittest.TestCase):
    def setUp(self):
        main._USO_CHATS.clear()

    def test_pasado_el_limite_avisa_una_vez_y_luego_calla(self):
        estados = [main._limite_chat("1", ahora=1000 + i) for i in range(main.LIMITE_POR_MINUTO + 3)]
        self.assertEqual(estados[:main.LIMITE_POR_MINUTO], ["ok"] * main.LIMITE_POR_MINUTO)
        self.assertEqual(estados[main.LIMITE_POR_MINUTO:], ["aviso", "silencio", "silencio"])

    def test_se_recupera_pasado_un_minuto_y_cada_chat_va_aparte(self):
        for i in range(main.LIMITE_POR_MINUTO + 1):
            main._limite_chat("1", ahora=1000 + i)
        self.assertEqual(main._limite_chat("2", ahora=1016), "ok")
        self.assertEqual(main._limite_chat("1", ahora=1000 + 15 + 61), "ok")

    def test_limite_por_hora(self):
        for i in range(main.LIMITE_POR_HORA):
            self.assertEqual(main._limite_chat("9", ahora=i * 20), "ok")  # 3 por minuto
        self.assertEqual(main._limite_chat("9", ahora=main.LIMITE_POR_HORA * 20 - 1), "aviso")

    def test_avisa_una_sola_vez(self):
        with mock.patch.object(main.requests, "post") as post:
            resultados = [main._frenar_si_abusa("tok", "7") for _ in range(main.LIMITE_POR_MINUTO + 5)]
        self.assertEqual(resultados.count(True), 5)
        self.assertEqual(post.call_count, 1)
        self.assertIn("Vas muy rápido", post.call_args.kwargs["json"]["text"])


if __name__ == "__main__":
    unittest.main()

import sqlite3
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import forense


class PruebaForense(unittest.TestCase):
    def test_jornada_contencion_selectiva_y_recuperacion(self):
        with tempfile.TemporaryDirectory() as temporal, sqlite3.connect(":memory:") as db:
            db.row_factory = sqlite3.Row
            captura = SimpleNamespace(
                captura="dia",
                desde="2026-11-30T00:00:00Z",
                hasta="2026-12-01T00:00:00Z",
            )
            orden_sana = SimpleNamespace(id_pedido="LAB-102")
            orden_afectada = SimpleNamespace(id_pedido="LAB-101")

            with patch.object(forense, "EVIDENCIA", Path(temporal)):
                forense.crear_tablas(db)
                forense.iniciar(db, None)
                forense.iniciar(db, None)
                forense.exportar(db, captura)
                cantidad, hallazgos = forense.discrepancias(captura.captura)
                self.assertEqual((cantidad, len(hallazgos)), (5000, 12))
                self.assertEqual(hallazgos[0][0]["pago_id"], "pi_demo_101")
                self.assertEqual({pedido["lote"] for pedido, _, _ in hallazgos}, {forense.LOTE})
                with self.assertRaises(forense.ErrorDeCaso):
                    forense.erradicar(db, None)

                forense.contener(db, captura)
                forense.contener(db, captura)
                self.assertEqual(forense.consultar_pedido(db, "LAB-101")["estado_despacho"], "retenido")
                with self.assertRaises(forense.ErrorDeCaso):
                    forense.despachar(db, orden_afectada)
                forense.despachar(db, orden_sana)
                forense.despachar(db, orden_sana)
                entregas = db.execute(
                    "SELECT count(*) FROM eventos WHERE pedido_id='LAB-102' AND tipo='despacho'"
                ).fetchone()[0]
                self.assertEqual(entregas, 1)

                forense.erradicar(db, None)
                forense.recuperar(db, captura)
                forense.recuperar(db, captura)
                conciliados = db.execute(
                    """SELECT count(*) FROM pedidos WHERE lote = ?
                       AND estado_pago = 'pendiente' AND estado_despacho = 'pendiente_pago'""",
                    (forense.LOTE,),
                ).fetchone()[0]
                self.assertEqual(conciliados, 12)

                directorio = forense.verificar_archivos(captura.captura)
                with (directorio / "pedidos.csv").open("a", encoding="utf-8") as archivo:
                    archivo.write("cambio de prueba\n")
                with self.assertRaises(forense.ErrorDeCaso):
                    forense.verificar_archivos(captura.captura)


if __name__ == "__main__":
    unittest.main()

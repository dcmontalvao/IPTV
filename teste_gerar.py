#!/usr/bin/env python3
"""Testes rápidos do gerar.py (sem rede): python -m unittest teste_gerar"""
import unittest
from datetime import datetime, timezone
from unittest import mock

import gerar as g

M3U = """#EXTM3U
#EXTINF:-1 tvg-id="TVCultura.br@HD" tvg-logo="https://x/sic/logo.png",TV Cultura (480i) [Not 24/7]
#EXTVLCOPT:http-referrer=https://exemplo
http://a/cultura.m3u8
#EXTINF:-1 tvg-id="",Sem URL
#EXTINF:-1 tvg-id="RTP1.pt",RTP 1
http://a/rtp.m3u8
"""


class Teste(unittest.TestCase):
    def test_leitura(self):
        c = g.ler_playlist(M3U)
        self.assertEqual([x["nome"] for x in c], ["TV Cultura", "RTP 1"])  # registro sem URL descartado
        self.assertEqual(c[0]["extras"], ["#EXTVLCOPT:http-referrer=https://exemplo"])
        self.assertEqual(c[0]["marcas"], ["Not 24/7"])

    def test_nome_com_virgula_entre_aspas(self):
        _, nome = g.atributos_extinf('#EXTINF:-1 tvg-name="A, B",Canal A')
        self.assertEqual(nome, "Canal A")

    def test_normalizar(self):
        self.assertEqual(g.normalizar("Canal X HD"), g.normalizar("Canal X Brasil"))
        self.assertEqual(g.normalizar("Canal X 4K"), g.normalizar("canal x br"))
        self.assertNotEqual(g.normalizar("TV Brasil"), g.normalizar("TV"))
        self.assertNotEqual(g.normalizar("Rede Brasil"), g.normalizar("Rede"))

    def test_chave_id(self):
        self.assertEqual(g.chave_id("Globo.br@HD"), "globo.br")
        self.assertEqual(g.chave_id("Globo.br@SaoPaulo"), "globo.br@saopaulo")

    def test_bloqueio(self):
        cultura, rtp = g.ler_playlist(M3U)
        self.assertFalse(g.bloqueado(cultura))  # "sic" na URL do logo não bloqueia
        self.assertTrue(g.bloqueado(rtp))
        self.assertTrue(g.bloqueado({"nome": "X", "attrs": {"tvg-id": "X.br"}, "url": ""},
                                    {"x.br": {"country": "PT"}}))
        self.assertFalse(g.bloqueado({"nome": "Música Brasil", "attrs": {}, "url": ""}))
        # SIC TV de Rondônia: país BR nos metadados vence o nome
        self.assertFalse(g.bloqueado({"nome": "SIC TV", "attrs": {"tvg-id": "SICTV.br@SD"}, "url": ""}))
        self.assertTrue(g.bloqueado({"nome": "SIC Notícias", "attrs": {}, "url": ""}))

    def test_classificar(self):
        cat = {"a.br": {"country": "BR", "categories": ["news"]}, "b.ar": {"country": "AR"},
               "c.br": {"country": "BR", "is_nsfw": True}}
        mk = lambda i: {"nome": "x", "attrs": {"tvg-id": i}}
        self.assertEqual(g.classificar_iptvorg(mk("A.br@SD"), cat), ("ok", ["news"]))
        self.assertEqual(g.classificar_iptvorg(mk("B.ar"), cat)[0], "estrangeiro")
        self.assertEqual(g.classificar_iptvorg(mk("C.br"), cat)[0], "adulto")
        self.assertEqual(g.classificar_iptvorg(mk(""), cat)[0], "sem_metadados")
        self.assertEqual(g.classificar_iptvorg(mk("Novo.br"), cat)[0], "ok")  # id oficial diz BR
        self.assertEqual(g.classificar_iptvorg(mk("Novo"), cat)[0], "sem_metadados")

    def test_dedup(self):
        d = g.Deduplicador()
        mk = lambda n, i="", u=None: {"nome": n, "attrs": {"tvg-id": i}, "url": u or n + i}
        self.assertIsNone(d.registrar(mk("Canal X", "p1"), "PLUTO"))
        self.assertIsNotNone(d.registrar(mk("Canal X HD", "X.br"), "IPTV-ORG"))  # entre fontes
        self.assertIsNone(d.registrar(mk("Record", "Record.br@SP"), "IPTV-ORG"))
        self.assertIsNone(d.registrar(mk("Record", "Record.br@RJ"), "IPTV-ORG"))  # feed regional
        self.assertIsNotNone(d.registrar(mk("Record (HD)", "Record.br@SP"), "IPTV-ORG"))
        d = g.Deduplicador({"tvers.br": {}, "tvebahia.br": {}})
        self.assertIsNone(d.registrar(mk("TVE RS", "TVERS.br"), "FREE-TV"))
        self.assertIsNone(d.registrar(mk("TVE RS", "TVEBahia.br"), "IPTV-ORG"))  # ids oficiais distintos
        self.assertIsNotNone(d.registrar(mk("Outro", "Outro.br", "TVE RSTVERS.br"), "IPTV-ORG"))  # mesma URL

    def test_epg(self):
        xml = """<tv><channel id="a"/><channel id="z"/>
<programme channel="a" start="20261219100000 +0000" stop="20261219110000 +0000"/>
<programme channel="a" start="20261219100000 +0000" stop="20261219110000 +0000"/>
<programme channel="a" start="20261201100000 +0000" stop="20261201110000 +0000"/>
<programme channel="z" start="20261219100000 +0000" stop="20261219110000 +0000"/></tv>"""
        agora = datetime(2026, 12, 19, 9, tzinfo=timezone.utc)
        with mock.patch.object(g, "baixar", return_value=xml):
            saida, ids, fontes = g.consolidar_epg([("F", ["u"])], {"a"}, agora)
        self.assertEqual(ids, {"a"})
        self.assertEqual(saida.count(b"<programme"), 1)  # duplicada e antiga removidas
        self.assertNotIn(b'id="z"', saida)


if __name__ == "__main__":
    unittest.main()

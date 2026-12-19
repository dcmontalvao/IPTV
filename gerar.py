#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Consolida fontes públicas de IPTV brasileiras em nossa.m3u (e epg.xml).

Sem dependências externas. Variáveis de ambiente:
  VALIDAR=1   testa os streams (leve, com concorrência limitada)
"""
import gzip
import json
import os
import re
import sys
import unicodedata
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from urllib.error import HTTPError
from urllib.parse import urljoin
from urllib.request import Request, urlopen

# ---------------------------------------------------------------- configuração
# Ordem = prioridade. Para adicionar uma fonte, acrescente um item aqui.
#   urls:     tentadas em ordem; com uniao=True, todas são baixadas e somadas.
#   epg:      XMLTV da fonte (primeira URL que responder).
#   catalogo: exige país BR no catálogo oficial da iptv-org (via tvg-id).
#   amostra:  testa só N streams (fontes homogêneas, evita carga no servidor).
FONTES = [
    {
        "nome": "PLUTO TV BRASIL", "grupo": "Pluto Brasil",
        "urls": ["https://raw.githubusercontent.com/BuddyChewChew/pluto/main/pluto_br.m3u",
                 "https://i.mjh.nz/PlutoTV/br.m3u8"],
        "epg": ["https://raw.githubusercontent.com/matthuisman/i.mjh.nz/master/PlutoTV/br.xml",
                "https://i.mjh.nz/PlutoTV/br.xml"],
        "amostra": 10,
    },
    {
        "nome": "SAMSUNG TV PLUS", "grupo": "Samsung Brasil",
        "urls": ["https://i.mjh.nz/SamsungTVPlus/br.m3u8"],
        "epg": ["https://i.mjh.nz/SamsungTVPlus/br.xml"],
        "amostra": 10,
    },
    {
        "nome": "FREE-TV", "grupo": "Abertos Brasil",
        "urls": ["https://raw.githubusercontent.com/Free-TV/IPTV/master/playlists/playlist_brazil.m3u8"],
    },
    {
        "nome": "IPTV-ORG", "grupo": "Regionais Brasil",
        "urls": ["https://iptv-org.github.io/iptv/countries/br.m3u",
                 "https://raw.githubusercontent.com/iptv-org/iptv/master/streams/br.m3u"],
        "uniao": True, "catalogo": True,
    },
]
CATALOGO_URLS = [
    "https://iptv-org.github.io/api/channels.json",
    "https://raw.githubusercontent.com/iptv-org/api/gh-pages/channels.json",
]
SAIDA = "nossa.m3u"
EPG_ARQUIVO = "epg.xml"
# Publicado pelo workflow no branch "epg" (sem histórico, não incha a main).
EPG_URL = "https://raw.githubusercontent.com/dcmontalvao/IPTV/epg/epg.xml"
EPG_FALLBACK = "https://raw.githubusercontent.com/matthuisman/i.mjh.nz/master/PlutoTV/br.xml"
EPG_JANELA = (timedelta(hours=-3), timedelta(hours=48))

BLOQUEIOS = ("portugal", "lisboa", "rtp", "sic", "tvi")
QUALIDADES = {"sd", "hd", "fhd", "uhd", "4k", "8k"}
USER_AGENT = "Mozilla/5.0 (compatible; NossaPlaylistBrasil/2.0)"


# -------------------------------------------------------------------- download
def baixar(url, timeout=45):
    req = Request(url, headers={"User-Agent": USER_AGENT})
    with urlopen(req, timeout=timeout) as resposta:
        dados = resposta.read()
    if dados[:2] == b"\x1f\x8b":
        dados = gzip.decompress(dados)
    return dados.decode("utf-8-sig", errors="replace")


# ------------------------------------------------------------------ leitura M3U
def atributos_extinf(linha):
    attrs = {m.group(1).lower(): m.group(2) for m in re.finditer(r'([\w-]+)="([^"]*)"', linha)}
    # Nome = texto após a última vírgula fora de aspas.
    fora = re.sub(r'"[^"]*"', lambda m: "_" * len(m.group(0)), linha)
    nome = linha[fora.rfind(",") + 1:].strip() if "," in fora else ""
    return attrs, nome


def limpar_nome(nome):
    """Remove marcações da iptv-org: "(720p)", "[Not 24/7]", "[Geo-blocked]"."""
    marcas = re.findall(r"\[([^\]]+)\]", nome)
    nome = re.sub(r"\s*\[[^\]]*\]", "", nome).replace("Ⓨ", "")  # Ⓨ = marca de YouTube da Free-TV
    nome = re.sub(r"\s*\((?:\d{3,4}[pi]|\d+K)\)", "", nome, flags=re.I)
    return nome.strip(), marcas


def ler_playlist(conteudo):
    """Devolve dicts {nome, attrs, extras, url, marcas}; ignora registros incompletos."""
    linhas = conteudo.replace("\r", "").split("\n")
    canais, i = [], 0
    while i < len(linhas):
        linha = linhas[i].strip()
        if not linha.startswith("#EXTINF"):
            i += 1
            continue
        attrs, nome = atributos_extinf(linha)
        j, extras = i + 1, []
        while j < len(linhas) and (not linhas[j].strip() or linhas[j].lstrip().startswith("#")):
            if linhas[j].lstrip().startswith("#EXTINF"):
                break
            if linhas[j].strip():
                extras.append(linhas[j].strip())
            j += 1
        url = linhas[j].strip() if j < len(linhas) and not linhas[j].lstrip().startswith("#") else ""
        i = j + 1 if url else j
        nome, marcas = limpar_nome(nome)
        if url and nome:
            canais.append({"nome": nome, "attrs": attrs, "extras": extras, "url": url, "marcas": marcas})
    return canais


# --------------------------------------------------------- normalização / chaves
def sem_acento(texto):
    texto = unicodedata.normalize("NFKD", texto or "")
    return "".join(c for c in texto if not unicodedata.combining(c)).lower()


def normalizar(texto):
    texto = sem_acento(texto)
    texto = re.sub(r"\b(?:uhd|fhd|hd|sd|4k|8k|2160p|1080p|720p|576p|480p)\b", " ", texto)
    chave = re.sub(r"[^a-z0-9]+", "", texto)
    # "Brasil/BR" só sai do fim e só se sobrar um nome distinto:
    # "Canal X Brasil" == "Canal X", mas "TV Brasil" e "Rede Brasil" continuam inteiros.
    m = re.fullmatch(r"(.+?)(?:brasil|brazil|br)", chave)
    if m and len(m.group(1)) > 4:
        chave = m.group(1)
    return chave


def chave_id(tvg_id):
    """Normaliza tvg-id: "Globo.br@HD" -> "globo.br"; feeds regionais ("@SP") são mantidos."""
    tvg_id = (tvg_id or "").strip().lower()
    if not tvg_id:
        return ""
    base, _, feed = tvg_id.partition("@")
    return base if not feed or feed in QUALIDADES else base + "@" + feed


def pais_do_id(tvg_id):
    """Convenção oficial da iptv-org: <Nome>.<código do país>."""
    m = re.search(r"\.([a-z]{2})(?:@|$)", (tvg_id or "").lower())
    return m.group(1).upper() if m else ""


# ---------------------------------------------------------------- classificação
def bloqueado(canal, catalogo=None):
    """Portugal: por metadados (catálogo, tvg-country, sufixo do id) e por nome.

    O nome é checado só em campos de texto (nome, tvg-name, group-title),
    nunca em URLs de logo/stream, para evitar falsos positivos.
    """
    attrs = canal["attrs"]
    info = (catalogo or {}).get(chave_id(attrs.get("tvg-id")).split("@")[0]) or {}
    # País nos metadados decide sozinho: "SIC TV" (SICTV.br, Rondônia) é brasileiro.
    pais = info.get("country") or attrs.get("tvg-country", "").upper() or pais_do_id(attrs.get("tvg-id"))
    if pais:
        return pais == "PT"
    texto = sem_acento(" ".join([canal["nome"], attrs.get("tvg-name", ""), attrs.get("group-title", "")]))
    return any(re.search(r"\b" + x + r"\b", texto) for x in BLOQUEIOS)


def classificar_iptvorg(canal, catalogo):
    """Retorna (situação, categorias). Situação: ok | sem_metadados | estrangeiro | adulto | encerrado."""
    cid = chave_id(canal["attrs"].get("tvg-id")).split("@")[0]
    if not cid:
        return "sem_metadados", []
    info = catalogo.get(cid)
    if info is None:
        # Fora do catálogo: aceita só se o próprio identificador oficial disser BR.
        return ("ok" if pais_do_id(cid) == "BR" else "sem_metadados"), []
    if info.get("country") != "BR":
        return "estrangeiro", []
    if info.get("is_nsfw"):
        return "adulto", []
    if info.get("closed"):
        return "encerrado", []
    return "ok", info.get("categories") or []


def carregar_catalogo():
    for url in CATALOGO_URLS:
        try:
            dados = json.loads(baixar(url, timeout=90))
            return {c["id"].lower(): c for c in dados}
        except Exception as erro:
            print("AVISO catálogo iptv-org ({}): {}".format(url, erro))
    return {}


# ------------------------------------------------------------------ deduplicação
class Deduplicador:
    """1) tvg-id normalizado; 2) nome normalizado.

    Nome igual só conta como duplicata entre fontes diferentes ou quando falta tvg-id;
    dentro da mesma fonte, ids distintos (ex.: feeds regionais) são canais distintos.
    """

    def __init__(self, catalogo=None):
        self.ids, self.nomes, self.urls, self.catalogo = {}, {}, {}, catalogo or {}

    def _oficial(self, cid):
        return cid.split("@")[0] in self.catalogo

    def registrar(self, canal, fonte):
        """Devolve o canal já aceito do qual este é duplicata, ou None (e registra)."""
        cid, nome = chave_id(canal["attrs"].get("tvg-id")), normalizar(canal["nome"])
        if cid and cid in self.ids:
            return self.ids[cid]
        if canal["url"] in self.urls:  # mesmo endereço de transmissão = mesmo canal
            return self.urls[canal["url"]]
        anterior = self.nomes.get(nome) if nome else None
        # Dois ids oficiais diferentes = canais diferentes, mesmo com nome igual.
        ids_oficiais_distintos = cid and anterior and anterior["_cid"] and \
            self._oficial(cid) and self._oficial(anterior["_cid"])
        if anterior and not ids_oficiais_distintos and (
                anterior["_fonte"] != fonte or not cid or not anterior["_cid"]):
            return anterior
        canal["_fonte"], canal["_cid"] = fonte, cid
        self.urls[canal["url"]] = canal
        if cid:
            self.ids[cid] = canal
        if nome and nome not in self.nomes:
            self.nomes[nome] = canal
        return None


# --------------------------------------------------------------------- validação
def eh_youtube(url):
    return bool(re.search(r"youtube\.com|youtu\.be", url or ""))


def _cabecalhos(extras):
    h = {"User-Agent": USER_AGENT}
    for e in extras:
        m = re.match(r"#EXTVLCOPT:http-(referrer|user-agent)=(.+)", e, re.I)
        if m:
            h["Referer" if m.group(1).lower() == "referrer" else "User-Agent"] = m.group(2).strip()
    return h


def _ler(url, h, limite=65536):
    with urlopen(Request(url, headers=h), timeout=10) as r:
        return r.geturl(), r.read(limite).decode("utf-8", errors="replace")


def testar_stream(url, extras=()):
    """Situações:
      hls_ok        manifesto HLS com segmentos listados (melhor evidência sem decodificar)
      hls_parcial   manifesto respondeu, variante não confirmada
      restrito      HTTP 401/403/451: autenticação ou bloqueio geográfico/anti-robô
      nao_testavel  não é HLS (YouTube, página, DASH, RTMP...) - precisa do player
      falha         erro HTTP, DNS, conexão ou timeout
    """
    if not url.startswith(("http://", "https://")) or eh_youtube(url):
        return "nao_testavel"
    h = _cabecalhos(extras)
    try:
        final, texto = _ler(url, h)
        if "#EXTM3U" not in texto[:1024]:
            return "nao_testavel"
        if "#EXTINF" in texto:
            return "hls_ok"
        m = re.search(r"#EXT-X-STREAM-INF[^\n]*\n\s*([^#\s][^\n]*)", texto)
        if m:
            _, variante = _ler(urljoin(final, m.group(1).strip()), h)
            return "hls_ok" if "#EXTINF" in variante else "hls_parcial"
        return "hls_parcial"
    except HTTPError as erro:
        return "restrito" if erro.code in (401, 403, 451) else "falha"
    except Exception:
        return "falha"


# --------------------------------------------------------------------------- EPG
def _hora(valor):
    try:
        return datetime.strptime(valor.strip(), "%Y%m%d%H%M%S %z")
    except (ValueError, AttributeError):
        return None


def consolidar_epg(urls_por_fonte, ids_playlist, agora=None):
    """Junta os XMLTV, mantendo só canais da playlist e a janela [agora-3h, agora+48h].

    Devolve (xml_bytes, ids_com_programacao, fontes_ok). Programação nunca é inventada.
    """
    agora = agora or datetime.now(timezone.utc)
    inicio_janela, fim_janela = agora + EPG_JANELA[0], agora + EPG_JANELA[1]
    raiz = ET.Element("tv", {"generator-info-name": "NossaPlaylistBrasil"})
    canais, programas, vistos, fontes_ok = {}, [], set(), []
    for nome, urls in urls_por_fonte:
        for url in urls:
            try:
                arvore = ET.fromstring(baixar(url, timeout=120).encode("utf-8"))
            except Exception as erro:
                print("AVISO EPG {} ({}): {}".format(nome, url, erro))
                continue
            fontes_ok.append(nome)
            for c in arvore.iter("channel"):
                cid = c.get("id")
                if cid in ids_playlist and cid not in canais:
                    canais[cid] = c
            for p in arvore.iter("programme"):
                cid, ini, fim = p.get("channel"), _hora(p.get("start")), _hora(p.get("stop"))
                if cid not in ids_playlist or not ini or not fim or fim < inicio_janela or ini > fim_janela:
                    continue
                if (cid, p.get("start")) in vistos:  # duplicidade de programação
                    continue
                vistos.add((cid, p.get("start")))
                programas.append(p)
            break
    com_programa = {p.get("channel") for p in programas}
    for cid in sorted(canais):
        if cid in com_programa:
            raiz.append(canais[cid])
    programas.sort(key=lambda p: (p.get("channel"), p.get("start")))
    raiz.extend(programas)
    ET.indent(raiz, space=" ")
    return ET.tostring(raiz, encoding="utf-8", xml_declaration=True), com_programa, fontes_ok


# ------------------------------------------------------------------------ geração
def linha_extinf(canal, grupo):
    attrs = dict(canal["attrs"])
    attrs["group-title"] = grupo
    partes = ["#EXTINF:-1"] + ['{}="{}"'.format(k, v.replace('"', "'")) for k, v in attrs.items()]
    return " ".join(partes) + "," + canal["nome"]


def playlist_anterior():
    """Canais da última versão válida, por grupo (usados se uma fonte falhar)."""
    try:
        with open(SAIDA, encoding="utf-8") as f:
            canais = ler_playlist(f.read())
    except OSError:
        return {}
    por_grupo = {}
    for c in canais:
        por_grupo.setdefault(c["attrs"].get("group-title", ""), []).append(c)
    return por_grupo


def coletar(fonte):
    """Baixa a(s) URL(s) da fonte. Devolve (canais, erros)."""
    canais, erros = [], []
    for url in fonte["urls"]:
        try:
            canais += ler_playlist(baixar(url))
            if not fonte.get("uniao"):
                break
        except Exception as erro:
            erros.append("{}: {}".format(url, erro))
    if fonte.get("uniao"):  # mesma URL de stream vinda de dois índices
        unicos = {}
        for c in canais:
            unicos.setdefault(c["url"], c)
        canais = list(unicos.values())
    return canais, erros


def main():
    validar = os.environ.get("VALIDAR") == "1"
    anterior = playlist_anterior()
    total_anterior = sum(len(v) for v in anterior.values())
    catalogo = carregar_catalogo() if any(f.get("catalogo") for f in FONTES) else {}
    dedup = Deduplicador(catalogo)
    aceitos, rel, falhas = {}, {}, []
    tot = {"duplicados": 0, "alternativos": 0, "bloqueados": 0, "sem_metadados": 0}
    categorias = {}

    for fonte in FONTES:
        r = rel.setdefault(fonte["nome"], {"encontrados": 0, "brasileiros": 0, "aceitos": 0,
                                           "com_url": 0, "descartes": {}, "reaproveitado": False})
        canais, erros = coletar(fonte)
        for e in erros:
            print("ERRO {}: {}".format(fonte["nome"], e))
        if not canais and anterior.get(fonte["grupo"]):
            canais = anterior[fonte["grupo"]]
            r["reaproveitado"] = True
            print("AVISO {}: fonte indisponível, mantendo {} canais da última versão válida".format(
                fonte["nome"], len(canais)))
        if not canais:
            falhas.append(fonte["nome"])
        r["encontrados"] = len(canais)
        r["com_url"] = sum(1 for c in canais if c["url"])
        lista = aceitos.setdefault(fonte["grupo"], [])
        for c in canais:
            if bloqueado(c, catalogo):
                tot["bloqueados"] += 1
                continue
            if fonte.get("catalogo") and not r["reaproveitado"]:
                situacao, _ = classificar_iptvorg(c, catalogo)
                if situacao == "sem_metadados":
                    tot["sem_metadados"] += 1
                if situacao != "ok":
                    r["descartes"][situacao] = r["descartes"].get(situacao, 0) + 1
                    continue
            r["brasileiros"] += 1
            original = dedup.registrar(c, fonte["nome"])
            if original is not None:
                # Mesmo canal na mesma fonte = stream alternativo (útil na validação).
                if original["_fonte"] == fonte["nome"] and chave_id(c["attrs"].get("tvg-id")) == original["_cid"]:
                    original.setdefault("_alternativos", []).append(c)
                    tot["alternativos"] += 1
                else:
                    tot["duplicados"] += 1
                    # Mantém o registro prioritário; o stream da outra fonte vira reserva na validação.
                    original.setdefault("_alternativos", []).append(c)
                    if eh_youtube(original["url"]) and not eh_youtube(c["url"]):
                        original["url"], original["extras"] = c["url"], c["extras"]
                continue
            # Categoria: catálogo oficial da iptv-org (via tvg-id) ou o grupo temático da fonte.
            info = catalogo.get(chave_id(c["attrs"].get("tvg-id")).split("@")[0]) or {}
            grupo_orig = c["attrs"].get("group-title", "")
            c["_cats"] = info.get("categories") or (
                [grupo_orig] if grupo_orig and grupo_orig.lower() not in ("brazil", "brasil", "undefined")
                and grupo_orig not in (f["grupo"] for f in FONTES) else [])
            lista.append(c)
            r["aceitos"] += 1

    # ---- validação dos streams
    status = {}
    if validar:
        tarefas = []
        for fonte in FONTES:
            lista = aceitos.get(fonte["grupo"], [])
            alvo = lista[: fonte["amostra"]] if fonte.get("amostra") else lista
            for c in alvo:
                for opc in [c] + c.get("_alternativos", []):
                    tarefas.append((c, opc))
        with ThreadPoolExecutor(max_workers=8) as pool:
            resultados = list(pool.map(lambda t: testar_stream(t[1]["url"], t[1]["extras"]), tarefas))
        por_canal = {}
        for (c, opc), res in zip(tarefas, resultados):
            por_canal.setdefault(id(c), (c, []))[1].append((opc, res))
        ordem = ["hls_ok", "hls_parcial", "restrito", "nao_testavel", "falha"]
        for c, opcoes in por_canal.values():
            melhor, res = min(opcoes, key=lambda o: ordem.index(o[1]))
            if melhor is not c:  # usa o stream alternativo que respondeu melhor
                c["url"], c["extras"] = melhor["url"], melhor["extras"]
            status[id(c)] = res

    # ---- trava de segurança: não sobrescrever com lista vazia ou muito menor
    total = sum(len(v) for v in aceitos.values())
    if total == 0 or (total_anterior and total < total_anterior * 0.5):
        print("ERRO: resultado com {} canais (anterior: {}). Playlist mantida sem alterações.".format(
            total, total_anterior))
        sys.exit(1)

    # ---- EPG
    ids = {c["attrs"].get("tvg-id") for v in aceitos.values() for c in v if c["attrs"].get("tvg-id")}
    epg_url, com_epg = EPG_FALLBACK, set()
    try:
        xml, com_epg, fontes_epg = consolidar_epg([(f["nome"], f["epg"]) for f in FONTES if f.get("epg")], ids)
        if com_epg:
            with open(EPG_ARQUIVO, "wb") as f:
                f.write(xml)
            epg_url = EPG_URL
        print("EPG: fontes {} | canais com programação: {}".format(", ".join(fontes_epg) or "nenhuma", len(com_epg)))
    except Exception as erro:
        print("ERRO EPG: {} (cabeçalho usa o EPG da Pluto)".format(erro))

    # ---- gravação (arquivo temporário + rename: nunca deixa a playlist pela metade)
    tmp = SAIDA + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as arquivo:
        arquivo.write('#EXTM3U x-tvg-url="' + epg_url + '"\n')
        for fonte in FONTES:
            for c in aceitos.get(fonte["grupo"], []):
                arquivo.write(linha_extinf(c, fonte["grupo"]) + "\n")
                for extra in c["extras"]:
                    arquivo.write(extra + "\n")
                arquivo.write(c["url"] + "\n")
    os.replace(tmp, SAIDA)

    # ---- relatório (números reais desta execução)
    def contar(lista, situacoes):
        return sum(1 for c in lista if status.get(id(c)) in situacoes)

    linhas = []
    for fonte in FONTES:
        r, lista = rel[fonte["nome"]], aceitos.get(fonte["grupo"], [])
        linhas.append(fonte["nome"] + (" (última versão válida)" if r["reaproveitado"] else ""))
        linhas.append("Encontrados: {}".format(r["encontrados"]))
        if fonte.get("catalogo"):
            linhas.append("Identificados como brasileiros: {}".format(r["brasileiros"]))
            for k, v in sorted(r["descartes"].items()):
                linhas.append("Descartados ({}): {}".format(k, v))
        linhas.append("Aceitos: {}".format(r["aceitos"]))
        linhas.append("Com EPG: {}".format(sum(1 for c in lista if c["attrs"].get("tvg-id") in com_epg)))
        if validar:
            testados = sum(1 for c in lista if id(c) in status)
            linhas.append("Streams testados: {}{}".format(testados, " (amostra)" if fonte.get("amostra") else ""))
            linhas.append("  HLS confirmado: {}".format(contar(lista, {"hls_ok"})))
            linhas.append("  Respondeu sem confirmar: {}".format(contar(lista, {"hls_parcial"})))
            linhas.append("  Restrito (403/geo/auth): {}".format(contar(lista, {"restrito"})))
            linhas.append("  Não testável (YouTube etc.): {}".format(contar(lista, {"nao_testavel"})))
            linhas.append("  Streams indisponíveis: {}".format(contar(lista, {"falha"})))
    for lista in aceitos.values():
        for c in lista:
            for cat in c["_cats"][:1]:
                categorias[cat] = categorias.get(cat, 0) + 1
    linhas += [
        "STREAMS ALTERNATIVOS AGRUPADOS: {}".format(tot["alternativos"]),
        "DUPLICADOS REMOVIDOS: {}".format(tot["duplicados"]),
        "CANAIS BLOQUEADOS: {}".format(tot["bloqueados"]),
        "CANAIS SEM METADADOS SUFICIENTES: {}".format(tot["sem_metadados"]),
        "COM EPG: {} | SEM EPG: {}".format(
            sum(1 for v in aceitos.values() for c in v if c["attrs"].get("tvg-id") in com_epg),
            sum(1 for v in aceitos.values() for c in v if c["attrs"].get("tvg-id") not in com_epg)),
        "FONTES QUE FALHARAM: {}".format(", ".join(falhas) or "nenhuma"),
        "TOTAL FINAL: {}".format(total),
    ]
    if validar:
        nao_validados = [(f["grupo"], c["nome"], status[id(c)])
                         for f in FONTES for c in aceitos.get(f["grupo"], [])
                         if status.get(id(c), "hls_ok") != "hls_ok"]
        linhas.append("CANAIS NÃO VALIDADOS ({}):".format(len(nao_validados)))
        linhas += ["  [{}] {} - {}".format(g, n, s) for g, n, s in nao_validados]
    linhas.append("POR CATEGORIA: " + ", ".join("{} {}".format(k, v) for k, v in sorted(
        categorias.items(), key=lambda kv: -kv[1])))
    texto = "\n".join(linhas)
    print(texto)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write("```\n" + texto + "\n```\n")


if __name__ == "__main__":
    main()

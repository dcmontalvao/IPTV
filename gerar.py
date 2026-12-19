#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Consolida fontes públicas de IPTV brasileiras em nossa.m3u."""
import re
import unicodedata
from urllib.request import Request, urlopen

FONTES = [
    ("Pluto Brasil", "https://raw.githubusercontent.com/BuddyChewChew/pluto/main/pluto_br.m3u", False),
    ("Samsung Brasil", "https://i.mjh.nz/SamsungTVPlus/br.m3u8", False),
    ("Abertos Brasil", "https://raw.githubusercontent.com/Free-TV/IPTV/master/playlists/playlist_brazil.m3u8", False),
    ("Regionais Brasil", "https://iptv-org.github.io/iptv/countries/br.m3u", True),
]
EPG = 'https://raw.githubusercontent.com/matthuisman/i.mjh.nz/master/PlutoTV/br.xml'
CATEGORIAS = {
    "news", "sports", "movies", "music", "kids", "religious",
    "entertainment", "general", "legislative", "education",
    "documentary", "series", "animation", "comedy", "culture",
}
BLOQUEIOS = ("portugal", "lisboa", "rtp", "sic", "tvi")

def normalizar(texto):
    texto = unicodedata.normalize("NFKD", texto or "")
    texto = "".join(c for c in texto if not unicodedata.combining(c)).lower()
    texto = re.sub(r"\b(?:uhd|fhd|hd|4k|8k|2160p|1080p|720p|480p)\b", " ", texto)
    texto = re.sub(r"\b(?:brasil|brazil|br)\b", " ", texto)
    return re.sub(r"[^a-z0-9]+", "", texto)

def atributos_extinf(linha):
    attrs = {}
    for m in re.finditer(r'([\w-]+)="([^"]*)"', linha):
        attrs[m.group(1).lower()] = m.group(2)
    nome = linha.rsplit(",", 1)[-1].strip() if "," in linha else ""
    return attrs, nome

def bloqueado(nome, attrs):
    campos = " ".join([nome] + list(attrs.values())).lower()
    # Bloqueia Portugal e emissoras explicitamente portuguesas.
    return any(re.search(r"\b" + re.escape(x) + r"\b", campos) for x in BLOQUEIOS)

def ler_playlist(conteudo, fonte, filtrar_categoria):
    linhas = conteudo.replace("\r", "").split("\n")
    canais = []
    i = 0
    while i < len(linhas):
        linha = linhas[i].strip()
        if not linha.startswith("#EXTINF"):
            i += 1
            continue
        attrs, nome = atributos_extinf(linha)
        j = i + 1
        extras = []
        while j < len(linhas) and (not linhas[j].strip() or linhas[j].lstrip().startswith("#")):
            if linhas[j].strip() and not linhas[j].lstrip().startswith("#EXTINF"):
                extras.append(linhas[j].strip())
            j += 1
        url = linhas[j].strip() if j < len(linhas) else ""
        i = j + 1
        if not url or url.startswith("#") or not nome:
            continue
        if bloqueado(nome, attrs):
            continue
        if filtrar_categoria and attrs.get("group-title", "").strip().lower() not in CATEGORIAS:
            continue
        canais.append((nome, attrs, extras, url, fonte))
    return canais

def baixar(url):
    req = Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; NossaPlaylistBrasil/1.0)"})
    with urlopen(req, timeout=45) as resposta:
        return resposta.read().decode("utf-8-sig", errors="replace")

def main():
    aceitos = {}
    vistos = set()
    total = 0
    for fonte, url, filtrar in FONTES:
        quantidade = 0
        try:
            canais = ler_playlist(baixar(url), fonte, filtrar)
            for nome, attrs, extras, endereco, origem in canais:
                chave = normalizar(nome)
                if not chave or chave in vistos:
                    continue
                vistos.add(chave)
                attrs["group-title"] = origem
                # Preserva os demais metadados do EXTINF e padroniza apenas o grupo.
                nova = "#EXTINF:-1"
                for k, v in attrs.items():
                    nova += ' {}="{}"'.format(k, v.replace('"', "'"))
                nova += "," + nome
                aceitos.setdefault(origem, []).append((nova, extras, endereco))
                quantidade += 1
                total += 1
        except Exception as erro:
            print("ERRO {}: {}".format(fonte, erro))
        print("{}: {} canais".format(fonte, quantidade))

    with open("nossa.m3u", "w", encoding="utf-8", newline="\n") as arquivo:
        arquivo.write('#EXTM3U x-tvg-url="' + EPG + '"\n')
        for fonte, _, _ in FONTES:
            for extinf, extras, endereco in aceitos.get(fonte, []):
                arquivo.write(extinf + "\n")
                for extra in extras:
                    arquivo.write(extra + "\n")
                arquivo.write(endereco + "\n")
    print("TOTAL: {} canais".format(total))

if __name__ == "__main__":
    main()

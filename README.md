# IPTV Brasil

Playlist M3U consolidada automaticamente com canais brasileiros e em português do Brasil, priorizando as fontes na ordem definida.

## Playlist para o Assisti (TV LG)

https://raw.githubusercontent.com/dcmontalvao/IPTV/main/nossa.m3u

## Fontes

1. [Pluto TV Brasil](https://raw.githubusercontent.com/BuddyChewChew/pluto/main/pluto_br.m3u) — EPG: [XML](https://i.mjh.nz/PlutoTV/br.xml)
2. [Samsung TV Plus Brasil](https://i.mjh.nz/SamsungTVPlus/br.m3u8) — EPG: [XML](https://i.mjh.nz/SamsungTVPlus/br.xml)
3. [Free-TV Brasil](https://raw.githubusercontent.com/Free-TV/IPTV/master/playlists/playlist_brazil.m3u8)
4. [iptv-org Brasil](https://iptv-org.github.io/iptv/countries/br.m3u) — somente as categorias permitidas.

Canais duplicados são eliminados pelo nome normalizado, mantendo a ocorrência da fonte de maior prioridade. Os grupos são identificados como Pluto Brasil, Samsung Brasil, Abertos Brasil e Regionais Brasil.

## Atualização automática

O GitHub Actions executa diariamente às 09:00 UTC (06:00 em Brasília) e também permite execução manual. O arquivo nossa.m3u é atualizado no repositório somente quando houver mudanças.

## Execução local

Requer Python 3.12 ou superior. Não há dependências externas.

    python gerar.py

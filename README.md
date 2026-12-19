# IPTV Brasil

Playlist M3U consolidada automaticamente com canais brasileiros gratuitos e públicos, sem canais de Portugal.

## Playlist para o Assisti (TV LG)

https://raw.githubusercontent.com/dcmontalvao/IPTV/main/nossa.m3u

Este endereço é fixo e não muda. O guia de programação (EPG) já vem indicado no cabeçalho da playlist:

https://raw.githubusercontent.com/dcmontalvao/IPTV/epg/epg.xml

## Fontes (em ordem de prioridade)

| # | Fonte | Grupo na playlist | EPG |
|---|-------|-------------------|-----|
| 1 | [Pluto TV Brasil](https://raw.githubusercontent.com/BuddyChewChew/pluto/main/pluto_br.m3u) (reserva: i.mjh.nz) | Pluto Brasil | Sim (i.mjh.nz) |
| 2 | [Samsung TV Plus Brasil](https://i.mjh.nz/SamsungTVPlus/br.m3u8) | Samsung Brasil | Sim, quando disponível |
| 3 | [Free-TV Brasil](https://raw.githubusercontent.com/Free-TV/IPTV/master/playlists/playlist_brazil.m3u8) | Abertos Brasil | Não |
| 4 | [iptv-org Brasil](https://github.com/iptv-org/iptv) (`countries/br.m3u` + `streams/br.m3u`) | Regionais Brasil | Não |

Quando um canal aparece em mais de uma fonte, fica o registro da fonte de maior prioridade. Os grupos continuam identificando a origem de cada canal.

Observação: em dezembro de 2026 a i.mjh.nz não publica a região Brasil do Samsung TV Plus (HTTP 404). A fonte continua configurada e volta a ser usada sozinha se reaparecer.

## Como funciona (`gerar.py`)

1. Baixa cada fonte; uma fonte com falha não impede as outras. Se uma fonte falhar por completo, os canais dela da última playlist válida são mantidos.
2. **iptv-org:** cruza o `tvg-id` com o [catálogo oficial](https://github.com/iptv-org/api) (`channels.json`) para saber país, categorias, se é adulto ou encerrado. O `group-title` não é mais exigido. Sem `tvg-id` (ou fora do catálogo e sem sufixo `.br`), o canal não é classificado como brasileiro por suposição.
3. **Bloqueio de Portugal:** quando há país nos metadados (catálogo, `tvg-country`, sufixo do `tvg-id`), ele decide sozinho. Ex.: "SIC TV" (`SICTV.br`, Rondônia) é mantido e "Kuriakos" (`.pt`) é bloqueado. Sem país, procura Portugal/Lisboa/RTP/SIC/TVI só no nome e no grupo (nunca em URLs de logo).
4. **Deduplicação**, nesta ordem: `tvg-id` (ignorando `@SD/@HD`, mas mantendo feeds regionais), URL do stream e nome normalizado (sem acentos, HD/FHD/4K/720p e "Brasil/BR" no fim). Dois ids oficiais diferentes nunca são fundidos pelo nome, preservando versões regionais. Links do YouTube são trocados por um stream direto do mesmo canal quando houver.
5. **Validação** (no GitHub Actions): teste leve (8 conexões simultâneas, 10 s de timeout). Pluto e Samsung são testados por amostra. Situações: HLS confirmado, respondeu sem confirmar, restrito (403/geo/autenticação), não testável (YouTube etc.) e indisponível. Nenhum canal é removido pelo teste, porque muitos servidores brasileiros bloqueiam o datacenter do GitHub nos EUA. O teste só escolhe o melhor stream entre os alternativos de um mesmo canal.
6. **EPG:** junta os XMLTV da Pluto e da Samsung, com só os canais da playlist, as próximas 48 h e sem programas duplicados. Nada é inventado: canais sem guia continuam na playlist normalmente.
7. **Segurança:** a playlist é gravada em arquivo temporário. Se o resultado ficar vazio ou com menos da metade dos canais da versão anterior, nada é gravado.

Para adicionar uma fonte, basta acrescentar um item na lista `FONTES` no topo do `gerar.py`.

## Atualização automática

O GitHub Actions roda diariamente às 09:00 UTC (06:00 em Brasília) e também às 03:00, 15:00 e 21:00 UTC, porque os links da Pluto TV expiram em 24 h. Também pode ser executado manualmente. O relatório de cada execução (canais encontrados, aceitos, duplicados, bloqueados, streams testados e canais não validados) aparece no log e no resumo da execução. `nossa.m3u` só é publicado quando muda. O EPG vai para o branch `epg`, sobrescrito a cada execução para não acumular histórico.

## Execução local

Requer Python 3.12 ou superior, sem dependências externas.

    python -m unittest teste_gerar
    python gerar.py              # sem teste de streams
    VALIDAR=1 python gerar.py    # com teste de streams

import os
import re
import sys
import unicodedata
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

# 1. Configurações
PASTA_DO_SCRIPT = os.path.dirname(os.path.abspath(__file__))

urls_m3u = [
#    "https://raw.githubusercontent.com/M4RC3L002/saimo-playlist/refs/heads/main/saimo-tv-todos-canais.m3u",
    "https://tinyurl.com/Saimoiptv",
    "https://raw.githubusercontent.com/ItaloQroz/lista-SAIMO/refs/heads/main/listas/0-canais-completo.m3u",
]

arquivo_filtro = os.path.join(PASTA_DO_SCRIPT, "permitidos.txt")
arquivo_saida = os.path.join(PASTA_DO_SCRIPT, "catalogo.txt")

# Configurações de Validação
TIMEOUT_VALIDACAO = 10       # Segundos máximos de espera por link
MAX_WORKERS = 2            # Quantidade de links testados simultaneamente
LIMITE_FONTES_POR_CANAL = 0 # Salva no máximo os N melhores links funcionais por canal (0 = sem limite)

# Extensões e padrões ignorados
EXTENSOES_VOD = (".mp4", ".mkv", ".avi", ".mov", ".wmv", ".flv")
DOMINIOS_IGNORADOS = ("youtube.com", "youtu.be")

SINONIMOS = {
    "ae": ["aelatinamericabrasil", "aelatinamericabrazil"],
    "axn": ["axn"],
    "amc": ["amc"],
    "animalplanet": ["animalplanet"],
    "bandnews": ["bandnews"],
    "bandsports": ["bandsports"],
    "bbcnewsuk": ["bbcnewsuk"],
    "cartoonnetwork": ["cartoonnetwork"],
    "cinemax": ["cinemax"],
    "cnnbrasil": ["cnnbrasil"],
    "cnninternacional": ["cnn", "cnninternational", "cnninternationallatinaamerica"],
    "combate": ["combate"],
    "discoverychannel": ["discovery", "discoverychannel"],
    "euronewsportugues": ["euronewsportuguese", "euronewsportugues"],
    "foxsports": ["foxsports"],
    "globonews": ["globonews"],
    "globoplaynovelas": ["globoplaynovelas"],
    "hbo": ["hbo"],
    "hbo2": ["hbo2"],
    "history": ["history"],
    "history2": ["history2"],
    "jovempannews": ["jovempannews"],
    "megapix": ["megapix"],
    "nbatv": ["nbatv"],
    "nbcnews": ["nbcnewsnow", "nbcnews"],
    "nflchannel": ["nflchannel"],
    "nflnetwork": ["nflnetwork"],
    "nhlnetwork": ["nhlnetwork"],
    "premiere": ["premiere"],
    "premiereclubes": ["premiereclubes"],
    "racerbrasil": ["racerbrasil"],
    "rallytv": ["rallytv"],
    "recordnews": ["recordnews"],
    "reuters": ["reuterstv"],
    "runtimeacao": ["runtimeacao", "runtimeacaobrasil"],
    "runtimecinespanto": ["runtimecinespanto", "runtimecinespantoterroresuspense", "runtimecinespantoterroresuspensebrasil"],
    "runtimecrime": ["runtimecrime", "runtimecrimebrasil"],
    "runtimetv": ["runtimetv", "runtimetvefilmes", "runtime"],
    "sbtnews": ["sbbtnews"],
    "sonychannel": ["sonychannel"],
    "sportv": ["sportv"],
    "telecineaction": ["telecineaction"],
    "telecinecult": ["telecinecult"],
    "telecinefun": ["telecinefun"],
    "telecinepipoca": ["telecinepipoca"],
    "telecinepremium": ["telecinepremium"],
    "warner": ["warnerbrasil"]
}


def limpar_nome_base(nome):
    nome_limpo = re.sub(r"^(\|24H\|\s*|(BR|PT|US|LAT)\s*[:|\-]\s*)", "", nome, flags=re.IGNORECASE)
    nome_limpo = re.sub(r"\[.*?\]|\(.*?\)", "", nome_limpo)
    nome_limpo = re.sub(
        r"\b(FHD\d*|HD\d*|SD\d*|4K|UHD|1080P|720P|480P|H265|H\.265|¹|²|³|HEVC|BACKUP|RESERVA|ALT|LINK\s*\d*|\.265)\b",
        "",
        nome_limpo,
        flags=re.IGNORECASE,
    )
    nome_limpo = re.sub(r"\s+", " ", nome_limpo).strip(" -|:*")
    return nome_limpo if nome_limpo else nome


def normalizar_para_comparacao(texto):
    texto = (
        unicodedata.normalize("NFD", texto)
        .encode("ascii", "ignore")
        .decode("utf-8")
    )
    texto = limpar_nome_base(texto)
    chave = re.sub(r"[^a-z0-9]", "", texto.lower())

    for chave_principal, variacoes in SINONIMOS.items():
        if chave in variacoes:
            return chave_principal
    return chave


def carregar_canais_permitidos(caminho):
    if not os.path.exists(caminho):
        print(f"ERRO: O arquivo {caminho} não foi encontrado na pasta.")
        sys.exit(1)

    mapa_permitidos = {}
    with open(caminho, "r", encoding="utf-8") as f:
        for linha in f:
            nome_original = linha.strip()
            if nome_original and not nome_original.startswith("#"):
                chave = normalizar_para_comparacao(nome_original)
                if chave:
                    mapa_permitidos[chave] = nome_original

    if not mapa_permitidos:
        print(f"ERRO: O arquivo {caminho} está vazio.")
        sys.exit(1)

    return mapa_permitidos


def url_invalida_ou_vod(url):
    url_lower = url.lower().split("?")[0]
    if url_lower.endswith("error.txt") or url_lower.endswith(EXTENSOES_VOD):
        return True
    if any(p in url_lower for p in ("/movie/", "/series/", "/vod/")):
        return True
    if any(dom in url_lower for dom in DOMINIOS_IGNORADOS):
        return True
    return False


def pontuacao_qualidade(nome_original, url):
    nome_up = nome_original.upper()
    bonus_formato = 0.0 if ".m3u8" in url.lower() else 0.5

    if re.search(r"\b(BACKUP|RESERVA|ALT)\b", nome_up):
        base = 6
    elif re.search(r"\b(4K|UHD|2160P)\b", nome_up):
        base = 1
    elif re.search(r"\b(FHD\d*|1080P)\b", nome_up):
        base = 2
    elif re.search(r"\b(HD\d*|720P)\b", nome_up):
        base = 3
    elif re.search(r"\b(SD\d*|480P)\b", nome_up):
        base = 5
    else:
        base = 4

    return base + bonus_formato


def testar_link(url):
    """Testa se a URL responde e entrega um stream válido."""
    headers = {
        "User-Agent": "VLC/3.0.18 LibVLC/3.0.18",
        "Range": "bytes=0-1024",
    }
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_VALIDACAO) as resp:
            status = resp.getcode()
            if status not in (200, 206):
                return url, False

            content_type = resp.headers.get("Content-Type", "").lower()
            # Rejeita páginas HTML de erro (ex: página de bloqueio ou 404 com status 200)
            if "text/html" in content_type:
                return url, False

            dados = resp.read(512)
            if not dados:
                return url, False

            # Se for playlist HLS (.m3u8), valida a assinatura do arquivo
            if ".m3u8" in url.lower() or "mpegurl" in content_type:
                texto = dados.decode("utf-8", errors="ignore").strip()
                if not texto.startswith("#EXTM3U"):
                    return url, False

            return url, True
    except Exception:
        return url, False


try:
    mapa_permitidos = carregar_canais_permitidos(arquivo_filtro)
    print(f"Filtro ativo: {len(mapa_permitidos)} canais buscados.")

    canais_agrupados = {}

    for idx, url in enumerate(urls_m3u, start=1):
        print(f"[{idx}/{len(urls_m3u)}] Baixando lista: {url}")
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        try:
            with urllib.request.urlopen(req, timeout=20) as response:
                linhas = response.read().decode("utf-8", errors="ignore").splitlines()
        except Exception as erro_url:
            print(f"AVISO: Não foi possível baixar esta lista ({erro_url}). Pulando...")
            continue

        canal_atual = None

        for linha in linhas:
            linha = linha.strip()
            if not linha:
                continue

            if linha.startswith("#EXTINF"):
                nome_original = (
                    linha.split(",")[-1].strip() if "," in linha else "Canal Sem Nome"
                )
                chave_comparacao = normalizar_para_comparacao(nome_original)

                if chave_comparacao not in mapa_permitidos:
                    canal_atual = None
                    continue

                match_logo = re.search(r'tvg-logo="([^"]*)"', linha)
                logo = match_logo.group(1).strip() if match_logo else ""
                if logo.startswith("data:image"):
                    logo = ""

                match_cat = re.search(r'group-title="([^"]*)"', linha)
                categoria = (
                    match_cat.group(1).strip()
                    if (match_cat and match_cat.group(1).strip())
                    else "Geral"
                )

                canal_atual = {
                    "chave": chave_comparacao,
                    "nome_original": nome_original,
                    "logo": logo,
                    "categoria": categoria,
                }

            elif not linha.startswith("#") and canal_atual:
                if url_invalida_ou_vod(linha):
                    canal_atual = None
                    continue

                chave = canal_atual["chave"]
                prioridade = pontuacao_qualidade(canal_atual["nome_original"], linha)

                if chave not in canais_agrupados:
                    canais_agrupados[chave] = {
                        "canal": mapa_permitidos[chave],
                        "logo": canal_atual["logo"],
                        "categoria": canal_atual["categoria"],
                        "fontes": [],
                    }
                else:
                    if not canais_agrupados[chave]["logo"] and canal_atual["logo"]:
                        canais_agrupados[chave]["logo"] = canal_atual["logo"]

                urls_existentes = {f["url"] for f in canais_agrupados[chave]["fontes"]}
                if linha not in urls_existentes:
                    canais_agrupados[chave]["fontes"].append(
                        {"url": linha, "prioridade": prioridade}
                    )

                canal_atual = None

    # --- ETAPA DE VALIDAÇÃO EM PARALELO ---
    todas_urls_unicas = set()
    for dados in canais_agrupados.values():
        for fonte in dados["fontes"]:
            todas_urls_unicas.add(fonte["url"])

    total_urls = len(todas_urls_unicas)
    print(f"\nValidando {total_urls} links únicos (usando {MAX_WORKERS} conexões simultâneas)...")

    urls_validas = set()

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        futuros = {executor.submit(testar_link, u): u for u in todas_urls_unicas}
        for futuro in as_completed(futuros):
            url_testada, esta_online = futuro.result()
            if esta_online:
                urls_validas.add(url_testada)

    print("Validação concluída!")

    # --- MONTAGEM DO CATÁLOGO APENAS COM LINKS ONLINE ---
    blocos_finais = []
    canais_salvos = set()

    for chave in mapa_permitidos:
        if chave not in canais_agrupados:
            continue

        dados = canais_agrupados[chave]
        # Filtra apenas as fontes que passaram no teste
        fontes_online = [f for f in dados["fontes"] if f["url"] in urls_validas]

        if not fontes_online:
            continue

        fontes_ordenadas = sorted(fontes_online, key=lambda x: x["prioridade"])

        if LIMITE_FONTES_POR_CANAL > 0:
            fontes_ordenadas = fontes_ordenadas[:LIMITE_FONTES_POR_CANAL]

        bloco = [
            f"canal: {dados['canal']}",
            f"logo: {dados['logo']}",
            f"categoria: {dados['categoria']}",
        ]

        for indice, item in enumerate(fontes_ordenadas):
            nome_fonte = "Principal" if indice == 0 else f"Opção {indice}"
            bloco.append(f"fonte: {item['url']}")
            bloco.append(f"nome: {nome_fonte}")

        blocos_finais.append("\n".join(bloco))
        canais_salvos.add(chave)

    with open(arquivo_saida, "w", encoding="utf-8") as f:
        f.write("\n\n".join(blocos_finais))

    faltantes = [
        nome_escrito
        for chave, nome_escrito in mapa_permitidos.items()
        if chave not in canais_salvos
    ]

    print("-" * 40)
    print(f"SUCESSO: {len(blocos_finais)} canais com links ONLINE salvos em {arquivo_saida}.")

    if faltantes:
        print(f"\nATENÇÃO: {len(faltantes)} canais não foram encontrados ou estão 100% OFFLINE:")
        for item in faltantes:
            print(f" - {item}")
    else:
        print("\n100% dos canais do seu permitidos.txt estão online e foram salvos!")

except Exception as e:
    print(f"\nErro geral ao processar as listas: {e}")

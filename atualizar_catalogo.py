import os
import re
import sys
import unicodedata
import urllib.request

# 1. Configurações
PASTA_DO_SCRIPT = os.path.dirname(os.path.abspath(__file__))
#NOME_SUBPASTA = "Base"  # <-- Coloque aqui o nome da pasta desejada

#PASTA_SAIDA = os.path.join(PASTA_DO_SCRIPT, NOME_SUBPASTA)
#os.makedirs(PASTA_SAIDA, exist_ok=True)  # Cria a pasta automaticamente se não existir

urls_m3u = [
  "https://raw.githubusercontent.com/Ramys/Iptv-Brasil-2026/refs/heads/master/CanaisBR%20-%20Completo.m3u8",
  "https://raw.githubusercontent.com/ItaloQroz/lista-SAIMO/refs/heads/main/listas/0-canais-completo.m3u",
  "https://raw.githubusercontent.com/M4RC3L002/saimo-playlist/refs/heads/main/saimo-tv-todos-canais.m3u",
  "https://raw.githubusercontent.com/joncruzob/Iptv-Brasil-2026/refs/heads/main/Canais.m3u",
  "https://raw.githubusercontent.com/luizantunes3/listas-tv/refs/heads/main/saimo-tv-todos-canais.m3u",
  "https://raw.githubusercontent.com/josemtocco/runtimetv/refs/heads/main/lista.m3u",
]

arquivo_filtro = os.path.join(PASTA_DO_SCRIPT, "permitidos.txt")
arquivo_saida = os.path.join(PASTA_DO_SCRIPT, "catalogo.txt")
arquivo_faltantes = os.path.join(PASTA_DO_SCRIPT, "nao_encontrados.txt")  # Ou use PASTA_DO_SCRIPT se quiser fora

# Extensões de filmes e séries ignoradas
EXTENSOES_VOD = (".mp4", ".mkv", ".avi", ".mov", ".wmv", ".flv")

# Mapeia variações comuns de nomes nas listas M3U para a mesma chave
SINONIMOS = {
    "ae": ["ae", "aechannel", "aebrasil"],
    "cartoonnetwork": ["cartoonnetwork", "cartoonnetwoork", "cartoon"],
    "cnn": ["cnn", "cnnbrasil"],
    "ge": ["ge", "getv", "globoesporte", "canaisge"],
    "discoveryhomehealth": ["discoveryhh"],
    "investigacaodiscovery": ["investigacaodiscovery", "id", "discoveryid", "idinvestigacaodiscovery"],
    "jovenpannews": ["jpnews"],
    "globoplaynovelas": ["globoplaynovelas", "novelasgloboplay"],
    "runtimecinespanto": ["runtimecinespanto","runtimecineespanto", "cinespanto"],
    "sony": ["sony", "sonychannel", "canalsony"],
    "studiouniversal": ["studiouniversal", "studio"],
    "tntseries": ["tntseries", "tntserie"],
    "universalchannel": ["universalchannel", "universaltv", "universal"],
    "warner": ["warner", "warnerchannel", "warnertv"],
}


def limpar_nome_base(nome):
  nome_limpo = re.sub(
      r"^(BR|PT|US|LAT)\s*[:|\-]\s*", "", nome, flags=re.IGNORECASE
  )
  nome_limpo = re.sub(r"\[.*?\]|\(.*?\)", "", nome_limpo)
  nome_limpo = re.sub(
      r"\b(FHD\d*|HD\d*|SD\d*|4K|UHD|1080P|720P|480P|H265|H.265|¹|²|³|HEVC|BACKUP|RESERVA|ALT|LINK\s*\d*)\b",
      "",
      nome_limpo,
      flags=re.IGNORECASE,
  )
  nome_limpo = re.sub(r"\s+", " ", nome_limpo).strip(" -|:")
  return nome_limpo if nome_limpo else nome


def normalizar_para_comparacao(texto):
  texto = (
      unicodedata.normalize("NFD", texto)
      .encode("ascii", "ignore")
      .decode("utf-8")
  )
  texto = re.sub(
      r"^(BR|PT|US|LAT)\s*[:|\-]\s*", "", texto, flags=re.IGNORECASE
  )
  texto = limpar_nome_base(texto)
  chave = re.sub(r"[^a-z0-9]", "", texto.lower())

  # Unifica sinônimos na mesma chave principal
  for chave_principal, variacoes in SINONIMOS.items():
    if chave in variacoes:
      return chave_principal
  return chave


def carregar_canais_permitidos(caminho):
  if not os.path.exists(caminho):
    print(f"ERRO: O arquivo '{caminho}' não foi encontrado na pasta.")
    sys.exit(1)

  mapa_permitidos = {}
  with open(caminho, "r", encoding="utf-8") as f:
    for linha in f:
      nome_original = linha.strip()
      if nome_original:
        chave = normalizar_para_comparacao(nome_original)
        if chave:
          mapa_permitidos[chave] = nome_original

  if not mapa_permitidos:
    print(f"ERRO: O arquivo '{caminho}' está vazio.")
    sys.exit(1)

  return mapa_permitidos


def eh_vod(url):
  url_lower = url.lower().split("?")[0]
  if url_lower.endswith(EXTENSOES_VOD):
    return True
  if "/movie/" in url_lower or "/series/" in url_lower or "/vod/" in url_lower:
    return True
  return False


def pontuacao_qualidade(nome_original):
  nome_up = nome_original.upper()
  if re.search(r"\b(BACKUP|RESERVA|ALT)\b", nome_up):
    return 6
  if re.search(r"\b(4K|UHD|2160P)\b", nome_up):
    return 1
  if re.search(r"\b(FHD\d*|1080P)\b", nome_up):
    return 2
  if re.search(r"\b(HD\d*|720P)\b", nome_up):
    return 3
  if re.search(r"\b(SD\d*|480P)\b", nome_up):
    return 5
  return 4


try:
  mapa_permitidos = carregar_canais_permitidos(arquivo_filtro)
  print(f"Filtro ativo: {len(mapa_permitidos)} canais buscados.")

  canais_agrupados = {}

  # Percorre todos os links configurados em urls_m3u
  for idx, url in enumerate(urls_m3u, start=1):
    print(f"\n[{idx}/{len(urls_m3u)}] Baixando lista: {url}")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})

    try:
      with urllib.request.urlopen(req, timeout=20) as response:
        linhas = response.read().decode("utf-8", errors="ignore").splitlines()
    except Exception as erro_url:
      print(f"  AVISO: Não foi possível baixar esta lista ({erro_url}). Pulando...")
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
        nome_base = limpar_nome_base(nome_original)
        chave_comparacao = normalizar_para_comparacao(nome_original)
        prioridade = pontuacao_qualidade(nome_original)

        match_logo = re.search(r'tvg-logo="([^"]*)"', linha)
        logo = match_logo.group(1).strip() if match_logo else ""

        match_cat = re.search(r'group-title="([^"]*)"', linha)
        categoria = (
            match_cat.group(1).strip()
            if (match_cat and match_cat.group(1).strip())
            else "Geral"
        )

        canal_atual = {
            "chave": chave_comparacao,
            "nome_exibicao": nome_base,
            "logo": logo,
            "categoria": categoria,
            "prioridade": prioridade,
        }

      elif not linha.startswith("#") and canal_atual:
        # Ignora links quebrados (error.txt) ou arquivos VOD
        if linha.lower().endswith("error.txt") or eh_vod(linha):
          canal_atual = None
          continue

        chave = canal_atual["chave"]

        if chave not in mapa_permitidos:
          canal_atual = None
          continue

        if chave not in canais_agrupados:
          canais_agrupados[chave] = {
              "canal": canal_atual["nome_exibicao"],
              "logo": canal_atual["logo"],
              "categoria": canal_atual["categoria"],
              "fontes": [],
          }
        else:
          # Preenche a logo caso a lista anterior não tivesse
          if not canais_agrupados[chave]["logo"] and canal_atual["logo"]:
            canais_agrupados[chave]["logo"] = canal_atual["logo"]

        # Evita adicionar URLs repetidas vindas de listas diferentes
        urls_existentes = [f["url"] for f in canais_agrupados[chave]["fontes"]]
        if linha not in urls_existentes:
          canais_agrupados[chave]["fontes"].append(
              {"url": linha, "prioridade": canal_atual["prioridade"]}
          )

        canal_atual = None

  blocos_finais = []
  for dados in canais_agrupados.values():
    fontes_ordenadas = sorted(dados["fontes"], key=lambda x: x["prioridade"])

    bloco = [
        f"canal: {dados['canal']}",
        f"logo: {dados['logo']}",
        f"categoria: {dados['categoria']}",
    ]

    for indice, item in enumerate(fontes_ordenadas):
      if indice == 0:
        nome_fonte = "Principal"
      elif indice == 1:
        nome_fonte = "Opção 1"
      else:
        nome_fonte = f"Opção {indice}"

      bloco.append(f"fonte: {item['url']}")
      bloco.append(f"nome: {nome_fonte}")

    blocos_finais.append("\n".join(bloco))

  with open(arquivo_saida, "w", encoding="utf-8") as f:
    f.write("\n\n".join(blocos_finais))

  faltantes = [
      nome_escrito
      for chave, nome_escrito in mapa_permitidos.items()
      if chave not in canais_agrupados
  ]

  print("\n" + "-" * 40)
  print(f"SUCESSO: {len(blocos_finais)} canais salvos em '{arquivo_saida}'.")

  if faltantes:
    print(f"\nATENÇÃO: {len(faltantes)} canais da sua lista NÃO foram encontrados:")
    for item in faltantes:
      print(f"  - {item}")

    with open(arquivo_faltantes, "w", encoding="utf-8") as f:
      f.write("\n".join(faltantes))
    print(f"\n(A lista acima também foi salva em '{arquivo_faltantes}')")
  else:
    print("\n100% dos canais do seu permitidos.txt foram encontrados!")
    if os.path.exists(arquivo_faltantes):
      os.remove(arquivo_faltantes)
  print("-" * 40)

except Exception as e:
  print(f"Erro geral ao processar as listas: {e}")

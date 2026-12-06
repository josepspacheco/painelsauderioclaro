import os
import requests
import pandas as pd
from datetime import datetime

os.makedirs("dados", exist_ok=True)
GEOCODE_7 = "3543905"  # Rio Claro - SP (7 dígitos)
GEOCODE_6 = "354390"   # Rio Claro - SP (6 dígitos - padrão DATASUS)
ANO_ATUAL = datetime.now().year
ANOS_COLETA = [2024, 2025, ANO_ATUAL]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) PainelSaudeRioClaro/1.0",
    "Accept": "application/json, text/csv, */*",
}


def coletar_infodengue():
    print("Coletando dados do InfoDengue (Fiocruz)...")
    url = "https://info.dengue.mat.br/api/alertcity"
    agravos = ["dengue", "chikungunya"]
    registros = []

    for agravo in agravos:
        for ano in ANOS_COLETA:
            params = {
                "geocode": GEOCODE_7,
                "disease": agravo,
                "format": "json",
                "ew_start": 1,
                "ew_end": 53,
                "ey_start": ano,
                "ey_end": ano,
            }
            try:
                resp = requests.get(url, params=params, headers=HEADERS, timeout=30)
                resp.raise_for_status()

                dados = resp.json()
                if not isinstance(dados, list):
                    print(f"InfoDengue {agravo} {ano}: retorno inesperado ({type(dados).__name__}).")
                    continue

                if len(dados) == 0:
                    print(f"InfoDengue {agravo} {ano}: lista vazia.")
                    continue

                for item in dados:
                    if isinstance(item, dict):
                        item["agravo"] = agravo.capitalize()
                        item["ano"] = ano
                        registros.append(item)

                print(f"InfoDengue {agravo} {ano}: {len(dados)} registros obtidos.")
            except Exception as e:
                print(f"Aviso ao buscar InfoDengue {agravo} {ano}: {e}")

    if registros:
        df = pd.DataFrame(registros)
        if "SE" in df.columns:
            df["semana"] = pd.to_numeric(df["SE"].astype(str).str[-2:], errors="coerce")
            df = df.dropna(subset=["semana"])
            df["semana"] = df["semana"].astype(int)

        colunas_uteis = [
            "ano", "semana", "agravo", "casos", "casos_est",
            "nivel", "p_inc100k", "tempmed", "umidmed"
        ]
        df = df[[c for c in colunas_uteis if c in df.columns]]
        df = df.sort_values(by=["ano", "semana"], ascending=[True, True])
        df.to_csv("dados/arboviroses_rioclaro.csv", index=False)
        print(f"Arboviroses salvas com sucesso ({len(df)} linhas).")
    else:
        print("Nenhum dado válido retornado pelo InfoDengue; CSV não gerado.")


def descobrir_urls_srag_ckan(anos):
    """Consulta a API CKAN do OpenDataSUS para localizar os CSVs mais recentes de SRAG."""
    urls_encontradas = {}
    endpoints_ckan = [
        "https://apidatalake.saude.gov.br/api/3/action/package_search",
        "https://dadosabertos.saude.gov.br/api/3/action/package_search",
    ]

    for endpoint in endpoints_ckan:
        try:
            resp = requests.get(
                endpoint,
                params={"q": "SRAG", "rows": 20},
                headers=HEADERS,
                timeout=25,
            )
            resp.raise_for_status()
            payload = resp.json()
            resultados = payload.get("result", {}).get("results", [])

            for pkg in resultados:
                for res in pkg.get("resources", []):
                    url_res = (res.get("url") or "").strip()
                    formato = (res.get("format") or "").lower()
                    nome = (res.get("name") or "").lower()

                    if ".csv" in url_res.lower() or formato == "csv":
                        for ano in anos:
                            ano_curto = str(ano)[-2:]
                            if (
                                f"influd{ano_curto}" in url_res.lower()
                                or f"srag {ano}" in nome
                                or f"/{ano}/" in url_res.lower()
                            ):
                                # Prioriza links mais recentes / maiores na lista
                                urls_encontradas[ano] = url_res

            if urls_encontradas:
                print(f"CKAN localizou {len(urls_encontradas)} URL(s) de SRAG em {endpoint}.")
                break
        except Exception as e:
            print(f"Aviso CKAN ({endpoint}): {e}")

    return urls_encontradas


def coletar_srag_opendatasus():
    print("Coletando e agregando dados de SRAG (OpenDataSUS)...")
    urls_srag = descobrir_urls_srag_ckan(ANOS_COLETA)

    # Fallbacks caso a API CKAN não responda no momento
    fallbacks = {
        2024: "https://s3.sa-east-1.amazonaws.com/ckan.saude.gov.br/SRAG/2024/INFLUD24-26-06-2025.csv",
        2025: "https://s3.sa-east-1.amazonaws.com/ckan.saude.gov.br/SRAG/2025/INFLUD25-26-06-2025.csv",
    }
    for ano, fb_url in fallbacks.items():
        urls_srag.setdefault(ano, fb_url)

    mapa_classificacao = {
        "1": "Influenza",
        "2": "Outro Vírus Respiratório",
        "3": "Outro Agente Etiológico",
        "4": "Não Especificado",
        "5": "COVID-19",
    }

    consolidado = []

    for ano in ANOS_COLETA:
        url = urls_srag.get(ano)
        if not url:
            print(f"SRAG {ano}: nenhuma URL encontrada na CKAN.")
            continue

        try:
            print(f"Baixando SRAG {ano} de: {url}")
            chunks = pd.read_csv(
                url,
                sep=";",
                usecols=["CO_MUN_RES", "SEM_NOT", "CLASSI_FIN", "UTI", "EVOLUCAO"],
                dtype=str,
                storage_options={"User-Agent": HEADERS["User-Agent"]},
                chunksize=50000,
                low_memory=False,
            )
            df_mun = pd.concat(
                [c[c["CO_MUN_RES"] == GEOCODE_6] for c in chunks],
                ignore_index=True,
            )

            if not df_mun.empty:
                df_mun["ano"] = ano
                df_mun["semana"] = pd.to_numeric(df_mun["SEM_NOT"], errors="coerce")
                df_mun["agente"] = df_mun["CLASSI_FIN"].map(mapa_classificacao).fillna("Em Investigação")
                df_mun["internacao_uti"] = (df_mun["UTI"] == "1").astype(int)
                df_mun["obito"] = (df_mun["EVOLUCAO"] == "2").astype(int)

                agg = (
                    df_mun.groupby(["ano", "semana", "agente"], as_index=False)
                    .agg(
                        casos=("CO_MUN_RES", "count"),
                        uti=("internacao_uti", "sum"),
                        obitos=("obito", "sum"),
                    )
                )
                consolidado.append(agg)
                print(f"SRAG {ano}: {len(df_mun)} notificações de Rio Claro agregadas.")
            else:
                print(f"SRAG {ano}: 0 registros para {GEOCODE_6}.")
        except Exception as e:
            print(f"Aviso SRAG {ano}: {e}")

    if consolidado:
        df_final = pd.concat(consolidado, ignore_index=True)
        df_final.to_csv("dados/srag_rioclaro.csv", index=False)
        print("SRAG agregado salvo com sucesso.")


if __name__ == "__main__":
    coletar_infodengue()
    coletar_srag_opendatasus()

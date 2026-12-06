import os
import requests
import pandas as pd
from datetime import datetime

os.makedirs("dados", exist_ok=True)
GEOCODE_7 = "3543905"  # Rio Claro - SP (7 dígitos)
GEOCODE_6 = "354390"   # Rio Claro - SP (6 dígitos - padrão DATASUS)
ANO_ATUAL = datetime.now().year
ANOS_COLETA = [2024, 2025, ANO_ATUAL]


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
                resp = requests.get(url, params=params, timeout=30)
                resp.raise_for_status()
                dados = resp.json()
                if isinstance(dados, list):
                    for item in dados:
                        item["agravo"] = agravo.capitalize()
                        item["ano"] = ano
                        registros.append(item)
            except Exception as e:
                print(f"Aviso ao buscar {agravo} {ano}: {e}")

    if registros:
        df = pd.DataFrame(registros)
        # Converte SE (ex: 202612) para número da semana (12)
        df["semana"] = df["SE"].astype(str).str[-2:].astype(int)
        colunas_uteis = [
            "ano", "semana", "agravo", "casos", "casos_est",
            "nivel", "p_inc100k", "tempmed", "umidmed"
        ]
        df = df[[c for c in colunas_uteis if c in df.columns]]
        df = df.sort_values(by=["ano", "semana"], ascending=[True, True])
        df.to_csv("dados/arboviroses_rioclaro.csv", index=False)
        print("Arboviroses salvas com sucesso.")


def coletar_srag_opendatasus():
    print("Coletando e agregando dados de SRAG (OpenDataSUS)...")
    # URLs padrão do OpenDataSUS para SRAG (2024 a 2026)
    urls_srag = {
        2024: "https://s3.sa-east-1.amazonaws.com/ckan.saude.gov.br/SRAG/2024/INFLUD24-26-06-2025.csv",
        2025: "https://s3.sa-east-1.amazonaws.com/ckan.saude.gov.br/SRAG/2025/INFLUD25-26-06-2025.csv",
        2026: "https://s3.sa-east-1.amazonaws.com/ckan.saude.gov.br/SRAG/2026/INFLUD26-01-12-2026.csv",
    }

    mapa_classificacao = {
        "1": "Influenza",
        "2": "Outro Vírus Respiratório",
        "3": "Outro Agente Etiológico",
        "4": "Não Especificado",
        "5": "COVID-19",
    }

    consolidado = []

    for ano, url in urls_srag.items():
        try:
            # Lê em blocos (chunks) para não estourar a memória RAM do GitHub Actions
            chunks = pd.read_csv(
                url,
                sep=";",
                usecols=["CO_MUN_RES", "SEM_NOT", "CLASSI_FIN", "UTI", "EVOLUCAO"],
                dtype=str,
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

                # Agregação LGPD: apenas totais por semana e agente etiológico
                agg = (
                    df_mun.groupby(["ano", "semana", "agente"], as_index=False)
                    .agg(
                        casos=("CO_MUN_RES", "count"),
                        uti=("internacao_uti", "sum"),
                        obitos=("obito", "sum"),
                    )
                )
                consolidado.append(agg)
        except Exception as e:
            print(f"Aviso SRAG {ano} (verifique atualização da URL no OpenDataSUS): {e}")

    if consolidado:
        df_final = pd.concat(consolidado, ignore_index=True)
        df_final.to_csv("dados/srag_rioclaro.csv", index=False)
        print("SRAG agregado salvo com sucesso.")


if __name__ == "__main__":
    coletar_infodengue()
    coletar_srag_opendatasus()

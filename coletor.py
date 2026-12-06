import os
import requests
import pandas as pd
from datetime import datetime, timedelta

os.makedirs("dados", exist_ok=True)
GEOCODE_6 = "354390"  # Rio Claro - SP (6 dígitos - padrão DATASUS)
ANO_ATUAL = datetime.now().year
ANOS_COLETA = [2024, 2025, ANO_ATUAL]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) PainelSaudeRioClaro/1.0",
}


def encontrar_url_srag_recente(ano: int):
    """Testa datas recentes (últimos 30 dias) para achar o CSV semanal publicado no S3 do OpenDataSUS."""
    ano_curto = str(ano)[-2:]
    hoje = datetime.now()
    for dias_atras in range(0, 35):
        data_teste = (hoje - timedelta(days=dias_atras)).strftime("%d-%m-%Y")
        url_teste = f"https://s3.sa-east-1.amazonaws.com/ckan.saude.gov.br/SRAG/{ano}/INFLUD{ano_curto}-{data_teste}.csv"
        try:
            r = requests.head(url_teste, headers=HEADERS, timeout=10)
            if r.status_code == 200:
                return url_teste
        except Exception:
            continue
    return None


def coletar_dengue_opendatasus():
    print("Coletando e agregando dados de Dengue (OpenDataSUS / SINAN)...")
    consolidado = []

    for ano in ANOS_COLETA:
        ano_curto = str(ano)[-2:]
        url = f"https://s3.sa-east-1.amazonaws.com/ckan.saude.gov.br/SINAN/Dengue/csv/DENGBR{ano_curto}.csv.zip"
        try:
            print(f"Verificando Dengue {ano} em: {url}")
            chunks = pd.read_csv(
                url,
                sep=",",
                compression="zip",
                usecols=["ID_MUNICIP", "SEM_NOT", "CLASSI_FIN", "EVOLUCAO"],
                dtype=str,
                storage_options={"User-Agent": HEADERS["User-Agent"]},
                chunksize=100000,
                low_memory=False,
            )
            df_mun = pd.concat(
                [c[c["ID_MUNICIP"] == GEOCODE_6] for c in chunks],
                ignore_index=True,
            )

            if not df_mun.empty:
                # SEM_NOT no SINAN vem no formato AAAASS (ex: 202615) -> pega os 2 últimos dígitos
                df_mun["ano"] = ano
                df_mun["semana"] = pd.to_numeric(df_mun["SEM_NOT"].astype(str).str[-2:], errors="coerce")
                df_mun = df_mun.dropna(subset=["semana"])
                df_mun["semana"] = df_mun["semana"].astype(int)
                df_mun["agravo"] = "Dengue"
                # Descarta descartados (CLASSI_FIN == '5') para casos prováveis/notificados válidos
                df_mun["provavel"] = (df_mun["CLASSI_FIN"] != "5").astype(int)

                agg = (
                    df_mun.groupby(["ano", "semana", "agravo"], as_index=False)
                    .agg(
                        casos=("ID_MUNICIP", "count"),
                        casos_est=("provavel", "sum"),
                    )
                )
                agg["nivel"] = agg["casos"].apply(
                    lambda x: 4 if x >= 100 else (3 if x >= 30 else (2 if x >= 10 else 1))
                )
                consolidado.append(agg)
                print(f"Dengue {ano}: {len(df_mun)} notificações de Rio Claro agregadas.")
            else:
                print(f"Dengue {ano}: 0 registros encontrados para {GEOCODE_6}.")
        except Exception as e:
            print(f"Aviso Dengue {ano}: {e}")

    if consolidado:
        df_final = pd.concat(consolidado, ignore_index=True)
        df_final = df_final.sort_values(by=["ano", "semana"], ascending=[True, True])
        df_final.to_csv("dados/arboviroses_rioclaro.csv", index=False)
        print(f"Arboviroses salvas com sucesso ({len(df_final)} semanas).")


def coletar_srag_opendatasus():
    print("Coletando e agregando dados de SRAG (OpenDataSUS)...")
    urls_fixas = {
        2024: "https://s3.sa-east-1.amazonaws.com/ckan.saude.gov.br/SRAG/2024/INFLUD24-26-06-2025.csv",
        2025: "https://s3.sa-east-1.amazonaws.com/ckan.saude.gov.br/SRAG/2025/INFLUD25-26-06-2025.csv",
    }

    mapa_classificacao = {
        "1": "Influenza",
        "2": "Outro Vírus Respiratório",
        "3": "Outro Agente Etiológico",
        "4": "Não Especificado",
        "5": "COVID-19",
    }

    consolidado = []

    for ano in ANOS_COLETA:
        url = urls_fixas.get(ano) or encontrar_url_srag_recente(ano)
        if not url:
            print(f"SRAG {ano}: nenhum arquivo recente localizado no S3.")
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
        except Exception as e:
            print(f"Aviso SRAG {ano}: {e}")

    if consolidado:
        df_final = pd.concat(consolidado, ignore_index=True)
        df_final.to_csv("dados/srag_rioclaro.csv", index=False)
        print("SRAG agregado salvo com sucesso.")


if __name__ == "__main__":
    coletar_dengue_opendatasus()
    coletar_srag_opendatasus()

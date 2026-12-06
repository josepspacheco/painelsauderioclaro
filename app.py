import streamlit as st
import pandas as pd
import plotly.express as px
import os

st.set_page_config(
    page_title="Monitor Epidemiológico - Rio Claro/SP",
    page_icon="📊",
    layout="wide",
)

# Cabeçalho Institucional
st.title("📊 Painel de Monitoramento Epidemiológico — Rio Claro/SP")
st.markdown(
    "Acompanhamento semanal público de **Arboviroses** e **Síndromes Respiratórias Agudas Graves (SRAG)** "
    "de residentes do município (Código IBGE: `3543905`)."
)

# Carregamento seguro dos dados
@st.cache_data(ttl=3600)
def carregar_dados():
    df_arbo = pd.read_csv("dados/arboviroses_rioclaro.csv") if os.path.exists("dados/arboviroses_rioclaro.csv") else pd.DataFrame()
    df_srag = pd.read_csv("dados/srag_rioclaro.csv") if os.path.exists("dados/srag_rioclaro.csv") else pd.DataFrame()
    return df_arbo, df_srag

df_arbo, df_srag = carregar_dados()

# Filtros na Barra Lateral
st.sidebar.header("Filtros")
anos_disponiveis = sorted(df_arbo["ano"].unique(), reverse=True) if not df_arbo.empty else [2026]
ano_selecionado = st.sidebar.selectbox("Ano Epidemiológico", anos_disponiveis)

aba1, aba2, aba3 = st.tabs([
    "🦟 Arboviroses (Dengue / Chikungunya)",
    "🫁 Síndromes Respiratórias (SRAG)",
    "ℹ️ Metodologia e Fontes"
])

# ================= ABA 1: ARBOVIROSES =================
with aba1:
    if df_arbo.empty:
        st.warning("Base de arboviroses ainda não gerada. Execute o coletor.")
    else:
        agravo_sel = st.radio("Selecione o Agravo:", ["Dengue", "Chikungunya"], horizontal=True)
        df_f = df_arbo[(df_arbo["ano"] == ano_selecionado) & (df_arbo["agravo"] == agravo_sel)].copy()

        if not df_f.empty:
            ultima_se = df_f.iloc[-1]
            mapa_nivel = {
                1: ("🟢 Verde (Baixo Risco)", "normal"),
                2: ("🟡 Amarelo (Atenção)", "off"),
                3: ("🟠 Laranja (Transmissão)", "inverse"),
                4: ("🔴 Vermelho (Epidemia)", "inverse"),
            }
            texto_alerta, _ = mapa_nivel.get(int(ultima_se.get("nivel", 1)), ("⚪ Sem dados", "normal"))

            # KPIs
            c1, c2, c3, c4 = st.columns(4)
            c1.metric("Última Semana (SE)", f"SE {int(ultima_se['semana']):02d}/{ano_selecionado}")
            c2.metric("Nível de Alerta (Fiocruz)", texto_alerta)
            c3.metric("Casos na Última SE", f"{int(ultima_se['casos'])}", f"Prováveis: {int(ultima_se['casos_est'])}")
            c4.metric(f"Acumulado Notificado ({ano_selecionado})", f"{int(df_f['casos'].sum()):,}".replace(",", "."))
            st.divider()

            # Gráfico de Curva Epidêmica
            fig = px.bar(
                df_f,
                x="semana",
                y="casos",
                labels={"semana": "Semana Epidemiológica", "casos": "Casos Notificados"},
                title=f"Curva Semanal de {agravo_sel} em Rio Claro ({ano_selecionado})",
                color_discrete_sequence=["#1f77b4"],
            )
            fig.add_scatter(
                x=df_f["semana"],
                y=df_f["casos_est"],
                mode="lines+markers",
                name="Casos Prováveis (Não Descartados)",
                line=dict(color="#d62728", width=2),
            )
            fig.update_layout(xaxis=dict(dtick=2), hovermode="x unified")
            st.plotly_chart(fig, use_container_width=True)

            # Botão de transparência / download
            st.download_button(
                label="⬇️ Baixar tabela consolidada (CSV)",
                data=df_f.to_csv(index=False).encode("utf-8"),
                file_name=f"{agravo_sel.lower()}_rioclaro_{ano_selecionado}.csv",
                mime="text/csv",
            )

# ================= ABA 2: SRAG =================
with aba2:
    if df_srag.empty:
        st.info("Dados de SRAG ainda não disponíveis ou aguardando atualização da URL anual.")
    else:
        df_s = df_srag[df_srag["ano"] == ano_selecionado]
        c1, c2, c3 = st.columns(3)
        c1.metric(f"Internações por SRAG ({ano_selecionado})", int(df_s["casos"].sum()))
        c2.metric("Internações em UTI", int(df_s["uti"].sum()))
        c3.metric("Óbitos por SRAG", int(df_s["obitos"].sum()))

        fig_srag = px.bar(
            df_s,
            x="semana",
            y="casos",
            color="agente",
            title=f"Hospitalizações por SRAG segundo Agente Etiológico ({ano_selecionado})",
            labels={"semana": "Semana Epidemiológica", "casos": "Internações", "agente": "Agente"},
        )
        st.plotly_chart(fig_srag, use_container_width=True)

# ================= ABA 3: METODOLOGIA =================
with aba3:
    st.markdown("""
    ### Notas Metodológicas e Transparência
    * **Arboviroses:** Extraídas semanalmente via API pública do sistema **InfoDengue** (Fiocruz / FGV), alimentado pelas notificações do SINAN. Os *casos estimados* utilizam modelagem estatística (*nowcasting*) para corrigir o atraso natural entre a data dos primeiros sintomas e a digitação da ficha.
    * **SRAG:** Extraídos da base aberta **OpenDataSUS** (SIVEP-Gripe / Ministério da Saúde), filtrando exclusivamente residentes do município de Rio Claro (`354390`).
    * **Privacidade (LGPD):** Este painel exibe exclusivamente dados estatísticos agregados por Semana Epidemiológica, sem qualquer dado pessoal ou identificável.
    * **Atualização:** Automatizada toda terça-feira.
    """)

"""Carteira de Investimentos: app Streamlit.

Rode com `streamlit run app.py` (ou pelo iniciar.bat / Carteira.exe).
"""
from __future__ import annotations

from datetime import date

import altair as alt
import pandas as pd
import streamlit as st

from carteira import calculo, dados, mercado
from carteira import importar_avenue as ia

st.set_page_config(page_title="Carteira de Investimentos", page_icon="📈", layout="wide")

PAGINAS = ["Resumo", "Ativos", "Movimentações", "Cotas dos fundos", "Importar extrato"]
VERDE, VERMELHO, AZUL, CINZA = "#0F7B5F", "#C8102E", "#2B5C8A", "#9AA5A2"


# ------------------------------------------------------------------ dados de mercado (com cache)

@st.cache_data(ttl=6 * 3600, show_spinner=False)
def _yahoo(ticker: str, inicio: date):
    try:
        return mercado.yahoo_historico(ticker, inicio)
    except mercado.SemDados:
        return None, None


@st.cache_data(ttl=6 * 3600, show_spinner=False)
def _bcb(nome: str, inicio: date):
    try:
        return mercado.serie_bcb(nome, inicio)
    except mercado.SemDados:
        return None, None


def carregar_fontes(ativos: pd.DataFrame, movs: pd.DataFrame, cotas: pd.DataFrame):
    f = calculo.Fontes()
    avisos: list[str] = []
    if movs.empty or movs["data"].isna().all():
        return f, avisos
    inicio = movs["data"].min().date()
    usados = set(movs["ativo"])
    a = ativos[ativos["codigo"].isin(usados)]
    salvos: list[str] = []
    with st.spinner("Buscando cotações, dólar e taxas..."):
        for r in a.to_dict("records"):
            calc = (r.get("calculo") or "").strip().lower()
            if calc == "mercado" and r.get("ticker"):
                s, do_cache = _yahoo(r["ticker"], inicio)
                if s is not None:
                    f.precos[r["codigo"]] = s
                    if do_cache:
                        salvos.append(r["ticker"])
            elif calc == "manual":
                c = cotas[cotas["fundo"] == r["codigo"]].dropna(subset=["data", "cota"]).sort_values("data")
                if len(c):
                    f.precos[r["codigo"]] = pd.Series(c["cota"].values, index=c["data"].values)
        precisa = {"ptax": (a["moeda"] == "USD").any(), "cdi": (a["calculo"] == "cdi").any(),
                   "selic": (a["calculo"] == "selic").any(), "ipca": (a["calculo"] == "ipca").any()}
        for nome, sim in precisa.items():
            if not sim:
                continue
            s, do_cache = _bcb(nome, inicio)
            if s is None:
                avisos.append(f"Não consegui buscar {nome.upper()} no Banco Central.")
                continue
            if do_cache:
                salvos.append(nome.upper())
            setattr(f, nome, s)
    if salvos:
        avisos.insert(0, f"Sem internet agora: usando os últimos valores salvos de {', '.join(salvos)}.")
    return f, avisos


def ler_tudo():
    return dados.ler_ativos(), dados.ler_movimentacoes(), dados.ler_cotas()


# ------------------------------------------------------------------ formatação

def brl(v):
    if v is None or pd.isna(v):
        return "—"
    s = f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"R$ {s}"


def brl_sinal(v):
    if v is None or pd.isna(v):
        return "—"
    return ("-" if v < 0 else "+") + brl(abs(v))


def usd(v):
    if v is None or pd.isna(v):
        return "—"
    return f"US$ {v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def pct(v):
    if v is None or pd.isna(v):
        return "—"
    return f"{v * 100:+.2f}%".replace(".", ",")


# ------------------------------------------------------------------ páginas

def pagina_resumo():
    st.title("Resumo")
    ativos, movs, cotas = ler_tudo()
    if ativos.empty or movs.empty:
        st.info("Ainda não há investimentos lançados. Comece pela tela **Importar extrato** "
                "(extratos da Avenue) ou cadastre em **Ativos** e **Movimentações**.")
        return
    f, avisos = carregar_fontes(ativos, movs, cotas)
    hoje = pd.Timestamp.today().normalize()
    pos = calculo.posicoes(ativos, movs, f, hoje)
    if pos.empty:
        st.info("Nenhuma posição em aberto hoje.")
        return

    ptax, data_ptax = calculo.asof(f.ptax, hoje)
    sem_reais = pos["valor_brl"].isna().any()
    total = pos["valor_brl"].sum(min_count=1)
    custo = pos["custo_brl"].sum(min_count=1)
    resultado = total - custo
    brasil = pos.loc[pos["moeda"] == "BRL", "valor_brl"].sum()
    exterior_usd = pos.loc[pos["moeda"] == "USD", "valor"].sum()
    total_usd = exterior_usd + (brasil / ptax if ptax else 0.0) if (ptax or brasil == 0) else None

    c1, c2, c3, c4 = st.columns(4)
    if sem_reais:
        c1.metric("Patrimônio total (R$)", "—", help="Falta a cotação do dólar para converter os ativos em US$.")
    else:
        c1.metric("Patrimônio total (R$)", brl(total),
                  f"{brl_sinal(resultado)} ({pct(resultado / custo if custo else None)})")
    c2.metric("Patrimônio total (US$)", usd(total_usd) if total_usd is not None else "—")
    if sem_reais or not total:
        c3.metric("Brasil / Exterior", "—")
    else:
        c3.metric("Brasil / Exterior", f"{brasil / total:.0%} / {(total - brasil) / total:.0%}",
                  help=f"Brasil {brl(brasil)} · Exterior {brl(total - brasil)}")
    c4.metric("Dólar PTAX", brl(ptax) if ptax else "—",
              help=f"Cotação de {data_ptax:%d/%m/%Y}" if data_ptax is not None else None)

    sem_yahoo = []
    for r in pos.to_dict("records"):
        for a in r["avisos"]:
            if a.startswith("Sem cotação do Yahoo"):
                sem_yahoo.append(r["codigo"])
            else:
                avisos.append(f"{r['codigo']}: {a}")
        if r["calculo"] == "manual" and r["data_preco"] is not None and (hoje - pd.Timestamp(r["data_preco"])).days > 35:
            avisos.append(f"{r['codigo']}: a última cota é de {pd.Timestamp(r['data_preco']):%d/%m/%Y}. "
                          "Lance a cota atual em **Cotas dos fundos**.")
    if sem_yahoo:
        avisos.append(f"Sem cotação do Yahoo para {', '.join(sem_yahoo)}: usando o último preço lançado. "
                      "Confira a internet ou o Ticker Yahoo na tela Ativos.")
    if sem_reais:
        avisos.append("Sem a cotação do dólar (PTAX), os valores em R$ ficam em branco. Os valores em US$ estão na tabela.")
    for a in dict.fromkeys(avisos):
        st.warning(a, icon="⚠️")

    st.subheader("Posições")
    tab = pd.DataFrame({
        "Ativo": pos["codigo"], "Nome": pos["nome"], "Tipo": pos["tipo"], "Moeda": pos["moeda"],
        "Quantidade": pos.apply(lambda r: r["quantidade"] if r["calculo"] not in calculo.RF else None, axis=1),
        "Preço médio": pos.apply(lambda r: r["custo"] / r["quantidade"] if r["calculo"] not in calculo.RF and r["quantidade"] else None, axis=1),
        "Preço atual": pos["preco"],
        "Custo": pos["custo"], "Valor atual": pos["valor"], "Rentab. (moeda)": pos["rentab"] * 100,
        "Valor (R$)": pos["valor_brl"], "Resultado (R$)": pos["resultado_brl"], "Rentab. (R$)": pos["rentab_brl"] * 100,
        "% carteira": pos["pct"] * 100,
    })
    n = st.column_config.NumberColumn
    st.dataframe(tab, hide_index=True, use_container_width=True, column_config={
        "Quantidade": n(format="%.5f"), "Preço médio": n(format="%.2f"), "Preço atual": n(format="%.2f"),
        "Custo": n(format="%.2f"), "Valor atual": n(format="%.2f"), "Rentab. (moeda)": n(format="%.2f%%"),
        "Valor (R$)": n(format="R$ %.2f"), "Resultado (R$)": n(format="R$ %.2f"), "Rentab. (R$)": n(format="%.2f%%"),
        "% carteira": n(format="%.1f%%"),
    })

    col1, col2 = st.columns([2, 3])
    with col1:
        st.subheader("Divisão da carteira")
        por = st.radio("Agrupar por", ["Ativo", "Tipo", "Moeda"], horizontal=True, label_visibility="collapsed")
        chave = {"Ativo": "codigo", "Tipo": "tipo", "Moeda": "moeda"}[por]
        if sem_reais:
            st.caption("Disponível quando houver cotação do dólar.")
            g = pos.iloc[0:0]
        else:
            g = pos.groupby(chave, as_index=False)["valor_brl"].sum().sort_values("valor_brl", ascending=False)
        if not len(g):
            g = pd.DataFrame(columns=[chave, "valor_brl"])
        g["pct"] = g["valor_brl"] / g["valor_brl"].sum() if len(g) else []
        g["rotulo"] = g["pct"].map(lambda v: f"{v:.1%}".replace(".", ","))
        base = alt.Chart(g).encode(
            y=alt.Y(f"{chave}:N", sort="-x", title=None, axis=alt.Axis(labelOverlap=False, labelLimit=160)),
            x=alt.X("valor_brl:Q", title=None, axis=alt.Axis(format="~s", grid=False)),
            tooltip=[alt.Tooltip(f"{chave}:N", title=por), alt.Tooltip("valor_brl:Q", title="R$", format=",.2f"),
                     alt.Tooltip("rotulo:N", title="% carteira")],
        )
        barras = base.mark_bar(color=AZUL, cornerRadiusEnd=3)
        texto = base.mark_text(align="left", dx=4, color="#1F2A28").encode(text="rotulo:N")
        if len(g):
            st.altair_chart((barras + texto).properties(height=max(120, 34 * len(g))), use_container_width=True)
    with col2:
        st.subheader("Evolução do patrimônio")
        ev = calculo.evolucao(ativos, movs, f, hoje).dropna()
        if len(ev) > 1:
            longo = ev.melt("data", value_vars=["patrimonio", "aplicado"], var_name="serie", value_name="valor")
            longo["serie"] = longo["serie"].map({"patrimonio": "Patrimônio", "aplicado": "Valor aplicado"})
            graf = alt.Chart(longo).mark_line(point=True, strokeWidth=2).encode(
                x=alt.X("data:T", title=None, axis=alt.Axis(format="%m/%Y")),
                y=alt.Y("valor:Q", title="R$", axis=alt.Axis(format="~s")),
                color=alt.Color("serie:N", title=None, scale=alt.Scale(domain=["Patrimônio", "Valor aplicado"],
                                                                       range=[VERDE, CINZA]),
                                legend=alt.Legend(orient="top")),
                tooltip=[alt.Tooltip("data:T", title="Data", format="%d/%m/%Y"), alt.Tooltip("serie:N", title=""),
                         alt.Tooltip("valor:Q", title="R$", format=",.2f")],
            ).properties(height=320)
            st.altair_chart(graf, use_container_width=True)
            st.caption("A distância entre Patrimônio e Valor aplicado é o ganho (ou perda) acumulado.")
        else:
            st.caption("O gráfico aparece a partir do segundo mês de lançamentos.")


def pagina_ativos():
    st.title("Ativos")
    st.caption("Cada investimento é uma linha. Para incluir, use a linha vazia no fim da tabela; para apagar, "
               "marque a caixinha à esquerda e aperte Delete. No fim, clique em **Salvar**.")
    ativos = dados.ler_ativos()
    col = st.column_config
    ed = st.data_editor(
        ativos, num_rows="dynamic", hide_index=True, use_container_width=True, key="ed_ativos", height=560,
        column_config={
            "codigo": col.TextColumn("Código", required=True, help="Nome curto, sem espaços. Ex.: PETR4, CDB_BANCOX"),
            "nome": col.TextColumn("Nome"),
            "emissor": col.TextColumn("Emissor"),
            "tipo": col.SelectboxColumn("Tipo", options=dados.TIPOS, required=True),
            "moeda": col.SelectboxColumn("Moeda", options=dados.MOEDAS, required=True, default="BRL"),
            "calculo": col.SelectboxColumn("Cálculo", options=dados.CALCULOS, required=True, default="mercado",
                                           help="mercado: cotação da bolsa · manual: cota lançada · cdi/selic/pre/ipca: renda fixa"),
            "ticker": col.TextColumn("Ticker Yahoo", help="Só para cálculo mercado. Bolsa brasileira termina em .SA"),
            "taxa": col.NumberColumn("Taxa", help="Renda fixa: % do CDI (cdi) ou % ao ano (pre, ipca)", format="%.2f"),
            "isin": col.TextColumn("ISIN / CNPJ"),
        },
    )
    if st.button("Salvar", type="primary"):
        ed = ed.copy()
        ed["codigo"] = ed["codigo"].astype(str).str.strip()
        ed = ed[ed["codigo"].ne("") & ed["codigo"].ne("None")]
        erros = []
        dup = ed["codigo"][ed["codigo"].duplicated()].unique()
        if len(dup):
            erros.append(f"Códigos repetidos: {', '.join(dup)}")
        sem_ticker = ed[(ed["calculo"] == "mercado") & (ed["ticker"].fillna("").astype(str).str.strip() == "")]
        if len(sem_ticker):
            erros.append(f"Preencha o Ticker Yahoo de: {', '.join(sem_ticker['codigo'])}")
        if erros:
            for e in erros:
                st.error(e)
        else:
            dados.gravar_ativos(ed)
            st.cache_data.clear()
            st.success("Ativos salvos.")


def pagina_movimentacoes():
    st.title("Movimentações")
    st.caption("Compras, aplicações, vendas e resgates. Ações, ETFs e fundos: quantidade de cotas e preço por cota, "
               "na moeda do ativo. Renda fixa: valor em R$ na quantidade e preço em branco.")
    ativos = dados.ler_ativos()
    movs = dados.ler_movimentacoes()
    if ativos.empty:
        st.info("Cadastre os ativos primeiro (tela **Ativos**) ou use **Importar extrato**.")
        return
    filtro = st.multiselect("Filtrar por ativo", sorted(ativos["codigo"]), placeholder="Todos os ativos")
    vis = movs.copy()
    vis["data"] = vis["data"].dt.date
    if filtro:
        vis = vis[vis["ativo"].isin(filtro)]
    col = st.column_config
    ed = st.data_editor(
        vis, num_rows="dynamic", hide_index=True, use_container_width=True, key="ed_movs", height=560,
        column_config={
            "data": col.DateColumn("Data", format="DD/MM/YYYY", required=True),
            "ativo": col.SelectboxColumn("Ativo", options=sorted(ativos["codigo"]), required=True),
            "operacao": col.SelectboxColumn("Operação", options=dados.OPERACOES, required=True, default="Compra"),
            "quantidade": col.NumberColumn("Quantidade", format="%.5f", min_value=0, required=True),
            "preco": col.NumberColumn("Preço por cota", format="%.4f", min_value=0),
            "origem": col.TextColumn("Origem", disabled=False),
        },
    )
    if st.button("Salvar movimentações", type="primary"):
        ed = ed.copy()
        ed["data"] = pd.to_datetime(ed["data"])
        if filtro:  # junta com as linhas que estavam escondidas pelo filtro
            ed = pd.concat([movs[~movs["ativo"].isin(filtro)], ed], ignore_index=True)
        ruins = ed[ed["data"].isna() | ed["ativo"].isna() | ed["quantidade"].isna()]
        if len(ruins):
            st.error("Há linhas sem data, ativo ou quantidade. Complete ou apague antes de salvar.")
        else:
            dados.gravar_movimentacoes(ed)
            st.cache_data.clear()
            st.success("Movimentações salvas.")


def pagina_cotas():
    st.title("Cotas dos fundos")
    st.caption("Fundos com cálculo **manual** não atualizam sozinhos: lance a cota uma vez por mês, na moeda do fundo. "
               "Não apague as antigas: elas formam o gráfico de evolução. O extrato da Avenue em PDF já traz as cotas.")
    ativos = dados.ler_ativos()
    fundos = sorted(ativos.loc[ativos["calculo"] == "manual", "codigo"])
    if not fundos:
        st.info("Nenhum ativo com cálculo manual cadastrado.")
        return
    cotas = dados.ler_cotas()
    vis = cotas.copy()
    vis["data"] = vis["data"].dt.date
    col = st.column_config
    ed = st.data_editor(
        vis, num_rows="dynamic", hide_index=True, use_container_width=True, key="ed_cotas", height=560,
        column_config={
            "data": col.DateColumn("Data", format="DD/MM/YYYY", required=True),
            "fundo": col.SelectboxColumn("Fundo", options=fundos, required=True),
            "cota": col.NumberColumn("Cota", format="%.6f", min_value=0, required=True),
        },
    )
    if st.button("Salvar cotas", type="primary"):
        ed = ed.copy()
        ed["data"] = pd.to_datetime(ed["data"])
        dados.gravar_cotas(ed.dropna(subset=["data", "fundo", "cota"]))
        st.cache_data.clear()
        st.success("Cotas salvas.")


def pagina_importar():
    st.title("Importar extrato")
    st.markdown(
        "Envie arquivos da **Avenue**: o extrato mensal em PDF, o relatório de movimentações em CSV e/ou o "
        "relatório auxiliar de Imposto de Renda em PDF. Pode enviar vários de uma vez. "
        "Nada é gravado antes de você conferir a prévia e clicar em **Confirmar importação**."
    )
    with st.expander("Quais arquivos mandar?"):
        st.markdown(
            "- **Primeira vez:** o relatório de IR do último ano (traz a posição e o custo em 31/12) "
            "e os extratos de todos os meses depois disso.\n"
            "- **Todo mês:** o extrato do mês. As cotas dos fundos entram junto.\n"
            "- Mandar um arquivo repetido não duplica nada: o app reconhece o que já foi lançado."
        )
    arqs = st.file_uploader("Arquivos da Avenue", type=["pdf", "csv"], accept_multiple_files=True)
    if st.button("Ler arquivos", disabled=not arqs):
        lote = ia.Lote()
        for a in arqs:
            try:
                lote.juntar(ia.ler_arquivo(a.name, a.getvalue()))
            except Exception as e:  # arquivo corrompido ou diferente do esperado
                lote.avisos.append(f"{a.name}: não consegui ler ({e}).")
        ativos, movs, cotas = ler_tudo()
        st.session_state["prev"] = ia.preparar(lote, ativos, movs, cotas)
        st.session_state.pop("importado", None)

    if "importado" in st.session_state:
        r = st.session_state["importado"]
        st.success(f"Importação concluída: {r['ativos']} ativo(s), {r['movimentacoes']} movimentação(ões) e "
                   f"{r['cotas']} cota(s). Cópia de segurança dos dados anteriores em `{r['backup']}`.")
    prev = st.session_state.get("prev")
    if not prev:
        return

    for a in prev["avisos"]:
        st.warning(a, icon="⚠️")

    conf = prev["conferencia"]
    if len(conf):
        ok = (conf["diferenca"].abs() <= 1e-4).all()
        st.subheader("Conferência com o extrato " + ("✅" if ok else "⚠️"))
        st.caption("Quantidade de cada ativo calculada a partir dos lançamentos, comparada com a posição informada no arquivo.")
        st.dataframe(conf.rename(columns={"ativo": "Ativo", "data": "Data", "extrato": "No extrato",
                                          "calculada": "Calculada", "diferenca": "Diferença"}),
                     hide_index=True, column_config={"Data": st.column_config.DateColumn(format="DD/MM/YYYY")})

    col = st.column_config
    st.subheader(f"Ativos novos ({len(prev['ativos'])})")
    if len(prev["ativos"]):
        st.caption("Confira o tipo e o nome. Fundos ficam com cálculo manual (a cota vem do extrato).")
        ativos_ed = st.data_editor(prev["ativos"], hide_index=True, use_container_width=True, key="imp_ativos",
                                   column_config={
                                       "codigo": col.TextColumn("Código", disabled=True),
                                       "nome": col.TextColumn("Nome"), "emissor": col.TextColumn("Emissor"),
                                       "tipo": col.SelectboxColumn("Tipo", options=dados.TIPOS),
                                       "moeda": col.SelectboxColumn("Moeda", options=dados.MOEDAS),
                                       "calculo": col.SelectboxColumn("Cálculo", options=dados.CALCULOS),
                                       "ticker": col.TextColumn("Ticker Yahoo"), "taxa": None,
                                       "isin": col.TextColumn("ISIN / CNPJ"),
                                   })
    else:
        ativos_ed = prev["ativos"]
        st.caption("Todos os ativos dos arquivos já estão cadastrados.")

    m = prev["movimentacoes"]
    novas = int(m["importar"].sum()) if len(m) else 0
    st.subheader(f"Movimentações ({novas} para importar de {len(m)})")
    movs_ed = m
    if len(m):
        movs_ed = st.data_editor(m, hide_index=True, use_container_width=True, key="imp_movs", height=560,
                                 disabled=["situacao", "data", "ativo", "operacao", "valor", "origem"],
                                 column_config={
                                     "importar": col.CheckboxColumn("Importar"),
                                     "situacao": col.TextColumn("Situação"),
                                     "data": col.DateColumn("Data", format="DD/MM/YYYY"),
                                     "ativo": col.TextColumn("Ativo"), "operacao": col.TextColumn("Operação"),
                                     "quantidade": col.NumberColumn("Quantidade", format="%.5f"),
                                     "preco": col.NumberColumn("Preço por cota", format="%.4f"),
                                     "valor": col.NumberColumn("Valor (US$)", format="%.2f"),
                                     "origem": col.TextColumn("Origem", width="large"),
                                 })

    st.subheader(f"Cotas dos fundos ({len(prev['cotas'])})")
    if len(prev["cotas"]):
        st.dataframe(prev["cotas"], hide_index=True, column_config={
            "data": col.DateColumn("Data", format="DD/MM/YYYY"), "fundo": "Fundo",
            "cota": col.NumberColumn("Cota", format="%.4f"), "origem": "Origem"})

    nada = not len(ativos_ed) and not (len(movs_ed) and movs_ed["importar"].any()) and not len(prev["cotas"])
    if st.button("Confirmar importação", type="primary", disabled=nada):
        ativos, movs, cotas = ler_tudo()
        backup = dados.fazer_backup()
        a2, m2, c2, resumo = ia.aplicar(dict(ativos=ativos_ed, movimentacoes=movs_ed, cotas=prev["cotas"]),
                                        ativos, movs, cotas)
        dados.gravar_ativos(a2)
        dados.gravar_movimentacoes(m2)
        dados.gravar_cotas(c2)
        st.cache_data.clear()
        resumo["backup"] = str(backup)
        st.session_state["importado"] = resumo
        st.session_state.pop("prev", None)
        st.rerun()


# ------------------------------------------------------------------ navegação

with st.sidebar:
    st.markdown("## 📈 Carteira")
    pagina = st.radio("Menu", PAGINAS, label_visibility="collapsed")
    st.divider()
    if st.button("Atualizar preços", use_container_width=True):
        st.cache_data.clear()
        st.rerun()
    st.caption(f"Seus dados ficam só neste computador, em:\n\n`{dados.pasta_dados()}`")

{"Resumo": pagina_resumo, "Ativos": pagina_ativos, "Movimentações": pagina_movimentacoes,
 "Cotas dos fundos": pagina_cotas, "Importar extrato": pagina_importar}[pagina]()

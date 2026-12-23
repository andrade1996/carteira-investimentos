"""Carteira de Investimentos: app Streamlit.

Rode com `streamlit run app.py` (ou pelo iniciar.bat / Carteira.exe).
"""
from __future__ import annotations

from datetime import date

import altair as alt
import pandas as pd
import streamlit as st

from carteira import calculo, dados, mercado, visual
from carteira import importar_avenue as ia

st.set_page_config(page_title="Carteira de Investimentos", page_icon="📈", layout="wide")
st.markdown(visual.CSS, unsafe_allow_html=True)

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

def _brl_curto(v):
    return brl(v).replace("R$ ", "R$\u00a0")


def tela_inicial():
    st.markdown(
        '<div class="passos">'
        '<div class="passo"><div class="n">1</div><b>Baixe os arquivos da corretora</b>'
        '<p>Na Avenue: relatório de IR do último ano, movimentações em CSV e o extrato do mês em PDF.</p></div>'
        '<div class="passo"><div class="n">2</div><b>Importe no app</b>'
        '<p>No menu, abra <b>Importar extrato</b>, envie os arquivos, confira a prévia e confirme.</p></div>'
        '<div class="passo"><div class="n">3</div><b>Acompanhe aqui</b>'
        '<p>O Resumo soma tudo em reais e dólar, com cotações atualizadas sozinhas.</p></div>'
        '</div>', unsafe_allow_html=True)
    st.write("")
    if st.button("Importar meus extratos", type="primary"):
        st.switch_page(PG_IMPORTAR)


def _tabela_posicoes(pos: pd.DataFrame, moeda: str):
    simb = "US$" if moeda == "USD" else "R$"
    rf = pos["calculo"].isin(calculo.RF)
    tab = pd.DataFrame({
        "Ativo": pos["rotulo"],
        "Quantidade": pos["quantidade"].where(~rf),
        "Preço médio": (pos["custo"] / pos["quantidade"]).where(~rf & (pos["quantidade"] > 0)),
        "Preço atual": pos["preco"].where(~rf),
        f"Valor atual ({simb})": pos["valor"],
        "Rentab.": pos["rentab"],  # na moeda do ativo
        "Valor (R$)": pos["valor_brl"],
        "Resultado (R$)": pos["resultado_brl"],
        "% da carteira": pos["pct"] * 100,
    })

    def num(v, casas=2):
        if v is None or pd.isna(v):
            return ""
        return f"{v:,.{casas}f}".replace(",", "X").replace(".", ",").replace("X", ".")

    def cor(v):
        if v is None or pd.isna(v):
            return ""
        return f"color: {visual.GANHO if v >= 0 else visual.PERDA}; font-weight: 600"

    estilo = (tab.style
              .format({"Quantidade": lambda v: num(v, 5), "Preço médio": num, "Preço atual": num,
                       f"Valor atual ({simb})": num,
                       "Valor (R$)": num, "Resultado (R$)": lambda v: ("+" if v >= 0 else "") + num(v) if pd.notna(v) else "",
                       "Rentab.": lambda v: pct(v)})
              .map(cor, subset=["Rentab.", "Resultado (R$)"]))
    st.dataframe(estilo, hide_index=True, width="stretch", column_config={
        "% da carteira": st.column_config.ProgressColumn("% carteira", format="%.0f%%", min_value=0, max_value=100,
                                                         width="small"),
        "Quantidade": st.column_config.Column(width="small"),
    })


def pagina_resumo():
    ativos, movs, cotas = ler_tudo()
    st.title("Resumo")
    if ativos.empty or movs.empty:
        st.markdown('<div class="cab-sub">Bem-vindo! Em três passos sua carteira aparece aqui.</div>',
                    unsafe_allow_html=True)
        tela_inicial()
        return
    f, avisos = carregar_fontes(ativos, movs, cotas)
    hoje = pd.Timestamp.today().normalize()
    pos = calculo.posicoes(ativos, movs, f, hoje)
    if pos.empty:
        st.info("Nenhuma posição em aberto hoje.")
        return
    pos["rotulo"] = [visual.rotulo_ativo(c, n) for c, n in zip(pos["codigo"], pos["nome"])]

    ptax, data_ptax = calculo.asof(f.ptax, hoje)
    sem_reais = pos["valor_brl"].isna().any()
    total = pos["valor_brl"].sum(min_count=1)
    custo = pos["custo_brl"].sum(min_count=1)
    resultado = total - custo
    brasil = pos.loc[pos["moeda"] == "BRL", "valor_brl"].sum()
    exterior_usd = pos.loc[pos["moeda"] == "USD", "valor"].sum()
    total_usd = exterior_usd + (brasil / ptax if ptax else 0.0) if (ptax or brasil == 0) else None
    ev = calculo.evolucao(ativos, movs, f, hoje).dropna()

    datas = [d for d in [data_ptax] + [r["data_preco"] for r in pos.to_dict("records")] if d is not None]
    ref = max(datas) if datas else None
    st.markdown(f'<div class="cab-sub">{hoje:%d/%m/%Y}'
                + (f" · cotações de {pd.Timestamp(ref):%d/%m/%Y}" if ref is not None else "") + "</div>",
                unsafe_allow_html=True)

    # ganho no último mês, sem contar dinheiro novo aplicado
    det_mes, val_mes = "", None
    if len(ev) >= 2 and not sem_reais:
        a, b = ev.iloc[-2], ev.iloc[-1]
        val_mes = (b["patrimonio"] - a["patrimonio"]) - (b["aplicado"] - a["aplicado"])
        base_mes = a["patrimonio"] + max(b["aplicado"] - a["aplicado"], 0)
        det_mes = visual.sinal_html(pct(val_mes / base_mes) if base_mes else "", val_mes) + f" desde {a['data']:%d/%m}"

    cartoes = [
        visual.cartao("Patrimônio total", "—" if sem_reais else brl(total),
                      "" if sem_reais else visual.sinal_html(f"{brl_sinal(resultado)} ({pct(resultado / custo if custo else None)})",
                                                      resultado) + " no total", destaque=True),
        visual.cartao("Em dólar", usd(total_usd) if total_usd is not None else "—",
                      f"Dólar PTAX {brl(ptax)}" if ptax else "Sem cotação do dólar"),
        visual.cartao("Ganho no mês", "—" if val_mes is None else brl_sinal(val_mes), det_mes or "Sem histórico suficiente"),
        visual.cartao("Investido", "—" if sem_reais else brl(custo), f"{len(pos)} ativos em carteira"),
    ]
    st.markdown('<div class="cartoes">' + "".join(cartoes) + "</div>", unsafe_allow_html=True)

    sem_yahoo = []
    for r in pos.to_dict("records"):
        for a in r["avisos"]:
            if a.startswith("Sem cotação do Yahoo"):
                sem_yahoo.append(r["rotulo"])
            else:
                avisos.append(f"{r['rotulo']}: {a}")
        if r["calculo"] == "manual" and r["data_preco"] is not None and (hoje - pd.Timestamp(r["data_preco"])).days > 35:
            avisos.append(f"{r['rotulo']}: a última cota é de {pd.Timestamp(r['data_preco']):%d/%m/%Y}. "
                          "Lance a cota atual em Cotas dos fundos ou importe o extrato do mês.")
    if sem_yahoo:
        avisos.append(f"Sem cotação do Yahoo para {', '.join(sem_yahoo)}: usando o último preço lançado. "
                      "Confira a internet ou o Ticker Yahoo na tela Ativos.")
    rotulos = dict(zip(pos["codigo"], pos["rotulo"])) if "rotulo" in pos else {}
    for d in calculo.divergencias(movs, dados.ler_posicoes()):
        nome = rotulos.get(d["ativo"], d["ativo"])
        n = lambda v: f"{v:,.4f}".replace(",", "X").replace(".", ",").replace("X", ".")
        avisos.append(f"{nome}: o extrato de {d['data']:%d/%m/%Y} mostra {n(d['extrato'])} cotas, mas os lançamentos "
                      f"somam {n(d['calculada'])}. Pode haver compra repetida ou faltando: confira em Movimentações "
                      "ou use \"Recomeçar do zero\" na tela Importar extrato.")
    if sem_reais:
        avisos.append("Sem a cotação do dólar (PTAX), os valores em R$ ficam em branco. Os valores em US$ estão na tabela.")
    if avisos:
        itens = "".join(f"<li>{visual.esc(a)}</li>" for a in dict.fromkeys(avisos))
        st.markdown(f'<div class="avisos">⚠️ <b>Atenção</b><ul>{itens}</ul></div>', unsafe_allow_html=True)

    col1, col2 = st.columns([2, 3], gap="large")
    with col1:
        st.subheader("Onde está o dinheiro")
        por = st.segmented_control("Agrupar por", ["Tipo", "Ativo", "Moeda"], default="Tipo",
                                   label_visibility="collapsed") or "Tipo"
        chave = {"Ativo": "rotulo", "Tipo": "tipo", "Moeda": "regiao"}[por]
        pos["regiao"] = pos["moeda"].map({"USD": "Exterior", "BRL": "Brasil"}).fillna(pos["moeda"])
        if sem_reais:
            st.caption("Disponível quando houver cotação do dólar.")
        else:
            g = pos.groupby(chave, as_index=False).agg(valor_brl=("valor_brl", "sum"), tipo=("tipo", "first"))
            g = g.sort_values("valor_brl", ascending=False)
            g["pct"] = g["valor_brl"] / g["valor_brl"].sum()
            g["rotulo_pct"] = g["pct"].map(lambda v: f"{v:.1%}".replace(".", ","))
            g["valor_fmt"] = g["valor_brl"].map(brl)
            cor_por = "tipo" if por in ("Tipo", "Ativo") else chave
            if cor_por == "tipo":
                dom = [t for t in visual.CORES_TIPO if t in set(g["tipo"])]
                escala = alt.Scale(domain=dom, range=[visual.CORES_TIPO[t] for t in dom])
            else:
                escala = alt.Scale(domain=["Exterior", "Brasil"], range=[visual.MARCA, visual.CORES_TIPO["Ação"]])
            base = alt.Chart(g).encode(
                y=alt.Y(f"{chave}:N", sort=list(g[chave]), title=None,
                        axis=alt.Axis(labelOverlap=False, labelLimit=170, labelFontSize=12, ticks=False, domain=False)),
                x=alt.X("valor_brl:Q", title=None, axis=None, scale=alt.Scale(domainMax=float(g["valor_brl"].max()) * 1.28)),
                tooltip=[alt.Tooltip(f"{chave}:N", title=por), alt.Tooltip("valor_fmt:N", title="Valor"),
                         alt.Tooltip("rotulo_pct:N", title="% da carteira")],
            )
            barras = base.mark_bar(cornerRadiusEnd=4, height=20).encode(
                color=alt.Color(f"{cor_por}:N", scale=escala, legend=None))
            texto = base.mark_text(align="left", dx=6, color=visual.TINTA, fontSize=12).encode(text="rotulo_pct:N")
            st.altair_chart((barras + texto).properties(height=max(110, 36 * len(g))).configure_view(stroke=None),
                            width="stretch")
            if total:
                ext = (total - brasil) / total
                st.markdown(
                    f'<div class="barra-div"><span style="width:{ext:.1%};background:{visual.MARCA}"></span>'
                    f'<span style="width:{1 - ext:.1%};background:{visual.CORES_TIPO["Ação"]}"></span></div>'
                    f'<div class="leg"><span><i style="background:{visual.MARCA}"></i>Exterior {ext:.0%}</span>'
                    f'<span><i style="background:{visual.CORES_TIPO["Ação"]}"></i>Brasil {1 - ext:.0%}</span></div>',
                    unsafe_allow_html=True)
    with col2:
        st.subheader("Evolução do patrimônio")
        if len(ev) > 1:
            ev2 = ev.copy()
            ev2["pat_fmt"] = ev2["patrimonio"].map(brl)
            ev2["apl_fmt"] = ev2["aplicado"].map(brl)
            x = alt.X("data:T", title=None, axis=alt.Axis(format="%m/%y", grid=False, tickCount="month"))
            area = alt.Chart(ev2).mark_area(line={"color": visual.GANHO, "strokeWidth": 2.5}, opacity=0.18,
                                            color=visual.GANHO, interpolate="monotone").encode(
                x=x, y=alt.Y("patrimonio:Q", title=None, axis=alt.Axis(format="~s", gridColor=visual.LINHA, domain=False, tickCount=5,
                                                                        ticks=False, labelExpr="'R$ ' + datum.label")))
            linha = alt.Chart(ev2).mark_line(color="#8A949E", strokeDash=[5, 4], strokeWidth=2,
                                             interpolate="monotone").encode(x=x, y="aplicado:Q")
            pontos = alt.Chart(ev2).mark_circle(size=60, color=visual.GANHO, opacity=0).encode(
                x=x, y="patrimonio:Q",
                tooltip=[alt.Tooltip("data:T", title="Data", format="%d/%m/%Y"),
                         alt.Tooltip("pat_fmt:N", title="Patrimônio"), alt.Tooltip("apl_fmt:N", title="Aplicado")])
            st.altair_chart((area + linha + pontos).properties(height=330).configure_view(stroke=None),
                            width="stretch")
            st.markdown(f'<div class="leg"><span><i style="background:{visual.GANHO}"></i>Patrimônio</span>'
                        f'<span><i style="background:#8A949E"></i>Valor aplicado (tracejado)</span>'
                        f'<span>A distância entre as duas linhas é o ganho acumulado.</span></div>',
                        unsafe_allow_html=True)
        else:
            st.caption("O gráfico aparece a partir do segundo mês de lançamentos.")

    st.subheader("Posições")
    for moeda, titulo in (("USD", "🌎 Exterior"), ("BRL", "🇧🇷 Brasil")):
        parte = pos[pos["moeda"] == moeda]
        if parte.empty:
            continue
        sub_brl = parte["valor_brl"].sum(min_count=1)
        sub_res = parte["resultado_brl"].sum(min_count=1)
        extra = f" · US$ {parte['valor'].sum():,.2f}".replace(",", "X").replace(".", ",").replace("X", ".") if moeda == "USD" else ""
        st.markdown(f'<div class="secao"><h3>{titulo}</h3><div class="tot">{_brl_curto(sub_brl)}{extra} · '
                    f'resultado {visual.sinal_html(brl_sinal(sub_res), sub_res)}</div></div>', unsafe_allow_html=True)
        _tabela_posicoes(parte, moeda)


def pagina_ativos():
    st.title("Ativos")
    st.caption("Cada investimento é uma linha. Para incluir, use a linha vazia no fim da tabela; para apagar, "
               "marque a caixinha à esquerda e aperte Delete. No fim, clique em **Salvar**.")
    ativos = dados.ler_ativos()
    col = st.column_config
    ed = st.data_editor(
        ativos, num_rows="dynamic", hide_index=True, width="stretch", key="ed_ativos", height=560,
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
        vis, num_rows="dynamic", hide_index=True, width="stretch", key="ed_movs", height=560,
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
        vis, num_rows="dynamic", hide_index=True, width="stretch", key="ed_cotas", height=560,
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


def _recomecar():
    ativos, movs, _ = ler_tudo()
    if ativos.empty and movs.empty:
        return
    st.divider()
    with st.expander("Algo ficou errado? Recomeçar do zero"):
        st.markdown("Apaga **todos** os ativos, movimentações e cotas para você importar os arquivos de novo. "
                    "Antes de apagar, o app guarda uma cópia de segurança na pasta `dados\\backup`.\n\n"
                    "Depois, envie **todos os arquivos juntos** de uma vez.")
        certeza = st.checkbox("Sim, quero apagar tudo e importar de novo")
        if st.button("Apagar tudo", type="primary", disabled=not certeza):
            destino = dados.apagar_tudo()
            st.cache_data.clear()
            st.session_state.pop("importado", None)
            st.success(f"Dados apagados. A cópia ficou em `{destino}`. Agora envie os arquivos acima.")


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
        st.session_state["prev"] = ia.preparar(lote, ativos, movs, cotas, dados.ler_posicoes())
        st.session_state.pop("importado", None)

    if "importado" in st.session_state:
        r = st.session_state["importado"]
        st.success(f"Importação concluída: {r['ativos']} ativo(s), {r['movimentacoes']} movimentação(ões) e "
                   f"{r['cotas']} cota(s). Cópia de segurança dos dados anteriores em `{r['backup']}`.")
    prev = st.session_state.get("prev")
    if not prev:
        _recomecar()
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
        ativos_ed = st.data_editor(prev["ativos"], hide_index=True, width="stretch", key="imp_ativos",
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
        movs_ed = st.data_editor(m, hide_index=True, width="stretch", key="imp_movs", height=560,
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
        a2, m2, c2, resumo = ia.aplicar(dict(ativos=ativos_ed, movimentacoes=movs_ed, cotas=prev["cotas"],
                                             renomear=prev.get("renomear")), ativos, movs, cotas)
        dados.gravar_ativos(a2)
        dados.gravar_movimentacoes(m2)
        dados.gravar_cotas(c2)
        dados.gravar_posicoes(ia.juntar_posicoes(prev, dados.ler_posicoes()))
        st.cache_data.clear()
        resumo["backup"] = str(backup)
        st.session_state["importado"] = resumo
        st.session_state.pop("prev", None)
        st.rerun()


# ------------------------------------------------------------------ navegação

PG_RESUMO = st.Page(pagina_resumo, title="Resumo", icon=":material/space_dashboard:", url_path="resumo", default=True)
PG_IMPORTAR = st.Page(pagina_importar, title="Importar extrato", icon=":material/upload_file:", url_path="importar")
navegacao = st.navigation({
    "": [PG_RESUMO, PG_IMPORTAR],
    "Cadastros": [
        st.Page(pagina_ativos, title="Ativos", icon=":material/category:", url_path="ativos"),
        st.Page(pagina_movimentacoes, title="Movimentações", icon=":material/swap_horiz:", url_path="movimentacoes"),
        st.Page(pagina_cotas, title="Cotas dos fundos", icon=":material/show_chart:", url_path="cotas"),
    ],
})

with st.sidebar:
    st.markdown('<div class="marca"><div class="logo">C</div><div><b>Carteira</b>'
                '<small>Investimentos no Brasil e no exterior</small></div></div>', unsafe_allow_html=True)
    if st.button("Atualizar preços", icon=":material/refresh:", width="stretch"):
        st.cache_data.clear()
        st.rerun()
    st.caption(f"🔒 Seus dados ficam só neste computador, em `{dados.pasta_dados()}`")

navegacao.run()

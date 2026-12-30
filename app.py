from datetime import datetime, timedelta
import re
import pandas as pd
import requests
import streamlit as st

st.set_page_config(
    page_title="LicitationRadar — Compras.gov.br",
    page_icon="📱",
    layout="wide"
)

SUPABASE_URL = st.secrets.get("SUPABASE_URL", "").rstrip("/")
SUPABASE_KEY = st.secrets.get("SUPABASE_KEY", "")

# --- REGRAS DE FILTRO DE NICHO E BLOQUEIO (VENDA vs SERVIÇO/LOCAÇÃO) ---
TERMOS_EXCLUIR = [
    r"\bprestacao de servico", r"\bprestação de serviço",
    r"\bservicos de\b", r"\bserviços de\b",
    r"\bservico de\b", r"\bserviço de\b",
    r"\blocacao\b", r"\blocação\b",
    r"\baluguel\b", r"\barrendamento\b",
    r"\boutsourcing\b", r"\bcomodato\b",
    r"\bmanutencao preventiva\b", r"\bmanutenção preventiva\b",
    r"\bmanutencao corretiva\b", r"\bmanutenção corretiva\b",
    r"\bmanutencao de\b", r"\bmanutenção de\b",
    r"\bassistencia tecnica\b", r"\bassistência técnica\b",
    r"\bsuporte tecnico\b", r"\bsuporte técnico\b",
    r"\bconsultoria\b", r"\bassessoria\b",
    r"\bhospedagem\b", r"\blink de internet\b", r"\bprovimento de internet\b",
    r"\blicenciamento de software\b", r"\bassinatura de software\b", r"\bsaas\b",
    r"\btreinamento\b", r"\bcapacitacao\b", r"\bcapacitação\b",
    r"\bobra\b", r"\breforma\b", r"\bconstrucao\b", r"\bconstrução\b",
    r"\blimpeza\b", r"\bvigilancia\b", r"\bvigilância\b",
    r"\btransporte\b", r"\bfrete\b", r"\bcatering\b", r"\bbuffet\b",
]

NICHOS_KEYWORDS = {
    "Informática em geral": [
        "informatica", "informática", "computador", "desktop", "notebook", "laptop",
        "workstation", "servidor", "monitor", "teclado", "mouse", "impressora",
        "multifuncional", "scanner", "nobreak", "no-break", "estabilizador",
        "placa-mae", "placa mãe", "placa mae", "memoria ram", "memória ram",
        "ssd", "disco rigido", "disco rígido", "hd externo", "processador",
        "placa de video", "placa de vídeo", "gpu", "pendrive", "pen drive",
        "cartao de memoria", "cartão de memória", "microsd", "sdhc", "sdxc",
        "toner", "cartucho", "periferico", "periférico", "suprimento",
        "processamento de dados", "tecnologia da informacao", "tecnologia da informação",
        "equipamento de ti", "equipamentos de ti", "hardware", "all in one",
        "chromebook", "tablet", "cabo hdmi", "cabo usb", "cabo vga", "adaptador",
        "fonte atx", "gabinete", "estacao de trabalho", "estação de trabalho",
    ],
    "Network / Redes": [
        "network", "rede de computadores", "redes", "roteador", "router", "switch",
        "access point", "ponto de acesso", "wi-fi", "wifi", "wireless",
        "fibra optica", "fibra óptica", "patch panel", "patch cord",
        "cabo de rede", "cabo utp", "utp", "cat6", "cat5e", "cat6a", "rj45", "rj-45",
        "rack", "dio", "transceiver", "sfp", "conversor de midia", "conversor de mídia",
        "modem", "firewall", "antena", "telecomunicacoes", "telecomunicações",
        "conectividade", "poe", "ethernet", "lan", "cabeamento estruturado",
        "alicate de crimpar", "testador de cabo", "conector", "keystones",
    ],
    "Câmeras / Vídeo / CFTV": [
        "camera", "câmera", "filmadora", "webcam", "cftv", "dvr", "nvr",
        "lente", "tripe", "tripé", "gimbal", "estabilizador de camera",
        "videomonitoramento", "video monitoramento", "monitoramento eletronico",
        "monitoramento eletrônico", "fotografica", "fotográfica", "dslr", "mirrorless",
        "cartao sd", "cartão sd", "iluminador", "led de estudio", "microfone",
        "gravador de video", "captura de video", "captura de vídeo", "sony", "canon", "nikon",
    ],
    "Drones": [
        "drone", "drones", "vant", "rpa", "aeronave remotamente pilotada",
        "quadricoptero", "quadricóptero", "dji", "helice drone", "hélice drone",
        "bateria drone", "controle remoto drone",
    ],
}

def supabase_headers():
    return {
        "apikey": SUPABASE_KEY,
        "Authorization": f"Bearer {SUPABASE_KEY}",
        "Content-Type": "application/json",
        "Prefer": "resolution=merge-duplicates"
    }

def obter_fila_supabase():
    if not SUPABASE_URL or not SUPABASE_KEY:
        return {}
    try:
        r = requests.get(
            f"{SUPABASE_URL}/rest/v1/fila_editais?select=chave_proc,status_download",
            headers=supabase_headers(),
            timeout=10
        )
        if r.status_code == 200:
            return {row["chave_proc"]: row["status_download"] for row in r.json()}
    except Exception:
        pass
    return {}

def enviar_para_fila(row):
    if not SUPABASE_URL or not SUPABASE_KEY:
        return False, "SUPABASE_URL ou SUPABASE_KEY não configurados nos Secrets."
    chave_proc = f"{row['CNPJ']}_{row['Ano']}_{row['Sequencial']}"
    payload = {
        "chave_proc": chave_proc,
        "cnpj": str(row["CNPJ"]),
        "ano": str(row["Ano"]),
        "sequencial": str(row["Sequencial"]),
        "uasg": str(row["UASG"]),
        "orgao": str(row["Órgão"]),
        "modalidade": str(row["Modalidade"]),
        "numero_ano": str(row["Nº/Ano"]),
        "data_hora_sessao": str(row["Sessao"] or row["Abertura"] or ""),
        "objeto": str(row["Objeto"])[:1000],
        "status_download": "PENDENTE"
    }
    try:
        r = requests.post(
            f"{SUPABASE_URL}/rest/v1/fila_editais",
            json=payload,
            headers=supabase_headers(),
            timeout=15
        )
        if r.status_code in (200, 201):
            return True, ""
        return False, f"HTTP {r.status_code}: {r.text}"
    except Exception as e:
        return False, f"{type(e).__name__}: {str(e)}"

def remover_da_fila(chave_proc):
    r = requests.delete(
        f"{SUPABASE_URL}/rest/v1/fila_editais?chave_proc=eq.{chave_proc}",
        headers=supabase_headers(),
        timeout=15
    )
    return r.status_code in (200, 204)

def eh_servico_ou_locacao(objeto_txt):
    obj = (objeto_txt or "").lower()
    return any(re.search(pad, obj) for pad in TERMOS_EXCLUIR)

def identificar_nichos(objeto_txt, nichos_ativos):
    obj = (objeto_txt or "").lower()
    encontrados = []
    for nicho in nichos_ativos:
        kws = NICHOS_KEYWORDS.get(nicho, [])
        if any(k in obj for k in kws):
            encontrados.append(nicho)
    return encontrados

st.markdown("""
<style>
.block-container { padding-top: 3.5rem; padding-left: 1.2rem; padding-right: 1.2rem; max-width: 100%; }
.app-card { background-color: #ffffff; color: #1f2937; border: 1px solid #e5e7eb; border-left: 5px solid #1351B4; border-radius: 10px; padding: 14px 16px; margin-bottom: 6px; box-shadow: 0 1px 3px rgba(0,0,0,0.08); }
.app-top { display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px; flex-wrap: wrap; gap: 6px; }
.app-mod { font-size: 0.98rem; font-weight: 700; color: #1351B4; }
.app-badge-aberta { background-color: #dcfce7; color: #166534; padding: 3px 10px; border-radius: 12px; font-size: 0.75rem; font-weight: 700; }
.app-badge-futura { background-color: #dbeafe; color: #1e40af; padding: 3px 10px; border-radius: 12px; font-size: 0.75rem; font-weight: 700; }
.app-badge-srp { background-color: #fef3c7; color: #92400e; padding: 2px 8px; border-radius: 12px; font-size: 0.72rem; font-weight: 700; margin-left: 6px; }
.app-badge-nicho { background-color: #ede9fe; color: #5b21b6; padding: 2px 8px; border-radius: 12px; font-size: 0.72rem; font-weight: 700; margin-left: 6px; }
.app-orgao { font-size: 0.94rem; font-weight: 700; color: #111827; margin-bottom: 2px; }
.app-uasg { font-size: 0.82rem; color: #4b5563; margin-bottom: 8px; }
.app-objeto { font-size: 0.88rem; color: #1f2937; line-height: 1.4; margin-bottom: 10px; border-top: 1px solid #f3f4f6; padding-top: 8px; }
.app-footer { display: flex; flex-wrap: wrap; gap: 14px; justify-content: space-between; font-size: 0.82rem; color: #1f2937; background-color: #f8fafc; padding: 8px 10px; border-radius: 6px; }
.disputa-destaque { color: #1351B4; font-weight: 700; }
</style>
""", unsafe_allow_html=True)

st.subheader("📱 LicitationRadar — Compras.gov.br")

if not SUPABASE_URL or not SUPABASE_KEY:
    st.warning("Configure SUPABASE_URL e SUPABASE_KEY nos Secrets do Streamlit Cloud para ativar a sincronização com o notebook.")

st.sidebar.header("Filtros de Busca")
UFS_BRASIL = ["TODAS (Brasil)", "AC", "AL", "AM", "AP", "BA", "CE", "DF", "ES", "GO", "MA", "MG", "MS", "MT", "PA", "PB", "PE", "PI", "PR", "RJ", "RN", "RO", "RR", "RS", "SC", "SE", "SP", "TO"]
ufs_selecionadas = st.sidebar.multiselect("UF:", options=UFS_BRASIL, default=["RJ"])

MODALIDADES_MAP = {
    "Pregão Eletrônico": 6,
    "Dispensa Eletrônica": 8,
    "Concorrência Eletrônica": 4,
    "Inexigibilidade": 9,
}
modalidades_nomes = st.sidebar.multiselect(
    "Modalidade:",
    options=list(MODALIDADES_MAP.keys()),
    default=["Pregão Eletrônico", "Dispensa Eletrônica"]
)

st.sidebar.markdown("---")
st.sidebar.subheader("Filtro Comercial e Nicho")
somente_venda = st.sidebar.checkbox("🛒 Somente Venda / Aquisição (exclui Serviços e Locação)", value=True)
nichos_selecionados = st.sidebar.multiselect(
    "Nichos de interesse:",
    options=list(NICHOS_KEYWORDS.keys()),
    default=list(NICHOS_KEYWORDS.keys())
)
aplicar_nicho = st.sidebar.checkbox("Filtrar apenas oportunidades do meu nicho", value=True)

st.sidebar.markdown("---")
somente_comprasnet = st.sidebar.checkbox("Apenas Compras.gov.br / Comprasnet", value=True)
excluir_srp = st.sidebar.checkbox("🚫 Excluir Registro de Preços (SRP)", value=False)
dias_futuros = st.sidebar.slider("Disputas abertas nos próximos (dias):", min_value=7, max_value=90, value=45)
max_paginas = st.sidebar.number_input("Máximo de páginas por consulta:", min_value=1, max_value=60, value=25)
buscar_btn = st.sidebar.button("Atualizar Oportunidades", type="primary", use_container_width=True)

def eh_compras_gov(item):
    usuario_origem = (item.get("usuarioNome") or "").lower()
    link_origem = (item.get("linkSistemaOrigem") or "").lower()
    termos_ok = (
        "compras.gov.br",
        "comprasnet",
        "cnetmobile",
        "gov.br/compras",
        "siasg",
        "seges",
        "secretaria de gestão",
        "secretaria de gestao",
        "ministério da gestão",
        "ministerio da gestao",
    )
    return any(t in usuario_origem or t in link_origem for t in termos_ok)

def processar_lista_itens(itens, hoje, resultados, filtrar_comprasnet=True):
    for item in itens:
        if filtrar_comprasnet and not eh_compras_gov(item):
            continue
        abertura_str = item.get("dataAberturaProposta") or item.get("dataPublicacaoPncp") or ""
        encerramento_str = item.get("dataEncerramentoProposta") or ""
        status_app = "Recebendo Propostas"
        dt_sessao_sort = datetime.max
        try:
            dt_ab = datetime.fromisoformat(abertura_str[:19]) if abertura_str else None
            dt_enc = datetime.fromisoformat(encerramento_str[:19]) if encerramento_str else None
            if dt_enc:
                dt_sessao_sort = dt_enc
            if dt_enc and dt_enc < hoje:
                status_app = "Encerrada"
            elif dt_ab and dt_ab > hoje:
                status_app = "Aguardando Abertura"
        except Exception:
            pass
        if status_app == "Encerrada":
            continue
        objeto_txt = item.get("objetoCompra") or ""
        obj_lower = objeto_txt.lower()
        eh_srp = bool(item.get("srp")) or ("registro de preços" in obj_lower) or ("registro de precos" in obj_lower)
        orgao = item.get("orgaoEntidade", {})
        unidade = item.get("unidadeOrgao", {})
        cnpj = orgao.get("cnpj", "")
        ano = item.get("anoCompra", "")
        seq = item.get("sequencialCompra", "")
        resultados.append({
            "Status": status_app,
            "SRP": eh_srp,
            "UF": unidade.get("ufSigla", ""),
            "Município": unidade.get("municipioNome", ""),
            "Órgão": orgao.get("razaoSocial", ""),
            "Unidade": unidade.get("nomeUnidade", ""),
            "UASG": str(unidade.get("codigoUnidade", "")),
            "CNPJ": str(cnpj),
            "Ano": str(ano),
            "Sequencial": str(seq),
            "Modalidade": item.get("modalidadeNome", ""),
            "Nº/Ano": f"{item.get('numeroCompra', '')}/{ano}",
            "Objeto": objeto_txt,
            "Valor Estimado": float(item.get("valorTotalEstimado") or 0.0),
            "Abertura": abertura_str,
            "Sessao": encerramento_str,
            "SortDisputa": dt_sessao_sort,
            "Link PNCP": f"https://pncp.gov.br/app/editais/{cnpj}/{ano}/{seq}",
        })

def carregar_oportunidades(ufs, codigos_modalidade, dias_a_frente, limite_paginas, filtrar_comprasnet):
    hoje = datetime.now()
    url_base = "https://pncp.gov.br/api/consulta/v1/contratacoes/proposta"
    data_fim = (hoje + timedelta(days=dias_a_frente)).strftime("%Y%m%d")
    headers = {
        "Accept": "application/json",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    }
    resultados = []
    erros = []
    total_bruto = 0
    lista_ufs = [None] if ("TODAS (Brasil)" in ufs or not ufs) else ufs

    for uf in lista_ufs:
        for mod in codigos_modalidade:
            pagina = 1
            while pagina <= limite_paginas:
                params = {
                    "dataFinal": data_fim,
                    "codigoModalidadeContratacao": mod,
                    "pagina": pagina,
                    "tamanhoPagina": 50
                }
                if uf:
                    params["uf"] = uf
                try:
                    resp = requests.get(url_base, params=params, headers=headers, timeout=25)
                    if resp.status_code == 204:
                        break
                    if resp.status_code != 200:
                        erros.append(f"UF={uf or 'BR'} mod={mod} pag={pagina} -> HTTP {resp.status_code}")
                        break
                    dados = resp.json()
                    lote = dados.get("data", [])
                    if not lote:
                        break
                    total_bruto += len(lote)
                    processar_lista_itens(lote, hoje, resultados, filtrar_comprasnet=filtrar_comprasnet)
                    total_pages = int(dados.get("totalPages") or 1)
                    if pagina >= total_pages:
                        break
                    pagina += 1
                except Exception as e:
                    erros.append(f"UF={uf or 'BR'} mod={mod} pag={pagina} -> {type(e).__name__}: {str(e)[:80]}")
                    break

    df = pd.DataFrame(resultados)
    if not df.empty:
        df.drop_duplicates(subset=["UASG", "Nº/Ano", "Modalidade"], inplace=True)
        df.sort_values(by="SortDisputa", ascending=True, inplace=True)
    return df, erros, total_bruto

@st.cache_data(ttl=600, show_spinner=False)
def carregar_itens(cnpj, ano, sequencial):
    url = f"https://pncp.gov.br/api/pncp/v1/orgaos/{cnpj}/compras/{ano}/{sequencial}/itens"
    lista = []
    pagina = 1
    while pagina <= 10:
        try:
            resp = requests.get(url, params={"pagina": pagina, "tamanhoPagina": 50}, headers={"Accept": "application/json"}, timeout=15)
            if resp.status_code != 200:
                break
            dados = resp.json()
            if not dados:
                break
            for it in dados:
                qtd = it.get("quantidade") or 0
                v_unit = float(it.get("valorUnitarioEstimado") or 0.0)
                v_tot = float(it.get("valorTotal") or (qtd * v_unit))
                lista.append({
                    "Item": it.get("numeroItem"),
                    "Descrição": it.get("descricao") or "",
                    "Qtd": qtd,
                    "Unid.": it.get("unidadeMedida") or "",
                    "Valor Unit. Est. (R$)": v_unit,
                    "Valor Total Est. (R$)": v_tot
                })
            if len(dados) < 50:
                break
            pagina += 1
        except Exception:
            break
    return pd.DataFrame(lista)

def fmt_data(iso_str):
    if not iso_str:
        return "Conforme Edital"
    try:
        return datetime.fromisoformat(iso_str[:19]).strftime("%d/%m/%Y %H:%M")
    except Exception:
        return iso_str

def fmt_moeda(val):
    if not val or val <= 0:
        return "Sigiloso / Não informado"
    return f"R$ {val:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")

if buscar_btn:
    if not modalidades_nomes:
        st.warning("Selecione ao menos uma modalidade.")
    else:
        codigos = [MODALIDADES_MAP[m] for m in modalidades_nomes]
        with st.spinner("Buscando propostas abertas no Compras.gov.br / PNCP..."):
            df_res, erros_res, bruto_res = carregar_oportunidades(
                ufs_selecionadas, codigos, dias_futuros, max_paginas, somente_comprasnet
            )
            st.session_state["oportunidades_app"] = df_res
            st.session_state["diag_erros"] = erros_res
            st.session_state["diag_bruto"] = bruto_res

if "diag_erros" in st.session_state and st.session_state["diag_erros"]:
    st.warning("Diagnóstico PNCP: " + " | ".join(st.session_state["diag_erros"][:5]))
if "diag_bruto" in st.session_state:
    st.caption(f"Diagnóstico: {st.session_state['diag_bruto']} registro(s) bruto(s) retornado(s) pelo PNCP.")

if "oportunidades_app" in st.session_state:
    df = st.session_state["oportunidades_app"]
    fila_atual = obter_fila_supabase()
    if df.empty:
        st.info("Nenhuma oportunidade ativa encontrada.")
    else:
        col_f1, col_f2 = st.columns([3, 1])
        with col_f1:
            palavra = st.text_input("Refinar por palavra-chave extra:", placeholder="Ex: lenovo, nobreak, switch, dji...")
        with col_f2:
            municipios = sorted(df["Município"].dropna().unique().tolist())
            mun_sel = st.multiselect("Município:", options=municipios)

        df_view = df.copy()
        if excluir_srp:
            df_view = df_view[~df_view["SRP"]]
        if somente_venda:
            df_view = df_view[~df_view["Objeto"].apply(eh_servico_ou_locacao)]
        if aplicar_nicho and nichos_selecionados:
            df_view["Nichos"] = df_view["Objeto"].apply(lambda x: identificar_nichos(x, nichos_selecionados))
            df_view = df_view[df_view["Nichos"].apply(len) > 0]
        else:
            df_view["Nichos"] = df_view["Objeto"].apply(lambda x: identificar_nichos(x, list(NICHOS_KEYWORDS.keys())))
        if palavra.strip():
            termos = [t.strip().lower() for t in palavra.split(",") if t.strip()]
            padrao = "|".join(re.escape(t) for t in termos)
            df_view = df_view[
                df_view["Objeto"].str.lower().str.contains(padrao, na=False)
                | df_view["Órgão"].str.lower().str.contains(padrao, na=False)
            ]
        if mun_sel:
            df_view = df_view[df_view["Município"].isin(mun_sel)]

        st.caption(f"{len(df_view)} oportunidade(s) filtrada(s) — ordenadas por Início da Disputa (Data + Hora)")
        por_pag = 15
        total_pags = max(1, (len(df_view) - 1) // por_pag + 1)
        pag = st.number_input(f"Página (1 a {total_pags}):", min_value=1, max_value=total_pags, value=1) if len(df_view) > por_pag else 1
        fatia = df_view.iloc[(pag - 1) * por_pag : pag * por_pag]

        for idx, row in fatia.iterrows():
            badge_cls = "app-badge-futura" if row["Status"] == "Aguardando Abertura" else "app-badge-aberta"
            tag_srp = '<span class="app-badge-srp">SRP</span>' if row["SRP"] else ""
            tags_nicho = "".join(f'<span class="app-badge-nicho">{n}</span>' for n in (row["Nichos"] or []))
            chave_proc = f"{row['CNPJ']}_{row['Ano']}_{row['Sequencial']}"
            status_fila = fila_atual.get(chave_proc)

            st.markdown(f"""
            <div class="app-card">
                <div class="app-top">
                    <span class="app-mod">{row['Modalidade']} Nº {row['Nº/Ano']} {tag_srp} {tags_nicho}</span>
                    <span class="{badge_cls}">{row['Status']}</span>
                </div>
                <div class="app-orgao">{row['Órgão']}</div>
                <div class="app-uasg">UASG {row['UASG']} • {row['Unidade']} • {row['Município']}/{row['UF']}</div>
                <div class="app-objeto">{row['Objeto']}</div>
                <div class="app-footer">
                    <span class="disputa-destaque">⏰ Disputa: {fmt_data(row['Sessao'])}</span>
                    <span><b>Propostas:</b> {fmt_data(row['Abertura'])}</span>
                    <span><b>Valor:</b> {fmt_moeda(row['Valor Estimado'])}</span>
                </div>
            </div>
            """, unsafe_allow_html=True)

            c1, c2 = st.columns([2, 1])
            with c1:
                if status_fila == "BAIXADO":
                    st.success("✅ Já baixado e organizado no notebook.")
                elif status_fila == "PENDENTE":
                    if st.button("🟡 Na fila do notebook (Toque para remover)", key=f"rem_{chave_proc}"):
                        remover_da_fila(chave_proc)
                        st.rerun()
                else:
                    if st.button("📥 Marcar para baixar no notebook", key=f"add_{chave_proc}"):
                        ok, erro_msg = enviar_para_fila(row)
                        if ok:
                            st.toast("Enviado para a fila do notebook!")
                            st.rerun()
                        else:
                            st.error(f"Erro ao enviar para o Supabase: {erro_msg}")
            with c2:
                st.markdown(f"<div style='text-align:right; padding-top:8px;'><a href='{row['Link PNCP']}' target='_blank'>🔗 Abrir no PNCP</a></div>", unsafe_allow_html=True)

            with st.expander(f"Itens da Compra ({row['Modalidade']} {row['Nº/Ano']})"):
                df_itens = carregar_itens(row["CNPJ"], row["Ano"], row["Sequencial"])
                if df_itens.empty:
                    st.caption("Itens indisponíveis na consulta rápida.")
                else:
                    st.dataframe(
                        df_itens,
                        use_container_width=True,
                        hide_index=True,
                        column_config={
                            "Valor Unit. Est. (R$)": st.column_config.NumberColumn(format="R$ %.2f"),
                            "Valor Total Est. (R$)": st.column_config.NumberColumn(format="R$ %.2f")
                        }
                    )
else:
    st.info("Selecione a UF e clique em **Atualizar Oportunidades** na barra lateral.")

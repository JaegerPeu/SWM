import streamlit as st
import gspread
from google.oauth2.service_account import Credentials
from datetime import datetime
from zoneinfo import ZoneInfo

TZ = ZoneInfo("America/Sao_Paulo")
FILTRO_OFF_ATIVO = True   # marcador: o app mostra no cabeçalho se este sheets.py (com o filtro de clientes offshore) é o que está publicado

SCOPES = [
    "https://spreadsheets.google.com/feeds",
    "https://www.googleapis.com/auth/drive",
]

@st.cache_resource
def get_gc():
    creds = Credentials.from_service_account_info(
        st.secrets["gcp_service_account"], scopes=SCOPES
    )
    return gspread.authorize(creds)

@st.cache_resource(ttl=300)
def get_ss():
    return get_gc().open_by_key(st.secrets["SHEET_ID"])

def login_banker(usuario, senha):
    try:
        rows = get_ss().worksheet("Bankers").get_all_records()
        for r in rows:
            if (str(r["login"]).strip().lower() == usuario.lower() and
                str(r["senha"]).strip() == senha):
                return {
                    "ok": True,
                    "id": str(r["id"]),
                    "nome": str(r["nome"]),
                    "email": str(r.get("email", "")).strip(),
                }
        return {"ok": False, "erro": "Usuário ou senha inválidos."}
    except Exception as e:
        return {"ok": False, "erro": f"Erro ao acessar base: {e}"}

def _id_time_gestora(times_rows):
    """Acha o id do time 'Gestora' (comparação case-insensitive — o nome já
    mudou de 'Gestora' pra 'GESTORA' uma vez direto na planilha, sem aviso)."""
    return next(
        (str(t["id"]) for t in times_rows if str(t["nome"]).strip().upper() == "GESTORA"),
        None,
    )

@st.cache_data(ttl=15)
def get_clientes(banker_id):
    # Migrado (04/09/2026) de Clientes.banker_id (1 linha por cliente x banker,
    # 1175 linhas com repetição) para o modelo Times/TimeBankers/ClienteTimes —
    # Clientes agora tem 1 linha por cliente (170), acesso é banker -> times
    # dele -> clientes desses times. Ver ESTRUTURA_BOLETADOR_TED.md.
    #
    # Gestora (time_id=1) é acesso UNIVERSAL e implícito (decidido 04/09,
    # correção no mesmo dia): não fica gravada em ClienteTimes pra cada
    # cliente — isso geraria 1 linha por cliente de novo (a mesma repetição
    # que a migração queria eliminar) e dependeria de lembrar de atualizar
    # toda vez que um cliente entra/sai. Time da Gestora enxerga tudo sempre.
    banker_id = str(banker_id).strip()
    times_rows = get_ss().worksheet("Times").get_all_records()
    gestora_id = _id_time_gestora(times_rows)
    times_do_banker = {
        str(r["time_id"]) for r in get_ss().worksheet("TimeBankers").get_all_records()
        if str(r["banker_id"]).strip() == banker_id
    }
    rows = get_ss().worksheet("Clientes").get_all_records()
    # Clientes offshore (tipo = OFF, usados só pelo Boletador de Wire) não entram na TED. Coluna ausente/vazia = onshore.
    rows = [r for r in rows if str(r.get("tipo", "")).strip().upper() != "OFF"]

    if gestora_id and gestora_id in times_do_banker:
        clientes = [
            {"id": str(r["id"]), "nome": str(r["nome"]), "conta_btg": str(r["conta_btg"])}
            for r in rows
        ]
        return sorted(clientes, key=lambda x: x["nome"])

    if not times_do_banker:
        return []
    clientes_ids = {
        str(r["cliente_id"]) for r in get_ss().worksheet("ClienteTimes").get_all_records()
        if str(r["time_id"]) in times_do_banker
    }
    clientes = [
        {"id": str(r["id"]), "nome": str(r["nome"]), "conta_btg": str(r["conta_btg"])}
        for r in rows if str(r["id"]) in clientes_ids
    ]
    return sorted(clientes, key=lambda x: x["nome"])

@st.cache_data(ttl=15)
def get_contas(cliente_id):
    rows = get_ss().worksheet("ContasTED").get_all_records()
    return [
        {
            "id":               str(r["id"]),
            "banco_codigo":     str(r["banco_codigo"]),
            "banco_nome":       str(r["banco_nome"]),
            "agencia":          str(r["agencia"]),
            "conta":            str(r["conta"]),
            "digito":           str(r["digito"]),
            "tipo":             str(r["tipo"]),
            "titular":          str(r["titular"]),
            "cpf_cnpj_titular": str(r["cpf_cnpj_titular"]),
        }
        for r in rows
        if str(r["cliente_id"]).strip() == str(cliente_id).strip()
    ]

def _digitos(v):
    """Só os dígitos, sem zeros à esquerda (a planilha às vezes perde o zero inicial)."""
    return "".join(ch for ch in str(v or "") if ch.isdigit()).lstrip("0")

@st.cache_data(ttl=300)
def _ler_assinantes():
    # get_all_values (e não get_all_records) para conta e CPF continuarem texto.
    valores = get_ss().worksheet("Assinantes").get_all_values()
    return [dict(zip(valores[0], linha)) for linha in valores[1:] if any(linha)]

def get_assinantes(conta_btg):
    """Pessoas cadastradas na conta (aba Assinantes). Aba fora do ar não derruba a TED:
    devolve vazio e o app pede os dados do assinante à mão."""
    try:
        return [r for r in _ler_assinantes() if _digitos(r["conta_btg"]) == _digitos(conta_btg)]
    except Exception:
        return []

def destino_terceiro(conta_btg, titular, cpf_cnpj):
    """True = terceiro, False = mesma titularidade, None = não dá para saber (o app pergunta)."""
    if "mesma titularidade" in str(titular).lower():
        return False
    proprios = {_digitos(r["cpf_cnpj"]) for r in get_assinantes(conta_btg)
                if r["papel"] in ("Titular", "Cotitular", "Empresa")} - {""}
    doc = _digitos(cpf_cnpj)
    if not proprios or not doc:
        return None
    return doc not in proprios

# Colunas novas de Solicitacoes (29/12/2026), de V em diante, nesta ordem.
# Nas TEDs com PIX, banco/agência/conta (E a L) guardam a conta BANKING, que é a que a
# operação usa; o destino final do PIX fica só nas colunas final_*.
COLUNAS_NOVAS = ["forma_final", "final_banco", "final_agencia", "final_conta", "final_titular", "final_cpf_cnpj"]

def _garantir_colunas(ws):
    """Cria os cabeçalhos que faltam. Se a coluna V já tiver outro nome, para antes de gravar."""
    cab = ws.row_values(1)
    if cab[21:27] == COLUNAS_NOVAS:
        return
    if len(cab) != 21:
        raise RuntimeError("As colunas de Solicitacoes mudaram. Avise o time de Middle; nada foi gravado.")
    if ws.col_count < 27:
        ws.add_cols(27 - ws.col_count)
    ws.update([COLUNAS_NOVAS], "V1:AA1", raw=True)

def e_banking(c):
    """Conta Banking = BTG (208), agência 0020 (definido pelo usuário em 29/12/2026)."""
    return _digitos(c["banco_codigo"]) == "208" and _digitos(c["agencia"]) == "20"

def get_contas_banking(cliente_id, conta_btg):
    """Contas Banking do cliente. Conta de terceiro fica fora; sem dado para comparar,
    entra com terceiro=None e a tela pede para conferir o titular."""
    out = []
    for c in get_contas(cliente_id):
        if e_banking(c):
            t = destino_terceiro(conta_btg, c["titular"], c["cpf_cnpj_titular"])
            if t is not True:
                out.append({**c, "terceiro": t})
    return out

def registrar_solicitacao(dados):
    ws = get_ss().worksheet("Solicitacoes")
    _garantir_colunas(ws)
    rows = ws.get_all_records()
    novo_id = max((int(r["id"]) for r in rows if str(r.get("id", "")).isdigit()), default=0) + 1
    ws.append_row([
        datetime.now(TZ).strftime("%d/%m/%Y %H:%M:%S"),
        dados["banker_nome"],
        dados["cliente_nome"],
        dados["conta_btg_origem"],
        dados["banco_codigo"],
        dados["banco_nome"],
        dados["agencia"],
        dados["conta_destino"],
        dados["digito"],
        dados["tipo"],
        dados["titular"],
        dados["cpf_cnpj_titular"],
        float(dados["valor"]),
        dados["data_pagamento"],
        "SIM" if dados["conta_nova"] else "NÃO",
        "pendente",
        novo_id,
        "",                                   # R cancelamento_solicitado
        "",                                   # S banker_solicitacao_cancelamento
        dados.get("finalidade", ""),          # T finalidade (23/12/2026: antes não era gravada)
        dados.get("assinante_clicksign", ""), # U assinante_clicksign (só TED para terceiro)
        "PIX" if dados.get("pix") else "TED", # V forma_final; W a AA = final_*
        *[(dados.get("final") or {}).get(k, "") for k in ("banco", "agencia", "conta", "titular", "cpf_cnpj")],
    ])
    if dados["conta_nova"]:
        _cadastrar_conta_nova(dados)
    elif dados.get("cadastrar_final"):        # PIX para conta nova: guarda o destino final, não a Banking
        _cadastrar_conta_nova({**dados, **dados["cadastrar_final"]})
    get_solicitacoes_abertas.clear()

def _cadastrar_conta_nova(dados):
    ws = get_ss().worksheet("ContasTED")
    rows = ws.get_all_records()
    novo_id = max((int(r["id"]) for r in rows if str(r["id"]).isdigit()), default=0) + 1
    ws.append_row([
        str(novo_id),
        dados["cliente_id"],
        dados["banco_codigo"],
        dados["banco_nome"],
        dados["agencia"],
        dados["conta_destino"],
        dados["digito"],
        dados["tipo"],
        dados["titular"],
        dados["cpf_cnpj_titular"],
    ])
    get_contas.clear()

STATUS_ABERTOS = {"pendente", "em processo", "p/ assinatura (clicksign)", "em aprovação cliente"}  # o último é o nome antigo (até 29/12/2026)

@st.cache_data(ttl=15)
def get_solicitacoes_abertas(banker_id):
    # Escopo por cliente liberado no login (mesma regra do get_clientes), não por
    # quem criou a solicitação — um banker pode ver TEDs abertas de colegas pro
    # mesmo cliente. conta_btg é único por cliente e já é gravado em cada linha
    # de Solicitacoes, então serve de chave de acesso sem precisar de coluna nova.
    contas_permitidas = {c["conta_btg"] for c in get_clientes(banker_id)}
    # UNFORMATTED_VALUE obrigatório aqui: o default (FORMATTED_VALUE) devolve "valor"
    # como o Sheets exibe (vírgula decimal pt-BR, ex "15.504,15") e a numericise
    # automática do gspread interpreta o ponto como milhar, virando 1550415 — mesmo
    # bug já corrigido em TED-Notion/ted_to_notion.py, nunca replicado aqui (11/08/2026).
    rows = get_ss().worksheet("Solicitacoes").get_all_records(value_render_option="UNFORMATTED_VALUE")
    abertas = []
    for r in rows:
        if str(r.get("conta_btg_origem", "")).strip() not in contas_permitidas:
            continue
        status = str(r.get("status", "")).strip().lower()
        if status not in STATUS_ABERTOS:
            continue
        abertas.append({
            "id":                     str(r["id"]),
            "banker_nome":            str(r.get("banker_nome", "")),
            "cliente_nome":           str(r["cliente_nome"]),
            "banco_nome":             str(r["banco_nome"]),
            "titular":                str(r["titular"]),
            "valor":                  float(r["valor"]),
            "data_pagamento":         str(r["data_pagamento"]),
            "data":                   str(r["timestamp"]),
            "status":                 status,
            "cancelamento_solicitado":            str(r.get("cancelamento_solicitado", "")).strip(),
            "banker_solicitacao_cancelamento":    str(r.get("banker_solicitacao_cancelamento", "")).strip(),
            "conta_btg":              str(r.get("conta_btg_origem", "")).strip(),
            "pix":                    str(r.get("forma_final", "")).strip().upper() == "PIX",
            "final_titular":          str(r.get("final_titular", "")).strip(),
        })
    return abertas

def solicitar_cancelamento(sol_id, banker_nome):
    ws = get_ss().worksheet("Solicitacoes")
    valores = ws.get_all_values()
    header, linhas = valores[0], valores[1:]
    try:
        col_id   = header.index("id")
        col_canc = header.index("cancelamento_solicitado")
        col_quem = header.index("banker_solicitacao_cancelamento")
    except ValueError as e:
        raise RuntimeError(
            f"Coluna não encontrada em 'Solicitacoes': {e}. "
            "Confira se os headers 'cancelamento_solicitado' e 'banker_solicitacao_cancelamento' "
            "foram criados corretamente na planilha."
        )
    for i, linha in enumerate(linhas):
        if len(linha) > col_id and linha[col_id].strip() == str(sol_id):
            linha_num = i + 2
            ws.update_cell(linha_num, col_canc + 1, datetime.now(TZ).strftime("%d/%m/%Y %H:%M:%S"))
            ws.update_cell(linha_num, col_quem + 1, banker_nome)
            get_solicitacoes_abertas.clear()
            return True
    return False

"""
Gerador Inteligente de Questões - Interface (Parte 2)

Contrato com o módulo da Parte 1 (arquivo gerador.py):

    gerar_questoes(texto: str, quantidade: int, tipos: list[str]) -> list[dict]

    tipos: subconjunto de ["multipla_escolha", "verdadeiro_falso", "resposta_curta"]

    Cada questão é um dict:
      multipla_escolha : {"tipo", "enunciado", "alternativas": [4 str],
                          "resposta_correta": int (0-3), "explicacao": str}
      verdadeiro_falso : {"tipo", "enunciado", "resposta_correta": bool, "explicacao": str}
      resposta_curta   : {"tipo", "enunciado", "resposta_correta": str, "explicacao": str}

Enquanto gerador.py não existir, usa gerador_mock.py (questões de exemplo).
"""
import streamlit as st
from queue import Empty, Queue
from threading import Thread

from utils.questoes import validar_questao
from interface.barra_lateral import renderizar_barra_lateral
from interface.revisao import renderizar_revisao
from interface.simulado import renderizar_simulado

try:
    from gerador import gerar_questoes
    USANDO_MOCK = False
except ModuleNotFoundError as e:
    if e.name != "gerador":
        raise  # o gerador existe, mas falta uma dependência dele (torch etc.)
    from gerador_mock import gerar_questoes
    USANDO_MOCK = True


# ---------- estado ----------
st.set_page_config(page_title="Gerador de Questões", page_icon="📝", layout="wide")
for chave, valor in {
    "questoes": [],
    "rodada": 0,
    "finalizado": False,
    "geracao": None,
    "erro_geracao": None,
}.items():
    st.session_state.setdefault(chave, valor)

st.title("📝 Gerador Inteligente de Questões")
st.caption("Cole um texto didático ou envie um TXT e gere questões de revisão com gabarito.")
if USANDO_MOCK:
    st.warning("Modo demonstração: `gerador.py` não encontrado, usando questões de exemplo (`gerador_mock.py`).")


texto, quantidade, tipos_sel, gerar = renderizar_barra_lateral()


def executar_geracao(fila, texto_base, total, tipos):
    """Executa o modelo fora do ciclo de renderização do Streamlit."""
    try:
        if USANDO_MOCK:
            resultado = gerar_questoes(texto_base, total, tipos)
        else:
            resultado = gerar_questoes(
                texto_base,
                total,
                tipos,
                ao_gerar=lambda parcial, solicitado: fila.put(
                    ("progresso", parcial, solicitado)
                ),
            )
        fila.put(("concluida", resultado, None))
    except Exception as erro:
        fila.put(("erro", str(erro), None))

if gerar:
    if len(texto) < 200:
        st.sidebar.error("Informe um texto com pelo menos 200 caracteres.")
    elif not tipos_sel:
        st.sidebar.error("Selecione ao menos um tipo de questão.")
    elif st.session_state.geracao is not None:
        st.sidebar.info("A geração atual ainda está em andamento.")
    else:
        fila = Queue()
        rodada_nova = st.session_state.rodada + 1
        thread = Thread(
            target=executar_geracao,
            args=(fila, texto, quantidade, list(tipos_sel)),
            daemon=True,
        )
        st.session_state.geracao = {
            "fila": fila,
            "thread": thread,
            "rodada": rodada_nova,
            "questoes_parciais": [],
            "total": quantidade,
        }
        st.session_state.erro_geracao = None
        thread.start()

if st.session_state.erro_geracao:
    st.sidebar.error(st.session_state.erro_geracao)


@st.fragment(run_every="1s")
def renderizar_geracao_em_andamento():
    tarefa = st.session_state.geracao
    if tarefa is None:
        return

    fila = tarefa["fila"]
    concluida = None
    erro = None
    while True:
        try:
            tipo_evento, dados, total_evento = fila.get_nowait()
        except Empty:
            break

        if tipo_evento == "progresso":
            tarefa["questoes_parciais"] = [
                q for q in dados if validar_questao(q)
            ]
            tarefa["total"] = total_evento
        elif tipo_evento == "concluida":
            concluida = dados
        elif tipo_evento == "erro":
            erro = dados

    if erro is not None or concluida is not None:
        if erro is not None:
            st.session_state.erro_geracao = f"Erro ao gerar questões: {erro}"
        else:
            validas = [q for q in concluida if validar_questao(q)]
            if validas:
                rodada_nova = tarefa["rodada"]
                # Preserva as respostas marcadas na prévia ao abrir o simulado final.
                for i in range(len(validas)):
                    chave_preview = f"rp_{rodada_nova}_{i}"
                    chave_final = f"r_{rodada_nova}_{i}"
                    if chave_preview in st.session_state:
                        st.session_state[chave_final] = st.session_state[chave_preview]
                        del st.session_state[chave_preview]
                st.session_state.questoes = validas
                st.session_state.rodada = rodada_nova
                st.session_state.finalizado = False
                st.session_state.erro_geracao = None
            else:
                st.session_state.erro_geracao = "Nenhuma questão válida foi gerada. Tente novamente."

        st.session_state.geracao = None
        st.rerun()

    questoes_parciais = tarefa["questoes_parciais"]
    if not questoes_parciais:
        st.info("Preparando o gerador… A primeira questão aparecerá assim que ficar pronta.")
        return

    st.info(
        f"{len(questoes_parciais)} de {tarefa['total']} questões prontas. "
        "Você já pode responder enquanto as próximas são geradas."
    )
    renderizar_simulado(
        questoes_parciais,
        geracao_em_andamento=True,
        rodada=tarefa["rodada"],
        finalizado=False,
        prefixo_chave="rp",
    )


if st.session_state.geracao is not None:
    renderizar_geracao_em_andamento()
    st.stop()

questoes = st.session_state.questoes
if not questoes:
    st.info("Configure o conteúdo na barra lateral e clique em **Gerar questões**.")
    st.stop()

aba_sim, aba_rev = st.tabs(["🎯 Modo simulado", "🧠 Estudo guiado"])

with aba_sim:
    renderizar_simulado(questoes)

with aba_rev:
    renderizar_revisao(questoes)

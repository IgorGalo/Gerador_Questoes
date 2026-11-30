import streamlit as st

from utils.questoes import TIPOS, LETRAS, texto_gabarito


def renderizar_revisao(questoes):
    """Modo de estudo em cartões: tente lembrar, revele e avalie seu domínio."""
    if not questoes:
        st.info("Gere um simulado para começar a revisar.")
        return

    rodada = st.session_state.rodada
    chave_indice = f"revisao_indice_{rodada}"
    chave_status = f"revisao_status_{rodada}"
    st.session_state.setdefault(chave_indice, 0)
    st.session_state.setdefault(chave_status, {})

    indice = min(st.session_state[chave_indice], len(questoes) - 1)
    st.session_state[chave_indice] = indice
    questao = questoes[indice]
    status = st.session_state[chave_status]
    chave_revelada = f"revisao_revelada_{rodada}_{indice}"

    st.subheader("Estudo guiado")
    st.caption("Tente responder mentalmente antes de revelar o gabarito.")
    st.progress((indice + 1) / len(questoes), text=f"Questão {indice + 1} de {len(questoes)}")

    with st.container(border=True):
        st.markdown(f"**{TIPOS[questao['tipo']]}**")
        st.markdown(questao["enunciado"])

        if questao["tipo"] == "multipla_escolha":
            for j, alternativa in enumerate(questao["alternativas"]):
                st.markdown(f"{LETRAS[j]}) {alternativa}")
        elif questao["tipo"] == "verdadeiro_falso":
            st.markdown("Verdadeiro\n\nFalso")

        if st.session_state.get(chave_revelada, False):
            st.success(f"Gabarito: {texto_gabarito(questao)}")
            st.info(questao.get("explicacao", "Sem trecho de apoio disponível."))

            atual = status.get(indice)
            if atual:
                st.caption(f"Sua marcação: {atual}")

            col_dominei, col_revisar = st.columns(2)
            if col_dominei.button("✅ Já sabia", key=f"rev_dominei_{rodada}_{indice}", use_container_width=True):
                status[indice] = "Já sabia"
                st.session_state[chave_status] = status
                st.rerun()
            if col_revisar.button("🔁 Preciso revisar", key=f"rev_preciso_{rodada}_{indice}", use_container_width=True):
                status[indice] = "Preciso revisar"
                st.session_state[chave_status] = status
                st.rerun()
        elif st.button("Revelar resposta", key=f"rev_revelar_{rodada}_{indice}", type="primary"):
            st.session_state[chave_revelada] = True
            st.rerun()

    anteriores, proxima = st.columns(2)
    if anteriores.button("← Anterior", disabled=indice == 0, use_container_width=True):
        st.session_state[chave_indice] = indice - 1
        st.rerun()
    if proxima.button("Próxima →", disabled=indice == len(questoes) - 1, use_container_width=True):
        st.session_state[chave_indice] = indice + 1
        st.rerun()

    dominadas = sum(valor == "Já sabia" for valor in status.values())
    revisar = sum(valor == "Preciso revisar" for valor in status.values())
    st.caption(f"Marcadas: {dominadas} já sabia · {revisar} para revisar")

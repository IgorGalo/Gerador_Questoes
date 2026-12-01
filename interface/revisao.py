from html import escape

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
    chave_foco = f"revisao_foco_{rodada}"
    chave_concluida = f"revisao_concluida_{rodada}"
    st.session_state.setdefault(chave_indice, 0)
    st.session_state.setdefault(chave_status, {})
    st.session_state.setdefault(chave_foco, None)
    st.session_state.setdefault(chave_concluida, False)

    status = st.session_state[chave_status]
    foco = st.session_state[chave_foco]
    indices = list(range(len(questoes))) if foco is None else foco
    if st.session_state[chave_concluida]:
        dominadas = sum(status.get(i) == "Já sabia" for i in range(len(questoes)))
        revisar = [i for i in range(len(questoes)) if status.get(i) == "Preciso revisar"]
        sem_marcacao = len(questoes) - dominadas - len(revisar)

        st.subheader("Resumo do estudo")
        st.write("Você concluiu a revisão guiada. Veja o que marcou:")
        c1, c2, c3 = st.columns(3)
        c1.metric("Já sabia", f"{dominadas} de {len(questoes)}")
        c2.metric("Para revisar", len(revisar))
        c3.metric("Sem marcação", sem_marcacao)

        if revisar:
            st.markdown("**Questões que você marcou para revisar**")
            for original in revisar:
                tema = questoes[original].get("topico") or questoes[original].get("tema", "Tema não identificado")
                st.markdown(f"- Questão {original + 1}: **{tema}**")
            if st.button("Refazer apenas as questões para revisar", type="primary"):
                for original in revisar:
                    st.session_state[f"revisao_revelada_{rodada}_{original}"] = False
                st.session_state[chave_foco] = revisar
                st.session_state[chave_indice] = 0
                st.session_state[chave_concluida] = False
                st.rerun()
        else:
            st.success("Você não marcou nenhuma questão para revisar.")

        if foco is not None and st.button("Voltar ao resumo geral"):
            st.session_state[chave_foco] = None
            st.session_state[chave_indice] = 0
            st.session_state[chave_concluida] = True
            st.rerun()
        return

    if not indices:
        st.info("Não há questões marcadas para refazer.")
        if st.button("Voltar ao resumo geral"):
            st.session_state[chave_foco] = None
            st.session_state[chave_concluida] = True
            st.rerun()
        return

    indice_lista = min(st.session_state[chave_indice], len(indices) - 1)
    st.session_state[chave_indice] = indice_lista
    indice = indices[indice_lista]
    questao = questoes[indice]
    chave_revelada = f"revisao_revelada_{rodada}_{indice}"

    titulo = "Refazer questões para revisar" if foco is not None else "Estudo guiado"
    st.subheader(titulo)
    st.caption("Tente responder mentalmente antes de revelar o gabarito.")
    st.progress((indice_lista + 1) / len(indices), text=f"Questão {indice_lista + 1} de {len(indices)}")

    with st.container(border=True):
        st.markdown(f"**{TIPOS[questao['tipo']]}**")
        tema = escape(str(questao.get("tema", "Tema não identificado")))
        st.markdown(f'<span class="topic-pill">✦ {tema}</span>', unsafe_allow_html=True)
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
    if anteriores.button("← Anterior", disabled=indice_lista == 0, use_container_width=True):
        st.session_state[chave_indice] = indice_lista - 1
        st.rerun()
    if indice_lista < len(indices) - 1:
        if proxima.button("Próxima →", use_container_width=True):
            st.session_state[chave_indice] = indice_lista + 1
            st.rerun()
    elif proxima.button("Concluir estudo →", type="primary", use_container_width=True):
        st.session_state[chave_concluida] = True
        st.rerun()

    dominadas = sum(valor == "Já sabia" for valor in status.values())
    revisar = sum(valor == "Preciso revisar" for valor in status.values())
    st.caption(f"Até agora: {dominadas} já sabia · {revisar} para revisar")
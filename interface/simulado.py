from html import escape

import streamlit as st

from utils.questoes import TIPOS, LETRAS, corrigir, texto_gabarito


OPCOES_AVALIACAO = ["Minha resposta estava correta", "Minha resposta estava errada"]


def _nota_manual(rodada, i):
    """Autoavaliação de resposta curta: True (correta), False (errada) ou None."""
    escolha = st.session_state.get(f"av_{rodada}_{i}")
    if escolha is None:
        return None
    return escolha == OPCOES_AVALIACAO[0]


def _acertou(q, rodada, i):
    """Acerto automático; em resposta curta, vale a decisão do aluno se ele revisou."""
    ok = corrigir(q, st.session_state.get(f"r_{rodada}_{i}"))
    if q["tipo"] == "resposta_curta" and not ok:
        return bool(_nota_manual(rodada, i))
    return ok


def renderizar_simulado(
    questoes,
    geracao_em_andamento=False,
    rodada=None,
    finalizado=None,
    prefixo_chave="r",
):
    """Renderiza o simulado e realiza a correção das respostas."""

    fin = st.session_state.finalizado if finalizado is None else finalizado
    rodada = st.session_state.rodada if rodada is None else rodada

    st.subheader("Responda às questões")

    for i, q in enumerate(questoes):
        chave = f"{prefixo_chave}_{rodada}_{i}"

        with st.container(border=True):
            st.markdown(
                f"**Questão {i + 1}** · _{TIPOS[q['tipo']]}_"
            )
            tema = escape(str(q.get("tema", "Tema não identificado")))
            st.markdown(f'<span class="topic-pill">✦ {tema}</span>', unsafe_allow_html=True)
            if "tempo_modelo_s" in q and "tempo_ate_adicao_s" in q:
                st.caption(
                    f"⏱ Modelo (geração): {q['tempo_modelo_s']:.1f}s"
                    f" · Até ser adicionada (tentativas e validações): {q['tempo_ate_adicao_s']:.1f}s"
                )

            st.markdown(q["enunciado"])

            if q["tipo"] == "multipla_escolha":
                st.radio(
                    "Resposta",
                    range(len(q["alternativas"])),
                    index=None,
                    key=chave,
                    format_func=lambda j, q=q:
                        f"{LETRAS[j]}) {q['alternativas'][j]}",
                    disabled=fin,
                    label_visibility="collapsed"
                )

            elif q["tipo"] == "verdadeiro_falso":
                st.radio(
                    "Resposta",
                    ["Verdadeiro", "Falso"],
                    index=None,
                    key=chave,
                    disabled=fin,
                    label_visibility="collapsed"
                )

            else:
                st.text_input(
                    "Resposta",
                    key=chave,
                    disabled=fin,
                    label_visibility="collapsed",
                    placeholder="Digite sua resposta curta"
                )

            if fin:
                ok = corrigir(q, st.session_state.get(chave))

                resposta_dada = st.session_state.get(chave)
                if resposta_dada is None or resposta_dada == "":
                    st.warning("⚪ Sem resposta")
                elif q["tipo"] == "resposta_curta" and not ok:
                    # A correção automática de respostas abertas é aproximada:
                    # quem decide é o próprio aluno, comparando com o gabarito.
                    nota = _nota_manual(rodada, i)
                    if nota is None:
                        st.warning("🟡 Precisa de revisão — compare com o gabarito e marque abaixo")
                    elif nota:
                        st.success("✅ Correto (avaliado por você)")
                    else:
                        st.error("❌ Incorreto (avaliado por você)")
                else:
                    (st.success if ok else st.error)(
                        "✅ Correto" if ok else "❌ Incorreto"
                    )

                st.markdown(
                    f"**Gabarito:** {texto_gabarito(q)}"
                )

                st.write(q.get("explicacao", ""))

                if q["tipo"] == "resposta_curta" and not ok:
                    st.radio(
                        "Como você avalia sua resposta?",
                        OPCOES_AVALIACAO,
                        index=None,
                        key=f"av_{rodada}_{i}",
                        horizontal=True,
                    )

    if geracao_em_andamento:
        st.caption("Você já pode responder às questões disponíveis. O botão para finalizar aparecerá quando a geração terminar.")
    elif not fin:
        if st.button("Finalizar simulado", type="primary"):
            st.session_state.finalizado = True
            st.rerun()

    else:
        acertos = sum(_acertou(q, rodada, i) for i, q in enumerate(questoes))
        a_revisar = sum(
            q["tipo"] == "resposta_curta"
            and not corrigir(q, st.session_state.get(f"r_{rodada}_{i}"))
            and _nota_manual(rodada, i) is None
            for i, q in enumerate(questoes)
        )

        total = len(questoes)

        st.metric(
            "Pontuação",
            f"{acertos}/{total}",
            f"{100 * acertos / total:.0f}%"
        )

        if a_revisar:
            st.caption(
                f"🟡 {a_revisar} resposta(s) curta(s) aguardando a sua avaliação: "
                "compare com o gabarito e marque se estava correta ou errada. "
                "A pontuação é atualizada na hora."
            )

        if st.button("Refazer simulado"):
            st.session_state.rodada += 1
            st.session_state.finalizado = False
            st.rerun()
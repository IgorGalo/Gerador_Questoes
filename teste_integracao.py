from gerador import gerar_questoes

texto = """
O aprendizado supervisionado utiliza dados previamente rotulados.
Cada exemplo de treinamento possui uma entrada e uma saída esperada.
O algoritmo aprende uma relação entre essas entradas e saídas para realizar previsões.
"""

questoes = gerar_questoes(
    texto,
    quantidade=1,
    tipos=["multipla_escolha"]
)

print("\nQuestões retornadas:")
print(questoes)

print("\nTipo do retorno:", type(questoes))
print("Quantidade:", len(questoes))
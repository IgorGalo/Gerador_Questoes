import json
from gerador import carregar_modelo, gerar_texto, multipla_escolha, verdadeiro_falso, resposta_curta

tokenizer, modelo = carregar_modelo()

texto_base = """
O aprendizado de máquina (Machine Learning) é uma subárea da inteligência artificial que se concentra no desenvolvimento de algoritmos capazes de aprender padrões a partir de dados. Em vez de depender exclusivamente de regras definidas manualmente por programadores, esses algoritmos identificam relações presentes nos conjuntos de dados e utilizam essas relações para realizar previsões, classificações ou tomar decisões. O desempenho de um sistema de aprendizado de máquina está frequentemente relacionado à qualidade, quantidade e representatividade dos dados utilizados durante seu treinamento.
Existem diferentes abordagens de aprendizado de máquina, sendo três das mais conhecidas o aprendizado supervisionado, o aprendizado não supervisionado e o aprendizado por reforço.
No aprendizado supervisionado, o algoritmo recebe um conjunto de dados previamente rotulado, ou seja, cada exemplo de treinamento possui uma entrada e uma saída esperada. Durante o treinamento, o modelo tenta identificar uma relação entre essas entradas e saídas, ajustando seus parâmetros para reduzir os erros cometidos. Após o treinamento, o sistema pode utilizar o conhecimento adquirido para prever resultados de novos dados. Um exemplo desse tipo de aprendizado é um sistema que recebe informações sobre imóveis, como localização, tamanho e número de quartos, e aprende a estimar seus preços com base em exemplos de imóveis cujos valores já são conhecidos. Outros exemplos incluem sistemas de classificação de e-mails como spam ou não spam e modelos utilizados para reconhecer imagens de objetos previamente identificados.
O aprendizado não supervisionado, por sua vez, utiliza dados que não possuem respostas previamente associadas. O objetivo dessa abordagem é encontrar estruturas, padrões ou agrupamentos presentes nos dados. Os algoritmos podem identificar grupos de elementos que apresentam características semelhantes, mesmo sem receber instruções explícitas sobre quais grupos deveriam existir. Uma aplicação comum é a segmentação de clientes, na qual um sistema analisa características relacionadas ao comportamento de consumidores e identifica grupos com padrões semelhantes de consumo. Essa abordagem também pode ser utilizada para detectar padrões incomuns em conjuntos de dados, embora a identificação de anomalias possa depender do algoritmo e da definição do problema.
No aprendizado por reforço, um agente aprende a tomar decisões por meio de interações com um ambiente. Em cada interação, o agente realiza uma ação e recebe uma recompensa ou penalidade, que indica, de alguma forma, o resultado daquela ação. O objetivo do agente é aprender uma estratégia que maximize a recompensa acumulada ao longo do tempo. Diferentemente do aprendizado supervisionado, o agente não recebe necessariamente uma resposta correta para cada decisão tomada. Em vez disso, ele aprende por meio das consequências de suas ações. Essa abordagem pode ser utilizada em problemas de controle, simulação, jogos e robótica.
Apesar das diferenças entre essas abordagens, todas dependem de métodos computacionais para identificar ou utilizar padrões relacionados a um problema. Entretanto, a utilização de aprendizado de máquina não garante resultados corretos. Modelos podem apresentar erros quando os dados de treinamento são insuficientes, inconsistentes, desatualizados ou pouco representativos das situações encontradas posteriormente. Além disso, um modelo pode aprender correlações presentes nos dados sem necessariamente identificar relações causais entre os fenômenos.
Outro problema importante é o overfitting, ou sobreajuste. Ele ocorre quando um modelo se ajusta excessivamente aos dados de treinamento, aprendendo particularidades ou ruídos que não representam padrões generalizáveis. Nesse caso, o modelo pode apresentar desempenho elevado durante o treinamento, mas resultados insatisfatórios quando aplicado a dados novos. Uma maneira de avaliar esse problema é comparar o desempenho do modelo em conjuntos de treinamento e validação ou teste, que contêm dados não utilizados diretamente no processo de ajuste dos parâmetros.
A avaliação de modelos de aprendizado de máquina depende das características do problema e das métricas utilizadas. Em problemas de classificação, métricas como acurácia, precisão, recall e F1-score podem ser utilizadas para analisar diferentes aspectos do desempenho. A acurácia representa a proporção de previsões corretas em relação ao total de previsões realizadas. Entretanto, essa métrica pode ser insuficiente em conjuntos de dados desbalanceados, nos quais uma classe aparece significativamente mais vezes do que as demais. Nesses casos, outras métricas podem fornecer uma visão mais adequada do desempenho do modelo.
Portanto, o desenvolvimento de sistemas de aprendizado de máquina envolve não apenas a escolha de algoritmos, mas também a preparação dos dados, a definição adequada do problema, o treinamento, a avaliação e a análise das limitações do modelo. A compreensão dessas etapas é fundamental para que os resultados produzidos por sistemas de inteligência artificial sejam interpretados de maneira crítica e utilizados de forma apropriada.
"""

opcao = input("que tipo de questão deseja?\n 1: multipla escolha\n 2: V ou F\n 3: Questão curta\n")

if opcao == "1":
    prompt = multipla_escolha(texto_base)
    resposta = gerar_texto(tokenizer, modelo, prompt, max_new_tokens=400)
elif opcao == "2":
    prompt = verdadeiro_falso(texto_base)
    resposta = gerar_texto(tokenizer, modelo, prompt, max_new_tokens=450)
elif opcao == "3":
    prompt = resposta_curta(texto_base)
    resposta = gerar_texto(tokenizer, modelo, prompt, max_new_tokens=400)
else:
    print("opção invalida")



print("\nQuestão gerada:")
print(resposta)
resposta_limpa = resposta.strip()

if resposta_limpa.startswith("```json"):
    resposta_limpa = resposta_limpa[7:]

if resposta_limpa.endswith("```"):
    resposta_limpa = resposta_limpa[:-3]

questao = json.loads(resposta_limpa.strip())

print("\nQuestão convertida:")
print(questao)
print("\nTipo do objeto:", type(questao))
if opcao == "1":
    campos_obrigatorios = [
        "tipo",
        "enunciado",
        "alternativas",
        "resposta_correta",
        "explicacao"
    ]

    estrutura_valida = all(campo in questao for campo in campos_obrigatorios)

    if estrutura_valida:
        estrutura_valida = (
            questao["tipo"] == "multipla_escolha"
            and isinstance(questao["enunciado"], str)
            and isinstance(questao["alternativas"], list)
            and len(questao["alternativas"]) == 4
            and questao["resposta_correta"] in ["A", "B", "C", "D"]
            and isinstance(questao["explicacao"], str)
        )

elif opcao == "2":
    campos_obrigatorios = [
        "tipo",
        "enunciado",
        "resposta_correta",
        "explicacao"
    ]

    estrutura_valida = all(campo in questao for campo in campos_obrigatorios)

    if estrutura_valida:
        estrutura_valida = (
            questao["tipo"] == "verdadeiro_falso"
            and isinstance(questao["enunciado"], str)
            and isinstance(questao["resposta_correta"], bool)
            and isinstance(questao["explicacao"], str)
        )
elif opcao == "3":
    campos_obrigatorios = [
        "tipo",
        "enunciado",
        "resposta_correta",
        "explicacao"
    ]

    estrutura_valida = all(campo in questao for campo in campos_obrigatorios)

    if estrutura_valida:
        estrutura_valida = (
            questao["tipo"] == "resposta_curta"
            and isinstance(questao["enunciado"], str)
            and isinstance(questao["resposta_correta"], str)
            and isinstance(questao["explicacao"], str)
        )
print("\nEstrutura válida:", estrutura_valida)
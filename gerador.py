import json
import torch
from transformers import AutoTokenizer, AutoModelForCausalLM

MODELO_ID = "Qwen/Qwen2.5-1.5B-Instruct"

def carregar_modelo():
    print("Carregando tokenizer...")
    tokenizer = AutoTokenizer.from_pretrained(MODELO_ID)

    print("Carregando modelo...")
    modelo = AutoModelForCausalLM.from_pretrained(
        MODELO_ID,
        dtype=torch.float32,
        device_map="cpu"
    )

    print("Modelo carregado!")

    return tokenizer, modelo

def gerar_texto(tokenizer, modelo, prompt, max_new_tokens=700):
    mensagens = [{
            "role": "user",
            "content": prompt}]

    texto = tokenizer.apply_chat_template(mensagens, tokenize=False, add_generation_prompt=True)
    entradas = tokenizer(texto, return_tensors="pt")
    with torch.no_grad():
        saida = modelo.generate(**entradas, max_new_tokens=max_new_tokens, do_sample=False)
    print(f"Tokens gerados: {saida[0].shape[0] - entradas['input_ids'].shape[1]}")
    resposta = tokenizer.decode(saida[0][entradas["input_ids"].shape[1]:], skip_special_tokens=True)

    return resposta

def multipla_escolha(texto_base):
    prompt = f"""
Você é um gerador de questões educacionais.

Utilize exclusivamente o texto-base fornecido para elaborar uma questão de múltipla escolha.

Requisitos:
- Crie apenas uma questão.
- A questão deve avaliar a compreensão do conteúdo.
- Crie exatamente quatro alternativas: A, B, C e D.
- Apenas uma alternativa deve estar correta.
- As alternativas incorretas devem ser plausíveis, mas não podem ser consideradas corretas com base no texto.
- Indique a alternativa correta.
- A explicação deve ter no máximo 3 frases.
- Explique somente por que a alternativa correta está certa.
- Não explique individualmente as alternativas incorretas.
- Não utilize informações externas ao texto-base.
- Identifique a alternativa correta utilizando exclusivamente a letra A, B, C ou D.
- O campo "resposta_correta" deve conter a letra da alternativa correta.
- Antes de indicar a letra, confira se ela corresponde à alternativa que contém efetivamente a resposta correta.

Texto-base:
{texto_base}

Formato da resposta:
Formato da resposta:

{{
  "tipo": "multipla_escolha",
  "enunciado": "Enunciado da questão",
  "alternativas": [
    "Alternativa A",
    "Alternativa B",
    "Alternativa C",
    "Alternativa D"
  ],
  "resposta_correta": "<LETRA_CORRETA>",
  "explicacao": "Explicação da resposta"
}}

Mapeamento dos índices:
0 = primeira alternativa (A)
1 = segunda alternativa (B)
2 = terceira alternativa (C)
3 = quarta alternativa (D)

Confira se o índice numérico corresponde à alternativa que contém a resposta
correta, considerando o texto das alternativas e a explicação.

Retorne somente o JSON, sem markdown ou texto adicional.
"""

    return prompt

def verdadeiro_falso(texto_base):
    prompt = f"""
Você é um gerador de questões educacionais.

Utilize exclusivamente o texto-base fornecido para elaborar uma questão de verdadeiro ou falso.

Requisitos:
- A explicação deve conter no máximo 2 frases curtas.
- Justifique a classificação utilizando somente informações presentes no texto-base.
- Não apresente exemplos, aplicações ou informações que não estejam no texto-base.
- Não utilize listas ou tópicos na explicação.
- A afirmação deve testar um fato claramente estabelecido no texto-base.
- Para afirmações verdadeiras, utilize informações explicitamente afirmadas no texto-base.
- Para afirmações falsas, altere ou contradiga um fato explicitamente afirmado no texto-base.
- Evite afirmações ambíguas, interpretações subjetivas ou inferências.
- A classificação deve corresponder rigorosamente ao conteúdo da afirmação.
- A explicação deve apontar o trecho ou fato do texto-base que fundamenta a classificação.

Texto-base:
{texto_base}

Formato da resposta:

{{
  "tipo": "verdadeiro_falso",
  "enunciado": "Afirmação",
  "resposta_correta": true,
  "explicacao": "Justificativa"
}}

Retorne somente o JSON, sem markdown ou texto adicional.
"""

    return prompt


def resposta_curta(texto_base):
    prompt = f"""
Você é um gerador de questões educacionais.

Utilize exclusivamente o texto-base fornecido para elaborar uma questão de resposta curta.

Requisitos:
- Crie apenas uma pergunta.
- A pergunta deve avaliar a compreensão do conteúdo.
- A pergunta deve poder ser respondida exclusivamente com base no texto-base.
- A resposta esperada deve conter no máximo 3 frases curtas.
- A resposta esperada deve ser objetiva e abordar apenas o necessário para responder à pergunta.
- A explicação deve conter no máximo 2 frases curtas.
- A explicação deve justificar o que torna a resposta esperada adequada.
- Não utilize informações externas ao texto-base.
- Não utilize listas ou tópicos.

Texto-base:
{texto_base}

Formato da resposta:

{{
  "tipo": "resposta_curta",
  "enunciado": "Pergunta",
  "resposta_correta": "Resposta esperada",
  "explicacao": "Explicação"
}}

Retorne somente o JSON, sem markdown ou texto adicional.
"""

    return prompt

def converter_json(resposta):
    resposta_limpa = resposta.strip()

    if resposta_limpa.startswith("```json"):
        resposta_limpa = resposta_limpa[7:]

    if resposta_limpa.endswith("```"):
        resposta_limpa = resposta_limpa[:-3]

    return json.loads(resposta_limpa.strip())

def gerar_questoes(texto, quantidade, tipos):
    tokenizer, modelo = carregar_modelo()

    questoes = []

    for i in range(quantidade):
        tipo = tipos[i % len(tipos)]

        if tipo == "multipla_escolha":
            prompt = multipla_escolha(texto)
            max_tokens = 400

        elif tipo == "verdadeiro_falso":
            prompt = verdadeiro_falso(texto)
            max_tokens = 450

        elif tipo == "resposta_curta":
            prompt = resposta_curta(texto)
            max_tokens = 400

        else:
            continue

        resposta = gerar_texto(
            tokenizer,
            modelo,
            prompt,
            max_new_tokens=max_tokens
        )

        questao = converter_json(resposta)
        questoes.append(questao)

    return questoes
import json
import torch
import time
from transformers import AutoTokenizer, AutoModelForCausalLM
from functools import lru_cache

MODELO_ID = "Qwen/Qwen2.5-1.5B-Instruct"

def detectar_dispositivo():

    if torch.cuda.is_available():
        return torch.device("cuda")

    if hasattr(torch, "xpu") and torch.xpu.is_available():
        return torch.device("xpu")

    if torch.backends.mps.is_available():
        return torch.device("mps")

    return torch.device("cpu")


def selecionar_precisao(dispositivo):

    if dispositivo.type == "cpu":
        return torch.float32

    if dispositivo.type == "cuda":
        try:
            if torch.cuda.is_bf16_supported():
                return torch.bfloat16
        except Exception:
            pass

    return torch.float16


@lru_cache(maxsize=1)
def carregar_modelo():

    print("Carregando tokenizer...", flush=True)

    tokenizer = AutoTokenizer.from_pretrained(MODELO_ID)

    if tokenizer.pad_token_id is None:
        tokenizer.pad_token = tokenizer.eos_token

    dispositivo = detectar_dispositivo()
    precisao = selecionar_precisao(dispositivo)

    print(f"Dispositivo: {dispositivo}", flush=True)
    print(f"Precisão: {precisao}", flush=True)

    print("Carregando modelo...", flush=True)

    modelo = AutoModelForCausalLM.from_pretrained(
        MODELO_ID,
        torch_dtype=precisao
    )

    modelo.to(dispositivo)
    modelo.eval()

    print("Modelo carregado!", flush=True)

    return tokenizer, modelo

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



def gerar_lote(tokenizer, modelo, prompts, max_new_tokens=220):

    tokenizer.padding_side = "left"

    textos = [
        tokenizer.apply_chat_template(
            [{"role": "user", "content": p}],
            tokenize=False,
            add_generation_prompt=True
        )
        for p in prompts
    ]

    entradas = tokenizer(
        textos,
        return_tensors="pt",
        padding=True
    )

    dispositivo = next(modelo.parameters()).device

    entradas = {
        chave: valor.to(dispositivo)
        for chave, valor in entradas.items()
    }

    with torch.inference_mode():

        saida = modelo.generate(
            **entradas,
            max_new_tokens=max_new_tokens,
            do_sample=False,
            use_cache=True,
            pad_token_id=tokenizer.pad_token_id
        )

    novos = saida[:, entradas["input_ids"].shape[1]:]

    return tokenizer.batch_decode(
        novos,
        skip_special_tokens=True
    )

def gerar_questoes(texto, quantidade, tipos, tamanho_lote=None):

    inicio_total = time.perf_counter()

    if not tipos:
        raise ValueError("É necessário informar pelo menos um tipo de questão.")

    inicio_carga = time.perf_counter()

    tokenizer, modelo = carregar_modelo()

    tempo_carga = time.perf_counter() - inicio_carga

    dispositivo = next(modelo.parameters()).device

    # Ajuste conservador conforme o hardware.
    if tamanho_lote is None:
        tamanho_lote = 1 if dispositivo.type == "cpu" else 2

    print(f"Tamanho do lote: {tamanho_lote}")
    print(f"Tempo de carregamento: {tempo_carga:.1f}s")

    # Limites específicos para cada formato.
    configuracoes = {
    "multipla_escolha": (multipla_escolha, 400),
    "verdadeiro_falso": (verdadeiro_falso, 450),
    "resposta_curta": (resposta_curta, 400)
    }

    grupos = {
        tipo: [] for tipo in configuracoes
    }

    # Organiza as questões por tipo.
    for i in range(quantidade):

        tipo = tipos[i % len(tipos)]

        if tipo not in configuracoes:
            raise ValueError(f"Tipo de questão desconhecido: {tipo}")

        criar_prompt, limite = configuracoes[tipo]

        grupos[tipo].append((
            i,
            criar_prompt(texto)
        ))

    questoes = [None] * quantidade

    numero_lote = 0

    # Gera cada tipo utilizando seu próprio limite de tokens.
    for tipo, itens in grupos.items():

        if not itens:
            continue

        _, limite = configuracoes[tipo]

        for ini in range(0, len(itens), tamanho_lote):

            numero_lote += 1

            inicio_lote = time.perf_counter()

            lote = itens[ini:ini + tamanho_lote]

            lote_prompts = [
                prompt for _, prompt in lote
            ]

            respostas = gerar_lote(
                tokenizer,
                modelo,
                lote_prompts,
                max_new_tokens=limite
            )

            for (indice, _), resposta in zip(lote, respostas):

                try:
                    questoes[indice] = converter_json(resposta)

                except json.JSONDecodeError as erro:
                    print(
                        f"\nERRO NO JSON DA QUESTÃO {indice + 1}",
                        flush=True
                    )

                    print(f"Detalhes: {erro}", flush=True)

                    print("Resposta original do modelo:", flush=True)
                    print(repr(resposta), flush=True)

                    raise

            tempo_lote = time.perf_counter() - inicio_lote

            print(
                f"Lote {numero_lote} ({tipo}): "
                f"{len(lote)} questões em {tempo_lote:.1f}s",
                flush=True
            )

    tempo_total = time.perf_counter() - inicio_total

    print(f"Tempo total de geração: {tempo_total:.1f}s")

    return questoes
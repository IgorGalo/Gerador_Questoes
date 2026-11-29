"""
Gerador de questões educacionais com LLM local rodando no Ollama.

Pré-requisitos:
    1. Instalar o Ollama (https://ollama.com) e deixá-lo aberto/rodando.
    2. Nenhuma biblioteca Python extra: só usa a biblioteca padrão.

O modelo (Qwen2.5-1.5B-Instruct, GGUF Q4_K_M, do Hugging Face) é baixado
automaticamente na primeira execução (~1 GB). Se preferir baixar antes:
    ollama pull hf.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF:Q4_K_M

Características:
- JSON FORÇADO por schema (o Ollama só deixa o modelo gerar texto que o respeite).
- Múltipla escolha: o modelo gera a alternativa correta e 3 incorretas; o código
  embaralha e calcula a letra, eliminando erros de "letra errada".
- Verdadeiro/falso: o código sorteia se a afirmação deve ser verdadeira ou falsa,
  evitando o viés de modelos pequenos de gerar quase só afirmações verdadeiras.
- Perguntas já geradas são enviadas no prompt para evitar repetição.
"""

import json
import random
import time
import urllib.error
import urllib.request

OLLAMA_URL = "http://localhost:11434"
MODELO = "hf.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF:Q4_K_M"
N_CTX = 4096
TIMEOUT = 600  # segundos (a CPU lenta + primeira carga podem demorar)
LETRAS = ["A", "B", "C", "D"]
TENTATIVAS = 3

_modelo_pronto = False


# ----------------------------------------------------------------------------
# Comunicação com o Ollama
# ----------------------------------------------------------------------------

def _requisicao(caminho, corpo=None, timeout=TIMEOUT):
    """Faz uma requisição HTTP ao Ollama e devolve o JSON da resposta."""
    dados = None if corpo is None else json.dumps(corpo).encode("utf-8")
    req = urllib.request.Request(
        OLLAMA_URL + caminho,
        data=dados,
        headers={"Content-Type": "application/json"},
        method="GET" if corpo is None else "POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as erro:
        detalhe = erro.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Erro do Ollama ({erro.code}): {detalhe}") from erro
    except urllib.error.URLError as erro:
        raise RuntimeError(
            "Não foi possível conectar ao Ollama em "
            f"{OLLAMA_URL}. Verifique se ele está instalado e em execução "
            "(baixe em https://ollama.com e abra o aplicativo)."
        ) from erro


def carregar_modelo():
    """
    Garante que o servidor do Ollama está no ar e que o modelo está baixado.
    Faz isso uma única vez por execução. Retorna o nome do modelo.
    """
    global _modelo_pronto
    if _modelo_pronto:
        return MODELO

    print("Verificando o Ollama...")
    instalados = _requisicao("/api/tags", timeout=10).get("models", [])
    nomes = {m.get("name", "") for m in instalados} | {
        m.get("model", "") for m in instalados
    }

    if not any(n == MODELO or n.startswith(MODELO) for n in nomes):
        print(f"Baixando o modelo {MODELO} (~1 GB, só na primeira vez)...")
        _requisicao("/api/pull", {"model": MODELO, "stream": False})
        print("Download concluído!")

    _modelo_pronto = True
    print("Modelo pronto!")
    return MODELO


# ----------------------------------------------------------------------------
# Schemas JSON (forçam a estrutura da saída)
# ----------------------------------------------------------------------------

SCHEMA_MULTIPLA_ESCOLHA = {
    "type": "object",
    "properties": {
        "enunciado": {"type": "string"},
        "alternativa_correta": {"type": "string"},
        "alternativas_incorretas": {
            "type": "array",
            "items": {"type": "string"},
            "minItems": 3,
            "maxItems": 3,
        },
        "explicacao": {"type": "string"},
    },
    "required": [
        "enunciado",
        "alternativa_correta",
        "alternativas_incorretas",
        "explicacao",
    ],
}

SCHEMA_VERDADEIRO_FALSO = {
    "type": "object",
    "properties": {
        "enunciado": {"type": "string"},
        "explicacao": {"type": "string"},
    },
    "required": ["enunciado", "explicacao"],
}

SCHEMA_RESPOSTA_CURTA = {
    "type": "object",
    "properties": {
        "enunciado": {"type": "string"},
        "resposta_correta": {"type": "string"},
        "explicacao": {"type": "string"},
    },
    "required": ["enunciado", "resposta_correta", "explicacao"],
}


# ----------------------------------------------------------------------------
# Prompts
# ----------------------------------------------------------------------------

def _bloco_evitar(anteriores):
    if not anteriores:
        return ""
    lista = "\n".join(f"- {e}" for e in anteriores)
    return (
        "\nNão repita nem reformule as perguntas já criadas abaixo. "
        "Aborde um trecho ou fato diferente do texto:\n" + lista + "\n"
    )


def multipla_escolha(texto_base, anteriores=None):
    return f"""Você é um gerador de questões educacionais.
Use exclusivamente o texto-base abaixo para elaborar UMA questão de múltipla escolha, em português.

Regras:
- A questão deve avaliar a compreensão do conteúdo.
- Escreva a resposta certa em "alternativa_correta".
- Escreva exatamente 3 alternativas erradas em "alternativas_incorretas": plausíveis, mas claramente incorretas segundo o texto.
- Não coloque letras (A, B, C, D) no início das alternativas.
- A explicação deve ter no máximo 2 frases e justificar apenas por que a alternativa correta está certa.
- Não use informações externas ao texto-base.
{_bloco_evitar(anteriores)}
Texto-base:
\"\"\"
{texto_base}
\"\"\"
"""


def verdadeiro_falso(texto_base, afirmacao_verdadeira, anteriores=None):
    if afirmacao_verdadeira:
        instrucao = (
            "A afirmação deve ser VERDADEIRA: use um fato explicitamente "
            "afirmado no texto-base."
        )
    else:
        instrucao = (
            "A afirmação deve ser FALSA: pegue um fato explicitamente afirmado "
            "no texto-base e altere-o ou contradiga-o."
        )

    return f"""Você é um gerador de questões educacionais.
Use exclusivamente o texto-base abaixo para elaborar UMA afirmação para uma questão de verdadeiro ou falso, em português.

Regras:
- {instrucao}
- A afirmação deve testar um fato claramente estabelecido no texto-base.
- Evite afirmações ambíguas, subjetivas ou que dependam de inferência.
- A explicação deve ter no máximo 2 frases curtas, sem listas, e apontar o trecho ou fato do texto-base que fundamenta a classificação.
- Não use informações externas ao texto-base.
{_bloco_evitar(anteriores)}
Texto-base:
\"\"\"
{texto_base}
\"\"\"
"""


def resposta_curta(texto_base, anteriores=None):
    return f"""Você é um gerador de questões educacionais.
Use exclusivamente o texto-base abaixo para elaborar UMA pergunta de resposta curta, em português.

Regras:
- A pergunta deve avaliar a compreensão do conteúdo e poder ser respondida apenas com o texto-base.
- A resposta esperada deve ter no máximo 3 frases curtas e ser objetiva.
- A explicação deve ter no máximo 2 frases curtas e justificar por que a resposta esperada é adequada.
- Não use listas ou tópicos.
- Não use informações externas ao texto-base.
{_bloco_evitar(anteriores)}
Texto-base:
\"\"\"
{texto_base}
\"\"\"
"""


# ----------------------------------------------------------------------------
# Geração
# ----------------------------------------------------------------------------

def gerar_json(prompt, schema, max_tokens, seed=None, temperatura=0.6):
    """Gera uma resposta JSON válida conforme o schema. Retorna (dict, n_tokens)."""
    opcoes = {
        "temperature": temperatura,
        "num_predict": max_tokens,
        "num_ctx": N_CTX,
    }
    if seed is not None:
        opcoes["seed"] = seed

    resposta = _requisicao(
        "/api/chat",
        {
            "model": MODELO,
            "messages": [{"role": "user", "content": prompt}],
            "stream": False,
            "format": schema,
            "options": opcoes,
            "keep_alive": "30m",
        },
    )

    if resposta.get("done_reason") == "length":
        raise ValueError("Resposta truncada (max_tokens insuficiente).")

    dados = json.loads(resposta["message"]["content"])
    return dados, resposta.get("eval_count", 0)


def _montar_multipla_escolha(dados):
    correta = dados["alternativa_correta"].strip()
    incorretas = [a.strip() for a in dados["alternativas_incorretas"]]
    opcoes = [correta] + incorretas

    if len(opcoes) != 4 or len({o.lower() for o in opcoes}) != 4 or any(
        not o for o in opcoes
    ):
        raise ValueError("Alternativas repetidas, vazias ou em número errado.")

    random.shuffle(opcoes)
    letra = LETRAS[opcoes.index(correta)]

    return {
        "tipo": "multipla_escolha",
        "enunciado": dados["enunciado"].strip(),
        "alternativas": opcoes,
        "resposta_correta": letra,
        "explicacao": dados["explicacao"].strip(),
    }


def gerar_questao(texto, tipo, anteriores=None, seed=None):
    """Gera uma única questão do tipo pedido, com novas tentativas se falhar."""
    ultimo_erro = None

    for tentativa in range(TENTATIVAS):
        semente = None if seed is None else seed + tentativa * 1000
        try:
            if tipo == "multipla_escolha":
                dados, n = gerar_json(
                    multipla_escolha(texto, anteriores),
                    SCHEMA_MULTIPLA_ESCOLHA,
                    max_tokens=350,
                    seed=semente,
                )
                questao = _montar_multipla_escolha(dados)

            elif tipo == "verdadeiro_falso":
                verdadeira = random.choice([True, False])
                dados, n = gerar_json(
                    verdadeiro_falso(texto, verdadeira, anteriores),
                    SCHEMA_VERDADEIRO_FALSO,
                    max_tokens=250,
                    seed=semente,
                )
                questao = {
                    "tipo": "verdadeiro_falso",
                    "enunciado": dados["enunciado"].strip(),
                    "resposta_correta": verdadeira,
                    "explicacao": dados["explicacao"].strip(),
                }

            elif tipo == "resposta_curta":
                dados, n = gerar_json(
                    resposta_curta(texto, anteriores),
                    SCHEMA_RESPOSTA_CURTA,
                    max_tokens=300,
                    seed=semente,
                )
                questao = {
                    "tipo": "resposta_curta",
                    "enunciado": dados["enunciado"].strip(),
                    "resposta_correta": dados["resposta_correta"].strip(),
                    "explicacao": dados["explicacao"].strip(),
                }

            else:
                raise ValueError(f"Tipo de questão desconhecido: {tipo}")

            return questao, n

        except (ValueError, KeyError, TypeError, json.JSONDecodeError) as erro:
            ultimo_erro = erro
            print(f"  Tentativa {tentativa + 1} falhou: {erro}")

    raise RuntimeError(f"Não foi possível gerar a questão ({tipo}): {ultimo_erro}")


def gerar_questoes(texto, quantidade, tipos, semente=None):
    """Gera `quantidade` questões alternando entre os `tipos` informados."""
    carregar_modelo()

    questoes = []
    enunciados = []

    for i in range(quantidade):
        tipo = tipos[i % len(tipos)]

        inicio = time.perf_counter()
        questao, n_tokens = gerar_questao(
            texto,
            tipo,
            anteriores=enunciados,
            seed=None if semente is None else semente + i,
        )
        duracao = time.perf_counter() - inicio

        print(
            f"[{i + 1}/{quantidade}] {tipo}: {duracao:.1f}s, "
            f"{n_tokens} tokens ({n_tokens / duracao:.1f} tok/s)"
        )

        questoes.append(questao)
        enunciados.append(questao["enunciado"])

    return questoes


# ----------------------------------------------------------------------------
# Exemplo de uso
# ----------------------------------------------------------------------------

if __name__ == "__main__":
    texto_exemplo = (
        "A fotossíntese é o processo pelo qual plantas, algas e algumas bactérias "
        "convertem energia luminosa em energia química. Nas plantas, ela ocorre "
        "principalmente nos cloroplastos, organelas que contêm clorofila, o pigmento "
        "responsável pela cor verde. Durante o processo, a planta absorve gás "
        "carbônico do ar e água do solo e, usando a luz do sol, produz glicose e "
        "libera oxigênio como subproduto."
    )

    resultado = gerar_questoes(
        texto_exemplo,
        quantidade=3,
        tipos=["multipla_escolha", "verdadeiro_falso", "resposta_curta"],
    )

    print(json.dumps(resultado, ensure_ascii=False, indent=2))
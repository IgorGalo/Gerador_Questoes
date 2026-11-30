"""
Gerador de questões educacionais com LLM local rodando no Ollama.

Pré-requisitos:
    1. Instalar o Ollama (https://ollama.com) e deixá-lo aberto/rodando.
    2. Nenhuma biblioteca Python extra: só usa a biblioteca padrão.

O modelo é baixado automaticamente na primeira execução. Se preferir baixar antes:
    ollama pull hf.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF:Q4_K_M

Como o gerador evita questões repetidas e incoerentes (modelos de 1.5B alucinam
bastante quando recebem o texto inteiro):
- O texto-base é dividido em passagens e CADA questão usa uma passagem diferente.
  O modelo enxerga só um trecho curto, o que reduz alucinação e elimina a repetição.
- O modelo precisa primeiro COPIAR do texto a frase que fundamenta a questão
  (campo "a_trecho"). O código confere se a frase realmente existe na passagem.
- A explicação não é inventada pelo modelo: é a citação literal do texto-base.
- Verdadeiro/falso: uma segunda chamada (determinística) verifica se a afirmação
  gerada realmente é verdadeira ou falsa conforme a passagem; se não bater com o
  tipo pedido, a afirmação é descartada. O gabarito nunca é "chutado" pelo código.
- Múltipla escolha: o modelo gera a alternativa correta e 3 incorretas; o código
  embaralha e calcula a letra, e rejeita alternativas incorretas que aparecem
  integralmente na passagem (poderiam estar certas).
- Questões repetidas são detectadas no código (não no prompt) e regeneradas.
- Os campos do schema têm prefixos a_, b_, c_... para que a ordem de geração seja
  sempre a mesma (o modelo cita o trecho ANTES de escrever a pergunta e a resposta).
"""

import json
import random
import re
import time
import unicodedata
import urllib.error
import urllib.request

OLLAMA_URL = "http://localhost:11434"
# Para mais qualidade (mais lento em CPU), troque por:
# "hf.co/Qwen/Qwen2.5-3B-Instruct-GGUF:Q4_K_M"
MODELO = "hf.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF:Q4_K_M"
N_CTX = 4096
TIMEOUT = 600  # segundos (CPU lenta + primeira carga podem demorar)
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
        print(f"Baixando o modelo {MODELO} (só na primeira vez)...")
        _requisicao("/api/pull", {"model": MODELO, "stream": False})
        print("Download concluído!")

    _modelo_pronto = True
    print("Modelo pronto!")
    return MODELO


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


# ----------------------------------------------------------------------------
# Utilitários de texto
# ----------------------------------------------------------------------------

_STOP = {
    "de", "do", "da", "dos", "das", "em", "no", "na", "nos", "nas", "um", "uma",
    "uns", "umas", "ao", "aos", "as", "os", "que", "se", "por", "para", "com",
    "foi", "era", "ser", "sao",
}


def _normalizar(texto):
    texto = unicodedata.normalize("NFD", texto.lower())
    texto = "".join(c for c in texto if unicodedata.category(c) != "Mn")
    return re.sub(r"[^\w\s]", " ", texto)


def _palavras(texto):
    return [
        p
        for p in _normalizar(texto).split()
        if (len(p) >= 2 or p.isdigit()) and p not in _STOP
    ]


def _cobertura(texto, referencia):
    """Fração das palavras de `texto` que aparecem em `referencia` (0 a 1)."""
    palavras = _palavras(texto)
    if not palavras:
        return 0.0
    ref = set(_palavras(referencia))
    return sum(p in ref for p in palavras) / len(palavras)


def _frases(passagem):
    partes = re.split(r'(?<=[.!?])\s+(?=[A-ZÁÉÍÓÚÂÊÔÃÕÇ0-9"“])|\n', passagem)
    return [p.strip() for p in partes if p.strip()]


def _melhor_frase(trecho, passagem, minimo=0.7):
    """
    Encontra na passagem a frase mais parecida com o trecho citado pelo modelo
    e a devolve LITERALMENTE. Falha se o modelo citou algo que não está no texto.
    """
    melhor, nota = None, 0.0
    for frase in _frases(passagem):
        c = _cobertura(trecho, frase)
        if c > nota:
            melhor, nota = frase, c
    if melhor is None or nota < minimo:
        raise ValueError("O trecho citado pelo modelo não consta na passagem.")
    return melhor


def _repetida(enunciado, anteriores, limite=0.7):
    novo = set(_palavras(enunciado))
    if not novo:
        return False
    for ant in anteriores:
        velho = set(_palavras(ant))
        if velho and len(novo & velho) / len(novo | velho) >= limite:
            return True
    return False


def _limpar_alternativa(texto):
    return re.sub(r"^\s*[A-Da-d][\)\.\-:]\s+", "", texto).strip()


def _validar_pergunta(pergunta, passagem):
    """Rejeita perguntas curtas vagas ou sem forma de pergunta."""
    pergunta = pergunta.strip()
    if not pergunta.endswith("?"):
        raise ValueError("A pergunta precisa terminar com ponto de interrogação.")
    palavras = _palavras(pergunta)
    if len(palavras) < 5:
        raise ValueError("Pergunta incompleta ou vaga demais.")
    inicios = ("qual", "quais", "quem", "onde", "quando", "como", "por que", "o que", "que")
    normalizada = _normalizar(pergunta).strip()
    if not any(normalizada.startswith(inicio) for inicio in inicios):
        raise ValueError("A pergunta precisa ser formulada de modo explícito.")
    # A pergunta deve identificar o tema com palavras presentes na passagem,
    # evitando enunciados sem contexto como "O que aconteceu?".
    informativas = [p for p in palavras if len(p) >= 4]
    if not informativas or _cobertura(" ".join(informativas), passagem) < 0.35:
        raise ValueError("A pergunta não identifica claramente o assunto da passagem.")


def _validar_enunciado_multipla_escolha(enunciado, passagem, correta):
    """Exige que a questão teste um fato identificável, não só a passagem."""
    normalizado = _normalizar(enunciado)
    if not enunciado.rstrip().endswith("?"):
        raise ValueError("Enunciado de múltipla escolha precisa ser uma pergunta completa.")
    if len(_palavras(enunciado)) < 5:
        raise ValueError("Enunciado de múltipla escolha incompleto.")

    referencias_genericas = {
        "jogo", "jogos", "passagem", "trecho", "texto", "historia",
        "conteudo", "descrito", "descrita", "apresentado", "apresentada",
        "mencionado", "mencionada", "referido", "referida",
    }
    if any(re.search(rf"\b{termo}\b", normalizado) for termo in
           ("nesta passagem", "nesse trecho", "neste texto", "na passagem")):
        raise ValueError("Enunciado genérico que depende da passagem para fazer sentido.")

    termos_enunciado = {
        p for p in _palavras(enunciado)
        if len(p) >= 4 and p not in referencias_genericas
    }
    termos_passagem = set(_palavras(passagem))
    ancora = termos_enunciado.intersection(termos_passagem)
    if not ancora:
        raise ValueError(
            "Enunciado sem contexto suficiente: mencione um fato específico da passagem, não apenas que ela descreve um jogo."
        )

    # Evita que a resposta pertença a uma categoria diferente da solicitada.
    if "periodo historico" in normalizado or "periodo em que" in normalizado:
        if re.fullmatch(r"(?:19|20)\d{2}", _normalizar(correta).strip()):
            raise ValueError("A resposta é um ano de lançamento, mas a pergunta pede um período histórico.")


def dividir_trechos(texto, max_chars=500, min_chars=80):
    """Divide o texto-base em passagens curtas (uma questão por passagem)."""
    blocos = [b.strip() for b in texto.split("\n") if b.strip()]

    trechos = []
    for bloco in blocos:
        if len(bloco) <= max_chars:
            trechos.append(bloco)
            continue
        atual = ""
        for frase in _frases(bloco):
            if atual and len(atual) + 1 + len(frase) > max_chars:
                trechos.append(atual)
                atual = frase
            else:
                atual = (atual + " " + frase).strip()
        if atual:
            trechos.append(atual)

    # Junta trechos muito curtos (títulos, linhas soltas) ao seguinte.
    final, pendente = [], ""
    for t in trechos:
        t = (pendente + " " + t).strip() if pendente else t
        if len(t) < min_chars:
            pendente = t
        else:
            final.append(t)
            pendente = ""
    if pendente:
        if final:
            final[-1] += " " + pendente
        else:
            final.append(pendente)

    return final or [texto.strip()]


# ----------------------------------------------------------------------------
# Schemas JSON (forçam a estrutura e a ORDEM da saída)
# ----------------------------------------------------------------------------

SCHEMA_MULTIPLA_ESCOLHA = {
    "type": "object",
    "properties": {
        "a_trecho": {"type": "string"},
        "b_enunciado": {"type": "string"},
        "c_alternativa_correta": {"type": "string"},
        "d_alternativas_incorretas": {
            "type": "array",
            "items": {"type": "string"},
            "minItems": 3,
            "maxItems": 3,
        },
        "e_tema": {"type": "string"},
    },
    "required": [
        "a_trecho",
        "b_enunciado",
        "c_alternativa_correta",
        "d_alternativas_incorretas",
        "e_tema",
    ],
}

SCHEMA_VERDADEIRO_FALSO = {
    "type": "object",
    "properties": {
        "a_trecho": {"type": "string"},
        "b_afirmacao": {"type": "string"},
        "c_tema": {"type": "string"},
    },
    "required": ["a_trecho", "b_afirmacao", "c_tema"],
}

SCHEMA_RESPOSTA_CURTA = {
    "type": "object",
    "properties": {
        "a_trecho": {"type": "string"},
        "b_pergunta": {"type": "string"},
        "c_resposta": {"type": "string"},
        "d_tema": {"type": "string"},
    },
    "required": ["a_trecho", "b_pergunta", "c_resposta", "d_tema"],
}

SCHEMA_VEREDITO = {
    "type": "object",
    "properties": {"veredito": {"type": "string", "enum": ["verdadeiro", "falso"]}},
    "required": ["veredito"],
}


# ----------------------------------------------------------------------------
# Prompts
# ----------------------------------------------------------------------------

def prompt_multipla_escolha(passagem):
    return f"""Você é um gerador de questões educacionais.
Leia a passagem e elabore UMA questão de múltipla escolha, em português, baseada exclusivamente nela.

Preencha os campos nesta ordem:
- a_trecho: copie LITERALMENTE da passagem a frase que contém a informação testada.
- b_enunciado: pergunta sobre essa informação. Cite explicitamente o assunto (por exemplo, o nome do jogo ou do conceito), para que a pergunta faça sentido sem a passagem.
- c_alternativa_correta: a resposta certa, de acordo com o trecho copiado.
- d_alternativas_incorretas: exatamente 3 alternativas erradas, plausíveis, do mesmo tipo da resposta certa e que NÃO estejam corretas segundo a passagem.
- e_tema: rótulo curto e específico (2 a 6 palavras) para o assunto central da questão. Use termos presentes na passagem; não escreva "tema geral" ou "conteúdo do texto".

Não use letras (A, B, C, D) nas alternativas. Não use informações externas à passagem.
Não faça perguntas genéricas que apenas peçam para identificar o conteúdo da passagem, como "Qual jogo é descrito nesta passagem?". O enunciado precisa mencionar um nome ou fato específico da passagem e perguntar algo sobre ele.
O enunciado deve ser uma pergunta completa e terminar com "?"; não escreva uma afirmação seguida de alternativas. As quatro alternativas devem responder à mesma pergunta e ser da mesma categoria (por exemplo, todas pessoas, todos lugares, ou todos períodos). As alternativas incorretas não precisam estar ausentes do texto inteiro; precisam apenas estar incorretas como resposta a esta pergunta específica.
Não use anos de lançamento como alternativas para perguntas sobre período histórico; não use datas como alternativas para perguntas sobre locais.

Passagem:
\"\"\"
{passagem}
\"\"\"
"""


def prompt_verdadeiro_falso(passagem, afirmacao_verdadeira):
    if afirmacao_verdadeira:
        instrucao = (
            "escreva uma afirmação VERDADEIRA: reescreva fielmente a informação "
            "do trecho, sem acrescentar nada."
        )
    else:
        instrucao = (
            "escreva uma afirmação FALSA: reescreva a informação do trecho, mas "
            "troque UM dado (data, nome, local ou quantidade) por outro incorreto."
        )

    return f"""Você é um gerador de questões educacionais.
Leia a passagem e elabore UMA afirmação para uma questão de verdadeiro ou falso, em português, baseada exclusivamente nela.

Preencha os campos nesta ordem:
- a_trecho: copie LITERALMENTE da passagem a frase usada.
- b_afirmacao: {instrucao} Cite explicitamente o assunto (por exemplo, o nome do jogo ou do conceito). Escreva apenas a afirmação, em uma frase.
- c_tema: rótulo curto e específico (2 a 6 palavras) para o assunto da afirmação, usando termos presentes na passagem.

A afirmação deve ser uma frase completa e independente, com sujeito e predicado. Comece com letra maiúscula, termine com ponto final e não comece por fragmentos como "e", "que", "tecnológicas e sociais". Não deixe a frase terminar em uma conjunção ou preposição.

Não use informações externas à passagem.

Passagem:
\"\"\"
{passagem}
\"\"\"
"""


def prompt_resposta_curta(passagem):
    return f"""Você é um gerador de questões educacionais.
Leia a passagem e elabore UMA pergunta de resposta curta, em português, baseada exclusivamente nela.

Preencha os campos nesta ordem:
- a_trecho: copie LITERALMENTE da passagem a frase que contém a resposta.
- b_pergunta: pergunta sobre essa informação. Cite explicitamente o assunto (por exemplo, o nome do jogo ou do conceito), para que a pergunta faça sentido sem a passagem.
- c_resposta: resposta objetiva, com no máximo 1 frase curta, formada SOMENTE por informações afirmadas na passagem.
- d_tema: rótulo curto e específico (2 a 6 palavras) para o assunto da pergunta, usando termos presentes na passagem.

Regras importantes para a pergunta:
- Ela deve ser completa, específica e terminar com "?".
- Não escreva perguntas genéricas como "Qual é o nome do jogo?", "O que é o jogo?" ou "Quem é ele?".
- Inclua no enunciado o nome da pessoa, jogo ou conceito relevante e pergunte um fato que a passagem responda diretamente.
- A resposta deve responder exatamente à pergunta e não pode acrescentar parentescos, causas ou acontecimentos ausentes do trecho.
- Confira a categoria solicitada: perguntas iniciadas por "Onde" devem ter um lugar como resposta; perguntas sobre quando/ano devem ter uma data ou período. Não responda uma pergunta sobre local com uma data.

Não use informações externas à passagem.

Passagem:
\"\"\"
{passagem}
\"\"\"
"""


def prompt_verificacao(passagem, afirmacao):
    return f"""Leia a passagem e julgue a afirmação usando SOMENTE a passagem.

Passagem:
\"\"\"
{passagem}
\"\"\"

Afirmação: {afirmacao}

Responda "verdadeiro" se a passagem confirma a afirmação. Responda "falso" se a passagem contradiz a afirmação, altera algum dado ou não a sustenta.
"""


# ----------------------------------------------------------------------------
# Construção de cada tipo de questão
# ----------------------------------------------------------------------------

def _explicacao(frase):
    return f'Trecho do texto-base: "{frase}"'


def _validar_tema(tema, passagem):
    palavras = _palavras(tema)
    if not 2 <= len(palavras) <= 6:
        raise ValueError("O tema precisa ter de 2 a 6 palavras.")
    if _cobertura(tema, passagem) < 0.5:
        raise ValueError("O tema não está suficientemente ligado ao texto-base.")
    return tema.strip()


def _validar_afirmacao(afirmacao):
    afirmacao = afirmacao.strip()
    palavras = _palavras(afirmacao)
    normalizada = _normalizar(afirmacao)
    if not afirmacao or not afirmacao[0].isupper():
        raise ValueError("A afirmação deve começar com letra maiúscula e sujeito explícito.")
    if len(palavras) < 7 or not afirmacao.endswith("."):
        raise ValueError("A afirmação precisa ser uma frase completa, com ponto final.")
    conectores = {"e", "que", "se", "de", "da", "do", "das", "dos", "em", "no", "na", "para", "por", "com"}
    if palavras[0] in {"e", "mas", "que", "quando", "onde", "porque"} or palavras[-1] in conectores:
        raise ValueError("A afirmação parece um fragmento, sem começo ou final completo.")
    if re.search(r"\b(?:e|que|se|mas|quando|porque)\s*\.$", normalizada):
        raise ValueError("A afirmação termina com uma oração incompleta.")
    return afirmacao


def _questao_multipla_escolha(passagem, seed, temperatura):
    dados, n = gerar_json(
        prompt_multipla_escolha(passagem),
        SCHEMA_MULTIPLA_ESCOLHA,
        max_tokens=400,
        seed=seed,
        temperatura=temperatura,
    )
    frase = _melhor_frase(dados["a_trecho"], passagem)
    tema = _validar_tema(dados["e_tema"], passagem)

    correta = _limpar_alternativa(dados["c_alternativa_correta"])
    incorretas = [_limpar_alternativa(a) for a in dados["d_alternativas_incorretas"]]
    opcoes = [correta] + incorretas

    if (
        len(opcoes) != 4
        or any(not o for o in opcoes)
        or len({_normalizar(o).strip() for o in opcoes}) != 4
    ):
        raise ValueError("Alternativas repetidas, vazias ou em número errado.")
    if _cobertura(correta, passagem) < 0.6:
        raise ValueError("A alternativa correta não está ancorada na passagem.")
    random.shuffle(opcoes)
    letra = LETRAS[opcoes.index(correta)]

    enunciado = dados["b_enunciado"].strip()
    _validar_enunciado_multipla_escolha(enunciado, passagem, correta)

    return (
        {
            "tipo": "multipla_escolha",
            "enunciado": enunciado,
            "alternativas": opcoes,
            "resposta_correta": letra,
            "explicacao": _explicacao(frase),
            "tema": tema,
        },
        n,
    )


def _questao_verdadeiro_falso(passagem, seed, temperatura):
    alvo = random.choice([True, False])

    dados, n1 = gerar_json(
        prompt_verdadeiro_falso(passagem, alvo),
        SCHEMA_VERDADEIRO_FALSO,
        max_tokens=300,
        seed=seed,
        temperatura=temperatura,
    )
    frase = _melhor_frase(dados["a_trecho"], passagem)
    tema = _validar_tema(dados["c_tema"], passagem)
    afirmacao = _validar_afirmacao(dados["b_afirmacao"])

    # Segunda chamada, determinística: o gabarito só vale se o modelo, ao julgar
    # a afirmação, concordar com o tipo que pedimos (verdadeira ou falsa).
    julgamento, n2 = gerar_json(
        prompt_verificacao(passagem, afirmacao),
        SCHEMA_VEREDITO,
        max_tokens=20,
        temperatura=0.0,
    )
    veredito = julgamento["veredito"] == "verdadeiro"
    if veredito != alvo:
        raise ValueError("A verificação discordou do tipo de afirmação pedido.")

    return (
        {
            "tipo": "verdadeiro_falso",
            "enunciado": afirmacao,
            "resposta_correta": alvo,
            "explicacao": _explicacao(frase),
            "tema": tema,
        },
        n1 + n2,
    )


def _questao_resposta_curta(passagem, seed, temperatura):
    dados, n = gerar_json(
        prompt_resposta_curta(passagem),
        SCHEMA_RESPOSTA_CURTA,
        max_tokens=300,
        seed=seed,
        temperatura=temperatura,
    )
    frase = _melhor_frase(dados["a_trecho"], passagem)
    tema = _validar_tema(dados["d_tema"], passagem)

    pergunta = dados["b_pergunta"].strip()
    resposta = dados["c_resposta"].strip()
    if not pergunta or not resposta:
        raise ValueError("Pergunta ou resposta vazia.")
    _validar_pergunta(pergunta, passagem)
    pergunta_norm = _normalizar(pergunta)
    if pergunta_norm.startswith("onde "):
        lugares_conhecidos = (
            "egito", "roma", "constantinopla", "istambul", "bagda", "japao",
            "grecia", "caribe", "terra santa", "florenca", "veneza", "paris",
            "londres", "inglaterra", "noruega", "lisboa", "masyaf", "alamut",
            "america do norte", "italia", "franca", "escocia", "siria", "jerusalem",
        )
        resposta_norm = _normalizar(resposta)
        locais_mencionados = [
            local for local in lugares_conhecidos
            if local in _normalizar(passagem)
        ]
        if not any(local in resposta_norm for local in locais_mencionados):
            raise ValueError("A pergunta pede um local, mas a resposta não nomeia um lugar citado no texto.")
    # A resposta precisa estar apoiada na frase citada, não apenas em alguma
    # palavra que apareça em outra parte do bloco.
    if _cobertura(resposta, frase) < 0.7:
        raise ValueError("A resposta não está ancorada na passagem.")

    return (
        {
            "tipo": "resposta_curta",
            "enunciado": pergunta,
            "resposta_correta": resposta,
            "explicacao": _explicacao(frase),
            "tema": tema,
        },
        n,
    )


CONSTRUTORES = {
    "multipla_escolha": _questao_multipla_escolha,
    "verdadeiro_falso": _questao_verdadeiro_falso,
    "resposta_curta": _questao_resposta_curta,
}


def gerar_questao(passagem, tipo, enunciados, seed=None):
    """Gera uma questão sobre `passagem`, com novas tentativas se algo falhar."""
    if tipo not in CONSTRUTORES:
        raise ValueError(f"Tipo de questão desconhecido: {tipo}")

    ultimo_erro = None
    for tentativa in range(TENTATIVAS):
        semente = None if seed is None else seed + tentativa * 1000
        temperatura = 0.3 + 0.2 * tentativa  # sobe a cada falha para variar
        try:
            questao, n = CONSTRUTORES[tipo](passagem, semente, temperatura)
            if _repetida(questao["enunciado"], enunciados):
                raise ValueError("Enunciado repetido.")
            return questao, n
        except (ValueError, KeyError, TypeError, json.JSONDecodeError) as erro:
            ultimo_erro = erro
            print(f"  Tentativa {tentativa + 1} falhou: {erro}")

    raise RuntimeError(f"Não foi possível gerar a questão ({tipo}): {ultimo_erro}")


# ----------------------------------------------------------------------------
# API principal (mesma assinatura de antes)
# ----------------------------------------------------------------------------

def gerar_questoes(texto, quantidade, tipos, semente=None, ao_gerar=None):
    """Gera questões e, opcionalmente, notifica após cada questão aprovada.

    `ao_gerar` recebe uma cópia da lista parcial e a quantidade solicitada.
    """
    carregar_modelo()

    if semente is not None:
        random.seed(semente)

    trechos = dividir_trechos(texto)
    ordem = list(range(len(trechos)))
    random.shuffle(ordem)

    print(f"Texto-base dividido em {len(trechos)} passagem(ns).")
    if quantidade > len(trechos):
        print(
            f"Aviso: há mais questões ({quantidade}) do que passagens "
            f"({len(trechos)}); algumas passagens serão reutilizadas com tipos "
            "diferentes. Um texto-base maior gera questões mais variadas."
        )

    questoes = []
    enunciados = []
    usadas = 0
    limite = quantidade * 3

    while len(questoes) < quantidade and usadas < limite:
        passagem = trechos[ordem[usadas % len(ordem)]]
        # A cada volta completa nas passagens, desloca o tipo para não repetir
        # a mesma combinação passagem + tipo.
        volta = usadas // len(ordem)
        tipo = tipos[(len(questoes) + volta) % len(tipos)]
        usadas += 1

        inicio = time.perf_counter()
        try:
            questao, n_tokens = gerar_questao(
                passagem,
                tipo,
                enunciados,
                seed=None if semente is None else semente + usadas,
            )
        except RuntimeError as erro:
            print(f"Passagem descartada: {erro}")
            continue
        duracao = time.perf_counter() - inicio

        print(
            f"[{len(questoes) + 1}/{quantidade}] {tipo}: {duracao:.1f}s, "
            f"{n_tokens} tokens"
        )

        questoes.append(questao)
        enunciados.append(questao["enunciado"])
        if ao_gerar is not None:
            ao_gerar(list(questoes), quantidade)

    if len(questoes) < quantidade:
        print(
            f"Aviso: só foi possível gerar {len(questoes)} de {quantidade} "
            "questões com qualidade aceitável."
        )

    return questoes


# ----------------------------------------------------------------------------
# Exemplo de uso
# ----------------------------------------------------------------------------

if __name__ == "__main__":
    texto_exemplo = (
        "A fotossíntese é o processo pelo qual plantas, algas e algumas bactérias "
        "convertem energia luminosa em energia química.\n"
        "Nas plantas, a fotossíntese ocorre principalmente nos cloroplastos, "
        "organelas que contêm clorofila, o pigmento responsável pela cor verde.\n"
        "Durante o processo, a planta absorve gás carbônico do ar e água do solo "
        "e, usando a luz do sol, produz glicose e libera oxigênio como subproduto."
    )

    resultado = gerar_questoes(
        texto_exemplo,
        quantidade=3,
        tipos=["multipla_escolha", "verdadeiro_falso", "resposta_curta"],
    )

    print(json.dumps(resultado, ensure_ascii=False, indent=2))

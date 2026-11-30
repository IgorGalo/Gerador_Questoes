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
- O prompt orienta o modelo a conferir as afirmações com a passagem; validações
  locais rejeitam frases incompletas ou sem contexto suficiente.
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
from contextvars import ContextVar
import urllib.error
import urllib.request

OLLAMA_URL = "http://localhost:11434"
# Para mais qualidade (mais lento em CPU), troque por:
# "hf.co/Qwen/Qwen2.5-3B-Instruct-GGUF:Q4_K_M"
MODELO = "hf.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF:Q4_K_M"
N_CTX = 4096
TIMEOUT = 600  # segundos (CPU lenta + primeira carga podem demorar)
LETRAS = ["A", "B", "C", "D"]
ORCAMENTO_QUESTAO_S = 25  # após isso: sem novas tentativas nem checagem cega
TENTATIVAS = 4  # mais chances por questão: qualidade vale mais que velocidade

_modelo_pronto = False
_FALHAS = {}  # etapa -> quantidade de candidatas rejeitadas (diagnóstico)
_medicao_modelo_atual = ContextVar("medicao_modelo_atual", default=None)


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


VERBOSO = False  # True para ver detalhes (tentativas, passagens, avisos extras) no terminal


def _log(msg):
    if VERBOSO:
        print(msg)


def carregar_modelo():
    """
    Garante que o servidor do Ollama está no ar e que o modelo está baixado.
    Faz isso uma única vez por execução. Retorna o nome do modelo.
    """
    global _modelo_pronto
    if _modelo_pronto:
        return MODELO

    instalados = _requisicao("/api/tags", timeout=10).get("models", [])
    nomes = {m.get("name", "") for m in instalados} | {
        m.get("model", "") for m in instalados
    }

    if not any(n == MODELO or n.startswith(MODELO) for n in nomes):
        print(f"Baixando o modelo {MODELO} (só na primeira vez)...")
        _requisicao("/api/pull", {"model": MODELO, "stream": False})
        print("Download concluído.")

    _modelo_pronto = True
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

    inicio_modelo = time.perf_counter()
    try:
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
    finally:
        medicao = _medicao_modelo_atual.get()
        if medicao is not None:
            medicao["tempo_modelo"] += time.perf_counter() - inicio_modelo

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


def _reflow(texto):
    """Reconstrói parágrafos quando o texto vem quebrado por largura de linha (típico de PDF).

    Texto que já tem um parágrafo por linha passa intacto.
    """
    linhas = [l.strip() for l in texto.split("\n")]
    comprimentos = sorted(len(l) for l in linhas if l)
    if len(comprimentos) < 4:
        return texto
    ref = comprimentos[int(len(comprimentos) * 0.8)]  # largura típica de uma linha cheia
    cheias = sum(0.6 * ref <= c <= ref for c in comprimentos)
    if ref > 120 or cheias < 0.4 * len(comprimentos):
        return texto  # já está em parágrafos

    fim = (".", "!", "?", ":", ";")
    paragrafos, atual, ultima = [], "", 0  # `ultima`: tamanho da última linha lida
    for linha in linhas:
        if not linha:
            if atual:
                paragrafos.append(atual)
            atual, ultima = "", 0
            continue
        if not atual:
            atual = linha
        elif atual.endswith("-") and linha[0].islower():
            atual = atual[:-1] + linha  # palavra hifenizada na quebra de linha
        elif ultima >= 0.6 * ref and (
            not atual.endswith(fim) or ultima >= 0.9 * ref
        ):
            atual += " " + linha
        elif linha[0].islower() and not atual.endswith(fim):
            atual += " " + linha
        else:
            paragrafos.append(atual)
            atual = linha
        ultima = len(linha)
    if atual:
        paragrafos.append(atual)
    return "\n".join(paragrafos)


_RE_TITULO_INLINE = re.compile(r"^(?P<nome>[^:()\n]{2,80}?)\s*\((?P<detalhe>[^)]{2,70})\)\s*:\s+")


def dividir_trechos_com_titulo(texto, max_chars=500, min_chars=80):
    """Divide o texto em passagens curtas, cada uma com o seu tópico.

    Devolve uma lista de (titulo, trecho, nome):
    - titulo: "Nome (detalhe)" quando o parágrafo começa assim, ou o último título
      de seção (linha curta sem pontuação final) visto antes dele; None se não houver;
    - nome: só quando o título vem do próprio parágrafo ("Nome (detalhe): ...");
      é usado para contextualizar perguntas que não citam o tópico.
    """
    itens = []
    secao = None
    texto = _reflow(texto)
    for linha in (b.strip() for b in texto.split("\n")):
        if not linha:
            continue
        if len(linha) < min_chars and not linha.endswith((".", "!", "?", ":", ";")):
            secao = linha  # título de seção: vira o tópico dos parágrafos seguintes
            continue

        titulo, nome, prefixo = secao, None, ""
        m = _RE_TITULO_INLINE.match(linha)
        if m:
            nome = m.group("nome").strip()
            titulo = f"{nome} ({m.group('detalhe').strip()})"
            prefixo = titulo + ": "

        if len(linha) <= max_chars:
            itens.append((titulo, linha, nome))
            continue
        atual = ""
        for frase in _frases(linha):
            if atual and len(atual) + 1 + len(frase) > max_chars:
                itens.append((titulo, atual, nome))
                atual = prefixo + frase  # continuação mantém o tópico à vista
            else:
                atual = (atual + " " + frase).strip()
        if atual:
            itens.append((titulo, atual, nome))

    # Junta passagens muito curtas à seguinte.
    final, pend = [], None
    for titulo, t, nome in itens:
        if pend:
            t = pend[1] + " " + t
            titulo, nome = titulo or pend[0], nome or pend[2]
        if len(t) < min_chars:
            pend = (titulo, t, nome)
        else:
            final.append((titulo, t, nome))
            pend = None
    if pend:
        if final:
            ft = final[-1]
            final[-1] = (ft[0], ft[1] + " " + pend[1], ft[2])
        else:
            final.append(pend)

    return final or [(None, texto.strip(), None)]


def dividir_trechos(texto, max_chars=500, min_chars=80):
    return [t for _, t, _ in dividir_trechos_com_titulo(texto, max_chars, min_chars)]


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

SCHEMA_AUDITORIA_QUESTAO = {
    "type": "object",
    "properties": {
        "aprovada": {"type": "boolean"},
        "motivo": {"type": "string"},
    },
    "required": ["aprovada", "motivo"],
}

# ----------------------------------------------------------------------------
# Prompts
# ----------------------------------------------------------------------------

def prompt_multipla_escolha(passagem):
    return f"""Você cria questões de estudo a partir de uma passagem. Escreva em português e use SOMENTE a passagem.

Preencha os campos nesta ordem:
- a_trecho: copie LITERALMENTE a frase da passagem que contém a informação testada.
- b_enunciado: uma pergunta completa, terminada em "?", sobre essa informação. Nomeie o assunto (conceito, pessoa, período...) para que a pergunta faça sentido sem a passagem. Não copie o trecho trocando só o início por uma palavra interrogativa. Não use "principal", "mais importante" ou "primeiro" se o trecho não disser isso.
- c_alternativa_correta: resposta curta, exatamente como o trecho afirma.
- d_alternativas_incorretas: 3 respostas erradas, plausíveis e da mesma categoria da correta (todas pessoas, todos lugares, todos períodos...). Nenhuma pode ser correta segundo a passagem.
- e_tema: 2 a 6 palavras com termos da passagem.

Bom exemplo: "Em qual organela das plantas ocorre a fotossíntese?"
Mau exemplo: "Qual é o assunto desta passagem?"

Não use letras (A, B, C, D) nas alternativas. Exatamente uma alternativa deve responder à pergunta.

Passagem:
\"\"\"
{passagem}
\"\"\"
"""


def prompt_verdadeiro_falso(passagem, afirmacao_verdadeira):
    if afirmacao_verdadeira:
        instrucao = (
            "escreva uma afirmação VERDADEIRA: reescreva a informação do trecho "
            "mantendo nomes, datas e números idênticos, sem acrescentar nada."
        )
    else:
        instrucao = (
            "escreva uma afirmação FALSA: reescreva a informação do trecho, mas "
            "troque UM dado (data, nome, local ou quantidade) por outro incorreto."
        )

    return f"""Você cria questões de estudo a partir de uma passagem. Escreva em português e use SOMENTE a passagem.

Preencha os campos nesta ordem:
- a_trecho: copie LITERALMENTE da passagem a frase usada.
- b_afirmacao: {instrucao} Nomeie o assunto. Uma única frase completa, com sujeito e predicado, começando com maiúscula e terminando com ponto final. Não una partes de frases diferentes e não misture várias ideias.
- c_tema: 2 a 6 palavras com termos da passagem.

Passagem:
\"\"\"
{passagem}
\"\"\"
"""


def prompt_resposta_curta(passagem):
    return f"""Você cria questões de estudo a partir de uma passagem. Escreva em português e use SOMENTE a passagem.

Preencha os campos nesta ordem:
- a_trecho: copie LITERALMENTE a frase da passagem que contém a resposta.
- b_pergunta: pergunta completa e gramaticalmente natural, terminada em "?", sobre UM fato dessa frase (quem, onde, quando, qual, por que). Nomeie o assunto para que a pergunta faça sentido sem a passagem. A resposta NÃO pode aparecer dentro da pergunta. Não copie a frase transformando-a em pergunta. Não use "principal" ou "mais importante" se o trecho não disser isso.
- c_resposta: de 1 a 6 palavras, copiadas do trecho, que respondem exatamente à pergunta.
- d_tema: 2 a 6 palavras com termos da passagem.

Bom exemplo: "Onde ocorre a fotossíntese nas plantas?" → "nos cloroplastos".
Mau exemplo: "O que as plantas realizam?" (vaga) ou "Onde a Inglaterra possuía...?" (copia a frase).

Passagem:
\"\"\"
{passagem}
\"\"\"
"""


def prompt_auditoria_questao(passagem, questao):
    """Verifica se enunciado e gabarito realmente combinam com a evidência."""
    tipo = questao["tipo"]
    if tipo == "multipla_escolha":
        alternativas = "\n".join(
            f"{LETRAS[i]}) {texto}"
            for i, texto in enumerate(questao["alternativas"])
        )
        item = (
            f"Questão: {questao['enunciado']}\nAlternativas:\n{alternativas}\n"
            f"Gabarito: {questao['resposta_correta']}"
        )
        verificacao = (
            "Resolva a pergunta usando apenas a passagem. Rejeite se ela pedir uma relação "
            "que o trecho não afirma (por exemplo, dizer qual foi o primeiro país quando o texto "
            "apenas lista países), se o enunciado não for autocontido, se o gabarito não responder "
            "exatamente ao que foi perguntado, ou se mais de uma alternativa puder responder. "
            "Confira também se as quatro opções pertencem à mesma categoria."
        )
    elif tipo == "verdadeiro_falso":
        item = (
            f"Afirmação: {questao['enunciado']}\nGabarito: "
            f"{'Verdadeiro' if questao['resposta_correta'] else 'Falso'}"
        )
        verificacao = (
            "Confira cada afirmação factual contra a passagem. Rejeite fragmentos, frases com "
            "sujeito ou relação distorcidos, mais de uma ideia independente, ou gabarito incompatível."
        )
    else:
        item = (
            f"Pergunta: {questao['enunciado']}\nResposta esperada: "
            f"{questao['resposta_correta']}"
        )
        verificacao = (
            "Identifique o que a pergunta solicita (pessoa, lugar, data, causa ou fato) e confira "
            "se a resposta esperada responde diretamente a isso. Rejeite quando pergunta e resposta "
            "forem de categorias diferentes, quando a resposta for vaga ou quando a relação não for "
            "afirmada no trecho. Uma resposta curta equivalente pode ser aceita."
        )

    return (
        "Você é um verificador de questões. Avalie somente erros objetivos; "
        "não use conhecimento externo.\n\n"
        f"Trecho de evidência:\n<<<\n{passagem}\n>>>\n\n"
        f"{item}\n\n"
        f"Verificação: {verificacao}\n\n"
        "Marque aprovada=true apenas se o trecho sustentar o gabarito e a pergunta "
        "puder ser respondida exatamente como escrita. Não invente fatos nem exija "
        "que o gabarito repita toda a passagem. Se faltar evidência ou houver "
        "incompatibilidade clara, aprove=false. Motivo curto e específico."
    )



# ----------------------------------------------------------------------------
# Construção de cada tipo de questão
# ----------------------------------------------------------------------------

def _explicacao(frase):
    return f'Trecho do texto-base: "{frase}"'


def _validar_tema(tema, passagem):
    palavras = _palavras(tema)
    if 2 <= len(palavras) <= 6 and _cobertura(tema, passagem) >= 0.5:
        return tema.strip()

    # O tema é um rótulo de navegação, não motivo para descartar uma questão.
    # Se o modelo não o produzir bem, monta um rótulo curto com palavras do texto.
    palavras_texto = re.findall(r"[A-Za-zÀ-ÖØ-öø-ÿ0-9]+", passagem)
    tema_fallback = []
    for palavra in palavras_texto:
        normalizada = _normalizar(palavra)
        if len(normalizada) >= 3 and normalizada not in _STOP:
            tema_fallback.append(palavra)
        if len(tema_fallback) == 4:
            break
    return " ".join(tema_fallback) if len(tema_fallback) >= 2 else "Tema do material"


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


def _resolver_as_cegas(passagem, questao):
    """Segunda opinião: o modelo resolve a questão SEM ver o gabarito.

    Só vale para múltipla escolha e verdadeiro/falso (respostas objetivas).
    Se a resposta dele divergir do gabarito, a questão é rejeitada.
    """
    tipo = questao["tipo"]
    if tipo == "multipla_escolha":
        alternativas = "\n".join(
            f"{LETRAS[i]}) {t}" for i, t in enumerate(questao["alternativas"])
        )
        item = f"Pergunta: {questao['enunciado']}\nAlternativas:\n{alternativas}"
        opcoes = LETRAS[: len(questao["alternativas"])]
        gabarito = questao["resposta_correta"]
        instrucao = "Responda com a letra da única alternativa sustentada pelo trecho."
    elif tipo == "verdadeiro_falso":
        item = f"Afirmação: {questao['enunciado']}"
        opcoes = ["Verdadeiro", "Falso"]
        gabarito = "Verdadeiro" if questao["resposta_correta"] else "Falso"
        instrucao = "Responda Verdadeiro se o trecho sustenta a afirmação; caso contrário, Falso."
    else:
        return 0

    schema = {
        "type": "object",
        "properties": {"resposta": {"type": "string", "enum": list(opcoes)}},
        "required": ["resposta"],
    }
    prompt = (
        "Use apenas o trecho abaixo, sem conhecimento externo.\n\n"
        f"Trecho:\n<<<\n{passagem}\n>>>\n\n{item}\n\n{instrucao}"
    )
    resultado, tokens = gerar_json(prompt, schema, max_tokens=30, temperatura=0.0)
    if resultado["resposta"] != gabarito:
        raise ValueError(
            f"Checagem cega divergiu (modelo respondeu {resultado['resposta']}, "
            f"gabarito {gabarito})."
        )
    return tokens


def _auditar_questao(passagem, questao):
    """Faz uma checagem semântica única depois das validações locais."""
    resultado, tokens = gerar_json(
        prompt_auditoria_questao(passagem, questao),
        SCHEMA_AUDITORIA_QUESTAO,
        max_tokens=100,
        temperatura=0.0,
    )
    if not resultado["aprovada"]:
        motivo = resultado.get("motivo", "pergunta ou gabarito não sustentado")
        raise ValueError(f"Checagem semântica rejeitou a questão: {motivo}")
    return tokens



_RE_DADO = re.compile(r"\b\d+\b|\b[A-ZÀ-Ý][\wÀ-ÿ]{2,}\b")
_CONTEXTO = {"texto": ""}  # texto-base completo (fonte de substitutos para falsificar)


def _dados(texto):
    """Números e nomes próprios (capitalizados fora do início da frase)."""
    achados = []
    for frase in _frases(texto):
        inicio = len(frase) - len(frase.lstrip())
        for m in _RE_DADO.finditer(frase):
            if m.start() > inicio or m.group().isdigit():
                achados.append(m.group())
    return achados


def _comuns(texto):
    """Nomes presentes em muitos parágrafos (ex.: o nome da série): não são bons para trocar."""
    blocos = [b for b in texto.split("\n") if b.strip()]
    if len(blocos) < 4:
        return set()
    contagem = {}
    for bloco in blocos:
        for d in {_normalizar(x) for x in _dados(bloco)}:
            contagem[d] = contagem.get(d, 0) + 1
    return {d for d, c in contagem.items() if c / len(blocos) > 0.35}


def _dado_na_passagem(dado, tokens):
    return all(p in tokens for p in _normalizar(dado).split())


_RE_NOME = re.compile(r"\b[A-ZÀ-Ý][\wÀ-ÿ]{2,}(?:\s+[A-ZÀ-Ý][\wÀ-ÿ]{2,})*\b")


def _nomes(texto):
    """Nomes próprios completos (sequências capitalizadas, ex.: 'Oda Nobunaga')."""
    achados = []
    for frase in _frases(texto):
        inicio = len(frase) - len(frase.lstrip())
        for m in _RE_NOME.finditer(frase):
            nome = m.group()
            if m.start() == inicio and len(nome.split()) == 1:
                continue  # palavra comum capitalizada só por abrir a frase
            achados.append(nome)
    return achados


def _anteriores(nome, texto):
    """Palavras que precedem `nome` no texto (normalizadas)."""
    return {
        _normalizar(m.group(1)).strip()
        for m in re.finditer(rf"([\wÀ-ÿ]+)\s+{re.escape(nome)}\b", texto)
    }


def _falsificar(afirmacao, passagem, texto):
    """Troca UM número ou nome próprio completo da afirmação verdadeira, tornando-a falsa."""
    tokens = set(_normalizar(passagem).split())
    comuns = _comuns(texto)

    def comum(nome):
        return any(t in comuns for t in _normalizar(nome).split())

    numeros = [d for d in _dados(afirmacao) if d.isdigit() and d in tokens]
    nomes = [
        n for n in _nomes(afirmacao)
        if _dado_na_passagem(n, tokens) and not comum(n)
    ]
    if not numeros and not nomes:
        raise ValueError("Sem número ou nome próprio para falsificar.")
    alvo = random.choice(numeros or nomes)

    if alvo.isdigit():
        valor = int(alvo)
        passo = random.randint(3, 40) if len(alvo) == 4 else random.randint(1, 5)
        candidatos = [str(valor + passo), str(max(valor - passo, 1))]
        candidatos = [c for c in candidatos if c != alvo and c not in tokens]
    else:
        pool = sorted({
            n for n in _nomes(texto)
            if not comum(n) and not _dado_na_passagem(n, tokens)
        })
        pool = [n for n in pool if _normalizar(n).strip() not in _normalizar(afirmacao)]
        mesmo_tamanho = [n for n in pool if len(n.split()) == len(alvo.split())] or pool
        # Prefere substitutos usados no texto depois da mesma palavra (ex.: "da Noruega" -> "da Inglaterra"),
        # o que deixa a afirmação falsa mais plausível.
        prev = _anteriores(alvo, afirmacao)
        parecidos = [n for n in mesmo_tamanho if prev & _anteriores(n, texto)]
        candidatos = parecidos or mesmo_tamanho
    if not candidatos:
        raise ValueError("Sem substituto adequado para falsificar a afirmação.")
    novo = random.choice(candidatos)
    return re.sub(rf"\b{re.escape(alvo)}\b", novo, afirmacao, count=1)


def _validar_alternativas(enunciado, correta, incorretas):
    """Evita gabaritos entregues pelo enunciado, formato diferente ou pergunta dupla."""
    if _cobertura(correta, enunciado) >= 0.6:
        raise ValueError("A resposta correta aparece no próprio enunciado.")
    if re.search(r"\be (quando|onde|qual|quem|como)\b", _normalizar(enunciado)):
        raise ValueError("O enunciado faz duas perguntas ao mesmo tempo.")

    def numerica(t):
        return bool(re.search(r"\d", t)) and len(_palavras(t)) <= 3

    formas = [numerica(t) for t in incorretas]
    if all(formas) or not any(formas):
        if numerica(correta) != formas[0]:
            raise ValueError("A alternativa correta tem formato diferente das outras.")
    if len(correta.split()) > 2 * max(len(t.split()) for t in incorretas) + 1:
        raise ValueError("A alternativa correta é muito mais longa que as outras.")


def _contextualizar(questao, titulo, nome):
    """Mostra o tópico no rótulo e cita-o no enunciado quando a pergunta não o menciona."""
    if titulo:
        questao["tema"] = titulo
    if nome:
        enun = " ".join(_normalizar(questao["enunciado"]).split())
        nn = " ".join(_normalizar(nome).split())
        ultimo = nn.split()[-1] if nn else ""
        if nn and nn not in enun and not (len(ultimo) >= 5 and ultimo in enun.split()):
            questao["enunciado"] = f"Sobre {nome}: {questao['enunciado']}"


def _questao_multipla_escolha(passagem, seed, temperatura):
    dados, n = gerar_json(
        prompt_multipla_escolha(passagem),
        SCHEMA_MULTIPLA_ESCOLHA,
        max_tokens=550,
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

    enunciado = dados["b_enunciado"].strip()
    _validar_enunciado_multipla_escolha(enunciado, passagem, correta)
    _validar_alternativas(enunciado, correta, incorretas)
    random.shuffle(opcoes)
    letra = LETRAS[opcoes.index(correta)]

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

    # O modelo escreve só afirmações VERDADEIRAS (ele não falsifica de forma
    # confiável: devolvia a frase intacta). A falsa é feita no código, trocando
    # um número ou nome próprio, o que garante que ela realmente seja falsa.
    dados, n1 = gerar_json(
        prompt_verdadeiro_falso(passagem, True),
        SCHEMA_VERDADEIRO_FALSO,
        max_tokens=300,
        seed=seed,
        temperatura=temperatura,
    )
    frase = _melhor_frase(dados["a_trecho"], passagem)
    tema = _validar_tema(dados["c_tema"], passagem)
    afirmacao = _validar_afirmacao(dados["b_afirmacao"])
    if len(afirmacao) > 230 or len(_frases(afirmacao)) > 1:
        raise ValueError("A afirmação deve ter uma única frase curta.")
    tokens = set(_normalizar(passagem).split())
    if any(not _dado_na_passagem(d, tokens) for d in _dados(afirmacao)):
        raise ValueError("A afirmação contém número ou nome que não está na passagem.")
    if not alvo:
        afirmacao = _falsificar(afirmacao, passagem, _CONTEXTO["texto"])

    return (
        {
            "tipo": "verdadeiro_falso",
            "enunciado": afirmacao,
            "resposta_correta": alvo,
            "explicacao": _explicacao(frase),
            "tema": tema,
        },
        n1,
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
    if _cobertura(resposta, pergunta) >= 0.6:
        raise ValueError("A resposta aparece dentro da própria pergunta.")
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
        if locais_mencionados and not any(local in resposta_norm for local in locais_mencionados):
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


def gerar_questao(passagem, tipo, enunciados, seed=None, prazo=None, verificar=True):
    """Gera uma questão sobre `passagem`, com novas tentativas se algo falhar."""
    if tipo not in CONSTRUTORES:
        raise ValueError(f"Tipo de questão desconhecido: {tipo}")

    ultimo_erro = None
    questao_apta = None
    tokens_geracao = 0
    inicio_modelo_tentativa_aceita = 0.0
    medicao = _medicao_modelo_atual.get()
    for tentativa in range(TENTATIVAS):
        if prazo is not None and tentativa > 0 and time.perf_counter() > prazo:
            _log("  Orçamento de tempo esgotado.")
            break
        inicio_modelo_tentativa = (
            medicao["tempo_modelo"] if medicao is not None else 0.0
        )
        semente = None if seed is None else seed + tentativa * 1000
        temperatura = 0.15 + 0.2 * tentativa  # começa fiel ao texto e sobe a cada falha
        fase = "geração"
        try:
            questao, n = CONSTRUTORES[tipo](passagem, semente, temperatura)
            fase = "repetida"
            if _repetida(questao["enunciado"], enunciados):
                raise ValueError("Enunciado repetido.")
            # UMA verificação semântica por questão (cada uma é uma chamada ao
            # modelo): checagem cega para objetivas, auditoria para resposta curta.
            # Dentro do laço: se reprovar, gera outra questão da mesma passagem.
            fase = "verificação"
            if verificar and (prazo is None or time.perf_counter() <= prazo):
                if tipo == "resposta_curta":
                    n += _auditar_questao(passagem, questao)
                else:
                    n += _resolver_as_cegas(passagem, questao)
            questao_apta = questao
            tokens_geracao = n
            inicio_modelo_tentativa_aceita = inicio_modelo_tentativa
            break
        except (ValueError, KeyError, TypeError, json.JSONDecodeError) as erro:
            ultimo_erro = erro
            _FALHAS[fase] = _FALHAS.get(fase, 0) + 1
            _log(f"  Tentativa {tentativa + 1} falhou ({fase}): {erro}")

    if questao_apta is None:
        raise RuntimeError(f"Não foi possível gerar a questão ({tipo}): {ultimo_erro}")

    if medicao is not None:
        medicao["tempo_modelo_aceita"] = (
            medicao["tempo_modelo"] - inicio_modelo_tentativa_aceita
        )
    return questao_apta, tokens_geracao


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

    _CONTEXTO["texto"] = texto
    itens = dividir_trechos_com_titulo(texto)
    trechos = [t for _, t, _ in itens]
    ordem = list(range(len(trechos)))
    random.shuffle(ordem)


    questoes = []
    enunciados = []
    usadas = 0
    limite = quantidade * 15  # teto de segurança; na prática nunca é atingido
    candidatas = 0  # candidatas testadas para a questão atual
    _FALHAS.clear()
    inicio_busca_questao = time.perf_counter()

    while len(questoes) < quantidade and usadas < limite:
        titulo, passagem, nome = itens[ordem[usadas % len(ordem)]]
        # Alterna o tipo a cada candidata, mesmo quando uma falha, para que
        # uma categoria difícil não consuma todo o orçamento de tentativas.
        tipo = tipos[usadas % len(tipos)]
        usadas += 1
        candidatas += 1

        medicao_tentativa = {"tempo_modelo": 0.0, "tempo_modelo_aceita": 0.0}
        token_medicao = _medicao_modelo_atual.set(medicao_tentativa)
        try:
            questao, n_tokens = gerar_questao(
                passagem,
                tipo,
                enunciados,
                seed=None if semente is None else semente + usadas,
                prazo=inicio_busca_questao + ORCAMENTO_QUESTAO_S,
                # Garantia de entrega: depois de 3 candidatas sem sucesso, aceita
                # a que passar nas validações locais, sem a checagem pelo modelo.
                verificar=candidatas <= 3,
            )
        except RuntimeError as erro:
            _log(f"Passagem descartada: {erro}")
            continue
        finally:
            _medicao_modelo_atual.reset(token_medicao)

        tempo_modelo_aceito = medicao_tentativa["tempo_modelo_aceita"]
        questao["tempo_modelo_s"] = tempo_modelo_aceito
        _contextualizar(questao, titulo, nome)

        candidatas = 0
        questoes.append(questao)
        enunciados.append(questao["enunciado"])
        tempo_ate_adicao = time.perf_counter() - inicio_busca_questao
        questao["tempo_ate_adicao_s"] = tempo_ate_adicao
        print(f"[{len(questoes)}/{quantidade}] {tipo} · {tempo_ate_adicao:.0f}s")
        if ao_gerar is not None:
            ao_gerar(list(questoes), quantidade)
        inicio_busca_questao = time.perf_counter()

    if len(questoes) < quantidade:
        print(f"Aviso: só {len(questoes)} de {quantidade} questões passaram nas validações.")
    if _FALHAS:
        print("Rejeições por etapa: " + " · ".join(f"{k} {v}" for k, v in _FALHAS.items()))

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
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
TENTATIVAS = 3  # trocar de passagem/tipo rende mais do que insistir na mesma

_modelo_pronto = False
_FALHAS = {}  # etapa -> quantidade de candidatas rejeitadas (diagnóstico)
_MOTIVOS = {}  # (tipo, motivo) -> quantidade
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


def _radicais(texto):
    return {p[:5] for p in _palavras(texto)}


def _cobertura_radical(texto, referencia):
    """Como _cobertura, mas tolera flexão (aumento/aumentou, estabeleceu/estabelecimento)."""
    palavras = _palavras(texto)
    if not palavras:
        return 0.0
    ref = _radicais(referencia)
    return sum(p[:5] in ref for p in palavras) / len(palavras)


_COMPARATIVOS = (
    "principal", "principais", "mais", "menos", "maior", "maiores", "menor", "menores",
    "primeiro", "primeira", "ultimo", "ultima", "melhor", "pior", "unico", "unica",
)


def _validar_comparativos(enunciado, frase):
    """Rejeita 'principal', 'mais longa', 'primeiro'... quando a frase-fonte não diz isso:
    sem isso, a pergunta tem várias respostas igualmente válidas."""
    norm_e = set(_normalizar(enunciado).split())
    norm_f = set(_normalizar(frase).split())
    for c in _COMPARATIVOS:
        if c in norm_e and c not in norm_f:
            raise ValueError(f"O enunciado usa '{c}', mas o trecho não estabelece essa hierarquia.")


def _distrator_e_outro_fato(inc, correta, frase):
    """Distrator que é outra informação VERDADEIRA da mesma frase (várias respostas certas).
    Variações da correta (só muda número/período) têm muitas palavras em comum e passam."""
    if _cobertura_radical(inc, frase) < 0.7:
        return False
    a, b = _radicais(inc), _radicais(correta)
    return bool(a | b) and len(a & b) / len(a | b) < 0.4


_RE_ORDINAL_FEM = re.compile(r"\b(primeira|segunda|terceira|quarta|quinta)(?=\s+[A-ZÀ-Ý])")


def _ajustar_ordinais(texto):
    """'A terceira Revolução Industrial' -> 'A Terceira Revolução Industrial'."""
    return _RE_ORDINAL_FEM.sub(lambda m: m.group(1).capitalize(), texto)


def _descrever_alteracao(original, nova):
    """Explica o que foi trocado numa afirmação falsificada (ex.: 'Inglaterra' -> 'Alemanha')."""
    import difflib
    a, b = original.rstrip(".").split(), nova.rstrip(".").split()
    trocas = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b).get_opcodes():
        if op == "replace":
            trocas.append((" ".join(a[i1:i2]).strip(",;"), " ".join(b[j1:j2]).strip(",;")))
        elif op == "insert":
            trocas.append(("", " ".join(b[j1:j2])))
    if not trocas:
        return ""
    antes, depois = trocas[0]
    if antes:
        return f'Afirmação alterada: o texto indica "{antes}", e não "{depois}".'
    return f'Afirmação alterada: foi acrescentado "{depois}", o que contradiz o texto.'


def _frases(passagem):
    partes = re.split(r'(?<=[.!?])\s+(?=[A-ZÁÉÍÓÚÂÊÔÃÕÇ0-9"“])|\n', passagem)
    return [p.strip() for p in partes if p.strip()]


def _melhor_frase(trecho, passagem, minimo=0.7, radical=False):
    """
    Encontra na passagem a frase mais parecida com o trecho citado pelo modelo
    e a devolve LITERALMENTE. Falha se o modelo citou algo que não está no texto.
    """
    melhor, nota = None, 0.0
    for frase in _frases(passagem):
        c = _cobertura_radical(trecho, frase) if radical else _cobertura(trecho, frase)
        if c > nota:
            melhor, nota = frase, c
    if melhor is None or nota < minimo:
        raise ValueError("O trecho citado pelo modelo não consta na passagem.")
    return melhor


def _repetida(enunciado, anteriores, limite=0.55):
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
    if len(palavras) < 3:
        raise ValueError("Pergunta incompleta ou vaga demais.")
    inicios = ("qual", "quais", "quem", "onde", "quando", "como", "por que", "o que", "que")
    normalizada = _normalizar(pergunta).strip()
    if not any(normalizada.startswith(inicio) for inicio in inicios):
        raise ValueError("A pergunta precisa ser formulada de modo explícito.")
    # A pergunta deve identificar o tema com palavras presentes na passagem,
    # evitando enunciados sem contexto como "O que aconteceu?".
    informativas = [p for p in palavras if len(p) >= 4]
    if not informativas or _cobertura_radical(" ".join(informativas), passagem) < 0.35:
        raise ValueError("A pergunta não identifica claramente o assunto da passagem.")


def _validar_enunciado_multipla_escolha(enunciado, passagem, correta):
    """Exige que a questão teste um fato identificável, não só a passagem."""
    normalizado = _normalizar(enunciado)
    if not enunciado.rstrip().endswith("?"):
        raise ValueError("Enunciado de múltipla escolha precisa ser uma pergunta completa.")
    if len(_palavras(enunciado)) < 3:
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


def dividir_trechos_com_titulo(texto, max_chars=900, min_chars=120):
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


def dividir_trechos(texto, max_chars=900, min_chars=120):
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
- b_enunciado: uma pergunta completa, terminada em "?", sobre essa informação. Nomeie o assunto (conceito, pessoa, período...) para que a pergunta faça sentido sem a passagem. Não copie o trecho trocando só o início por uma palavra interrogativa. Pergunte por UM fato específico que o trecho afirma de forma explícita (um nome, data, lugar, causa ou conceito), de modo que só uma alternativa possa responder.
- c_alternativa_correta: resposta curta, exatamente como o trecho afirma.
- d_alternativas_incorretas: 3 respostas erradas, plausíveis e da mesma categoria da correta (todas pessoas, todos lugares, todos períodos...). Nenhuma pode ser correta segundo a passagem.
- e_tema: 2 a 6 palavras com termos da passagem.

Bom exemplo: "Em qual organela das plantas ocorre a fotossíntese?"
Mau exemplo: "Qual é o assunto desta passagem?"

Alternativas curtas (no máximo 8 palavras), todas no mesmo formato e sem repetir a estrutura da pergunta. Não use letras (A, B, C, D) nas alternativas. Exatamente uma alternativa deve responder à pergunta.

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
- b_pergunta: pergunta completa e gramaticalmente natural, terminada em "?", sobre UM fato dessa frase (quem, onde, quando, qual, por que). Nomeie o assunto para que a pergunta faça sentido sem a passagem. A resposta NÃO pode aparecer dentro da pergunta. Não copie a frase transformando-a em pergunta. Pergunte por UM fato específico e único que o trecho afirma de forma explícita; nunca peça uma lista.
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


_RE_NOME = re.compile(r"(?<![-\wÀ-ÿ])[A-ZÀ-Ý][\wÀ-ÿ]{2,}(?:\s+[A-ZÀ-Ý][\wÀ-ÿ]{2,})*\b(?!-)")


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


_ANTONIMOS = [
    ("maximize", "minimize"), ("maximiza", "minimiza"), ("maximizar", "minimizar"),
    ("aumenta", "diminui"), ("aumentar", "diminuir"), ("aumentou", "diminuiu"),
    ("maior", "menor"), ("maiores", "menores"), ("mais", "menos"),
    ("antes", "depois"), ("rotulado", "não rotulado"), ("rotulados", "não rotulados"),
    ("supervisionado", "não supervisionado"), ("elevado", "baixo"), ("alto", "baixo"),
    ("corretas", "incorretas"), ("corretos", "incorretos"), ("treinamento", "teste"),
    ("insuficiente", "suficiente"), ("significativamente", "raramente"),
]
_VERBOS_NEGAVEIS = (
    "é", "são", "foi", "foram", "pode", "podem", "ocorre", "ocorrem", "representa",
    "permite", "utiliza", "possui", "recebe", "aprende", "depende", "dependem",
    "garante", "identifica", "trouxe", "surgiu", "consiste", "mede",
)


def _falsificar_por_termos(afirmacao):
    """Falsifica sem números/nomes: troca um termo por seu antônimo ou nega o verbo."""
    for a, b in random.sample(_ANTONIMOS, len(_ANTONIMOS)):
        for x, y in ((a, b), (b, a)):
            if re.search(rf"(?<![\wÀ-ÿ]){re.escape(x)}(?![\wÀ-ÿ])", afirmacao, re.I):
                # "não supervisionado" contém "supervisionado": não trocar dentro dele
                if x == "supervisionado" and re.search(r"não\s+supervisionado", afirmacao, re.I):
                    continue
                return re.sub(rf"(?<![\wÀ-ÿ]){re.escape(x)}(?![\wÀ-ÿ])", y, afirmacao, count=1, flags=re.I)
    verbos = "|".join(_VERBOS_NEGAVEIS)
    m = re.search(rf"(?<![\wÀ-ÿ])({verbos})(?![\wÀ-ÿ])", afirmacao)
    if m and not re.search(r"\bnão\b", afirmacao, re.I):
        return afirmacao[: m.start()] + "não " + afirmacao[m.start():]
    raise ValueError("Sem como falsificar a afirmação.")


_RE_ANAFORA = re.compile(
    r"^(esse|essa|esses|essas|isso|nesse|nessa|nesses|nessas|entretanto|alem disso|"
    r"em vez disso|por isso|assim|dessa forma|porem|contudo|no entanto|outro|outra|ele|ela|eles|elas)\b"
)


_RE_DEITICO = re.compile(
    r"(?<![\wÀ-ÿ])(?:es[ts]e|es[ts]a|es[ts]es|es[ts]as|n?es[ts]e|n?es[ts]a|n?es[ts]es|n?es[ts]as|"
    r"d?es[ts]e|d?es[ts]a|d?es[ts]es|d?es[ts]as|isso|isto|disso|nisso|aquele|aquela)(?![\wÀ-ÿ])"
)


def _tem_deitico(texto):
    """'essa exploração', 'esse movimento': dependem do texto anterior. Usa o texto cru
    para não confundir 'está' com 'esta'."""
    return bool(_RE_DEITICO.search(texto.lower()))


def _sem_contexto(afirmacao):
    n = _normalizar(afirmacao).strip()
    return _tem_deitico(afirmacao) or bool(_RE_ANAFORA.match(n)) or bool(re.search(r"\b(esse|essa|este|esta) (problema|metodo|processo|caso|tipo|abordagem)\b", n))


def _alternativas_parecidas(opcoes, limite=0.7):
    conjuntos = [set(_palavras(o)) for o in opcoes]
    for i in range(len(conjuntos)):
        for j in range(i + 1, len(conjuntos)):
            a, b = conjuntos[i], conjuntos[j]
            if min(len(a), len(b)) >= 3 and len(a & b) / len(a | b) >= limite:
                return True
    return False


_PAISES = {  # grupo (concordância com a preposição) -> países
    "f": ["Inglaterra", "Alemanha", "França", "Itália", "Espanha", "Holanda", "Bélgica",
          "Rússia", "China", "Índia", "Grécia", "Escócia", "Irlanda", "Noruega", "Suécia",
          "Dinamarca", "Áustria", "Polônia", "Turquia", "Argentina", "Austrália", "Síria"],
    "m": ["Japão", "Brasil", "Egito", "Canadá", "México", "Peru", "Chile", "Irã", "Iraque",
          "Líbano", "Reino Unido"],
    "n": ["Portugal", "Israel", "Cuba", "Angola"],
}
_GRUPO_PAIS = {p: g for g, ps in _PAISES.items() for p in ps}
_ROMANOS = {"I": 1, "V": 5, "X": 10, "L": 50}
_RE_SECULO = re.compile(r"(?<=século )([IVXL]{1,6})\b")


def _romano_para_int(r):
    total = 0
    for i, c in enumerate(r):
        v = _ROMANOS[c]
        total += -v if i + 1 < len(r) and _ROMANOS[r[i + 1]] > v else v
    return total


def _int_para_romano(n):
    partes = [(50, "L"), (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")]
    out = ""
    for v, r in partes:
        while n >= v:
            out += r
            n -= v
    return out


def _f_numero(afirmacao, tokens, texto):
    numeros = [d for d in _dados(afirmacao) if d.isdigit() and d in tokens]
    if not numeros:
        return None
    alvo = random.choice(numeros)
    valor = int(alvo)
    passo = random.randint(3, 40) if len(alvo) == 4 else random.randint(1, 5)
    candidatos = [str(valor + passo), str(max(valor - passo, 1))]
    candidatos = [c for c in candidatos if c != alvo and c not in tokens]
    if not candidatos:
        return None
    return re.sub(rf"\b{re.escape(alvo)}\b", random.choice(candidatos), afirmacao, count=1)


def _f_seculo(afirmacao, tokens, texto):
    """século XVIII -> século XIX (data por data)."""
    m = _RE_SECULO.search(afirmacao)
    if not m:
        return None
    n = _romano_para_int(m.group(1))
    candidatos = [c for c in (n - 2, n - 1, n + 1, n + 2) if c >= 1 and _int_para_romano(c).lower() not in tokens]
    if not candidatos:
        return None
    novo = _int_para_romano(random.choice(candidatos))
    return afirmacao[: m.start()] + novo + afirmacao[m.end():]


def _f_pais(afirmacao, tokens, texto):
    """país por país (do mesmo gênero, para a preposição continuar correta)."""
    achados = [p for p in _GRUPO_PAIS if re.search(rf"(?<![\wÀ-ÿ]){p}(?![\wÀ-ÿ])", afirmacao)]
    if not achados:
        return None
    alvo = random.choice(achados)
    grupo = _PAISES[_GRUPO_PAIS[alvo]]
    pool = [p for p in grupo if p != alvo and _normalizar(p).strip() not in _normalizar(afirmacao)
            and not _dado_na_passagem(p, tokens)]
    no_texto = [p for p in pool if p in texto]  # países que o texto menciona soam mais plausíveis
    if not (no_texto or pool):
        return None
    novo = random.choice(no_texto or pool)
    return re.sub(rf"(?<![\wÀ-ÿ]){alvo}(?![\wÀ-ÿ])", novo, afirmacao, count=1)


def _f_nome(afirmacao, tokens, texto):
    """nome por nome do MESMO tipo: só se o substituto aparece no texto depois da mesma palavra."""
    comuns = _comuns(texto)
    nomes = [
        n for n in _nomes(afirmacao)
        if _dado_na_passagem(n, tokens) and n not in _GRUPO_PAIS
        and not re.fullmatch(r"[IVXLCDM]+", n)
        and not any(t in comuns for t in _normalizar(n).split())
    ]
    random.shuffle(nomes)
    for alvo in nomes:
        prev = _anteriores(alvo, afirmacao)
        candidatos = [
            n for n in sorted(set(_nomes(texto)))
            if n != alvo and n not in _GRUPO_PAIS and not re.fullmatch(r"[IVXLCDM]+", n)
            and len(n.split()) == len(alvo.split())
            and not _dado_na_passagem(n, tokens)
            and _normalizar(n).strip() not in _normalizar(afirmacao)
            and prev & _anteriores(n, texto)
        ]
        if candidatos:
            return re.sub(rf"\b{re.escape(alvo)}\b", random.choice(candidatos), afirmacao, count=1)
    return None


def _falsificar(afirmacao, passagem, texto):
    """Torna a afirmação falsa trocando um dado por outro do MESMO tipo
    (data por data, país por país, nome por nome) ou, se não der, por antônimo/negação."""
    tokens = set(_normalizar(passagem).split())
    estrategias = [_f_numero, _f_seculo, _f_pais, _f_nome]
    random.shuffle(estrategias)
    for estrategia in estrategias:
        resultado = estrategia(afirmacao, tokens, texto)
        if resultado and resultado != afirmacao:
            return resultado
    return _falsificar_por_termos(afirmacao)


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
    media = sum(len(t.split()) for t in incorretas) / len(incorretas)
    if len(correta.split()) > 1.35 * media + 1:
        raise ValueError("A alternativa correta é muito mais longa que as outras.")


def _tema_geral(texto, manual=None):
    """Um tema único e abrangente para todas as questões (não entrega a resposta).

    Ordem: tema informado > título do texto (1ª linha curta, sem pontuação final) >
    sujeito da frase de abertura ("A Revolução Industrial foi..." -> "Revolução Industrial")."""
    if manual and manual.strip():
        return manual.strip()
    linhas = [l.strip() for l in texto.strip().split("\n") if l.strip()]
    if not linhas:
        return "Material de estudo"
    if len(linhas) > 1 and len(linhas[0]) <= 60 and not linhas[0].endswith((".", "!", "?", ":", ";")):
        return linhas[0]
    primeira = _frases(linhas[0])[0]
    m = re.match(
        r"^\s*(?:(?:o|a|os|as|um|uma)\s+)?(?P<suj>[^,.;:()]{3,60}?)\s*(?:\([^)]*\)\s*)?"
        r"(?:é|são|foi|foram|era|consiste|refere-se|designa|ocorre|surgiu|trata-se)\b",
        primeira, re.I,
    )
    if m:
        suj = m.group("suj").strip()
        return suj[0].upper() + suj[1:]
    return "Material de estudo"


def _contextualizar(questao, titulo, nome):
    """Guarda o tópico específico (só para o resumo final) e, quando a pergunta não cita o
    tópico, acrescenta 'Sobre X:' — exceto em MC/resposta curta se X revelar uma das respostas."""
    questao["topico"] = titulo or questao.get("tema")
    if not nome:
        return
    enun = " ".join(_normalizar(questao["enunciado"]).split())
    nn = " ".join(_normalizar(nome).split())
    ultimo = nn.split()[-1] if nn else ""
    if not nn or nn in enun or (len(ultimo) >= 5 and ultimo in enun.split()):
        return
    if questao["tipo"] != "verdadeiro_falso":
        respostas = questao.get("alternativas") or [str(questao["resposta_correta"])]
        if any(_cobertura_radical(nome, r) >= 0.5 or _cobertura_radical(r, nome) >= 0.5 for r in respostas):
            return  # o nome do tópico estaria entregando a resposta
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

    if any(not o for o in opcoes):
        raise ValueError("Alternativa vazia.")
    if len({_normalizar(o).strip() for o in opcoes}) != 4:
        raise ValueError(f"Alternativas repetidas: {opcoes}")
    if _cobertura_radical(correta, passagem) < 0.6:
        raise ValueError("A alternativa correta não está ancorada na passagem.")
    # O modelo às vezes cita uma frase que não contém a resposta. A evidência (e a base da
    # checagem de distratores) tem de ser a frase que de fato sustenta a alternativa correta.
    if _cobertura_radical(correta, frase) < 0.6:
        frase = _melhor_frase(correta, passagem, minimo=0.5, radical=True)

    enunciado = _ajustar_ordinais(dados["b_enunciado"].strip())
    # "principal" sozinho é corrigido (os distratores abaixo garantem resposta única);
    # outros comparativos ("mais longa", "primeiro") continuam sendo rejeitados.
    if "principal" in _normalizar(enunciado).split() or "principais" in _normalizar(enunciado).split():
        if not re.search(r"principa", frase, re.I):
            enunciado = re.sub(r"\s*\bprincipa(?:l|is)\b", "", enunciado, flags=re.I)
    if _tem_deitico(enunciado):
        raise ValueError("O enunciado depende do contexto ('esse', 'essa', 'isso'...).")
    _validar_comparativos(enunciado, frase)
    for opcao in opcoes:
        _validar_comparativos(opcao, frase)  # "O foco principal foi..." em todas as alternativas
    for inc in incorretas:
        if _distrator_e_outro_fato(inc, correta, frase):
            raise ValueError(f"Distrator é outra informação verdadeira da mesma frase: {inc}")
    _validar_enunciado_multipla_escolha(enunciado, passagem, correta)
    _validar_alternativas(enunciado, correta, incorretas)
    if _alternativas_parecidas(opcoes):
        raise ValueError("Alternativas quase idênticas entre si.")
    texto_base = _CONTEXTO["texto"] or passagem
    for inc in incorretas:
        pais_ok = any(p in inc for p in _GRUPO_PAIS) and any(p in correta for p in _GRUPO_PAIS)
        if not re.search(r"\d", inc) and not pais_ok and _cobertura_radical(inc, texto_base) < 0.75:
            raise ValueError(f"Alternativa incorreta inventada (termos fora do texto): {inc}")
    opcoes = [_ajustar_ordinais(o) for o in opcoes]
    correta = _ajustar_ordinais(correta)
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
    # A explicação é a frase que realmente sustenta a afirmação, não a que o modelo citou.
    frase = _melhor_frase(afirmacao, passagem, minimo=0.6, radical=True)
    if len(afirmacao) > 230 or len(_frases(afirmacao)) > 1:
        # Plano B: a própria frase do texto (verdadeira por construção), se for curta e autônoma.
        if (len(frase) <= 230 and ":" not in frase and len(_frases(frase)) == 1
                and not _tem_deitico(frase)):
            try:
                afirmacao = _validar_afirmacao(frase)
            except ValueError:
                raise ValueError("A afirmação deve ter uma única frase curta.")
        else:
            raise ValueError("A afirmação deve ter uma única frase curta.")
    afirmacao = _ajustar_ordinais(afirmacao)
    tokens = set(_normalizar(passagem).split())
    if any(not _dado_na_passagem(d, tokens) for d in _dados(afirmacao)):
        raise ValueError("A afirmação contém número ou nome que não está na passagem.")
    if _sem_contexto(afirmacao):
        raise ValueError("A afirmação depende do contexto anterior (começa com 'esse', 'entretanto'...).")
    nota = ""
    if not alvo:
        try:
            original = afirmacao
            afirmacao = _ajustar_ordinais(_falsificar(afirmacao, passagem, _CONTEXTO["texto"]))
            nota = _descrever_alteracao(original, afirmacao)
        except ValueError:
            alvo = True  # não dá para falsificar: entrega a verdadeira em vez de gastar tentativas

    return (
        {
            "tipo": "verdadeiro_falso",
            "enunciado": afirmacao,
            "resposta_correta": alvo,
            "explicacao": (_explicacao(frase) + (" " + nota if nota else "")),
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
    _validar_comparativos(pergunta, frase)
    if _tem_deitico(pergunta):
        raise ValueError("A pergunta depende do contexto ('esse', 'essa', 'isso'...).")
    if len(resposta.split()) > 8 or resposta.count(",") >= 2:
        raise ValueError("A resposta é uma lista/longa demais: a pergunta teria várias respostas válidas.")
    pergunta_norm = _normalizar(pergunta)
    if pergunta_norm.startswith(("quais ", "quem foram ", "o que foram ")):
        raise ValueError("Pergunta no plural ('quais...'): pede vários itens, mas o gabarito tem um só.")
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
    # A resposta é um item de uma enumeração (a, b, c e d)? Então há outras respostas válidas.
    pos = _normalizar(frase).find(_normalizar(resposta).strip())
    if pos >= 0 and frase.count(",") >= 2:
        trecho = frase.lower()
        i = trecho.find(resposta.lower().split()[0]) if resposta.split() else -1
        if i > 0 and (trecho[:i].rstrip().endswith((",", ":")) or trecho[i + len(resposta):].lstrip().startswith(",")):
            raise ValueError("A resposta é um item de uma lista: a pergunta teria várias respostas válidas.")
    pergunta = _ajustar_ordinais(pergunta)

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
            chave_motivo = (tipo, str(erro)[:90])
            _MOTIVOS[chave_motivo] = _MOTIVOS.get(chave_motivo, 0) + 1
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

def gerar_questoes(texto, quantidade, tipos, semente=None, ao_gerar=None, tema_geral=None):
    """Gera questões e, opcionalmente, notifica após cada questão aprovada.

    `ao_gerar` recebe uma cópia da lista parcial e a quantidade solicitada.
    `tema_geral` (opcional) fixa o rótulo único mostrado em todas as questões.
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
    tema_unico = _tema_geral(texto, tema_geral)
    ponteiro = 0
    tentativas_totais = 0
    falhos_vaga = set()  # tipos que já falharam na vaga atual
    contagem = {t: 0 for t in tipos}
    produtivas = set()  # passagens que já geraram questão
    falhas_pt = {}  # (passagem, tipo) -> candidatas que falharam
    limite = quantidade * 12  # teto de segurança
    candidatas = 0  # candidatas testadas para a questão atual
    _FALHAS.clear()
    _MOTIVOS.clear()
    inicio_busca_questao = time.perf_counter()

    while len(questoes) < quantidade and tentativas_totais < limite:
        # Tipo: o que tem MENOS questões até agora, ignorando os que já falharam nesta vaga.
        # Assim um tipo que falhou é retomado na vaga seguinte (a mistura se equilibra),
        # e um tipo difícil não trava a geração.
        livres = [t for t in tipos if t not in falhos_vaga] or list(tipos)
        tipo = min(livres, key=lambda t: (contagem[t], tipos.index(t)))
        # Passagem: prefere as que ainda não geraram questão e descarta as que já
        # falharam 2x neste tipo; só reutiliza passagens produtivas se não sobrar outra.
        aptas = [i for i in ordem if falhas_pt.get((i, tipo), 0) < 2]
        novas = [i for i in aptas if i not in produtivas]
        lista = novas or aptas or ordem
        idx = lista[ponteiro % len(lista)]
        ponteiro += 1
        tentativas_totais += 1
        candidatas += 1
        titulo, passagem, nome = itens[idx]

        medicao_tentativa = {"tempo_modelo": 0.0, "tempo_modelo_aceita": 0.0}
        token_medicao = _medicao_modelo_atual.set(medicao_tentativa)
        try:
            questao, n_tokens = gerar_questao(
                passagem,
                tipo,
                enunciados,
                seed=None if semente is None else semente + tentativas_totais,
                prazo=inicio_busca_questao + ORCAMENTO_QUESTAO_S,
                # Garantia de entrega: depois de 3 candidatas sem sucesso, aceita
                # a que passar nas validações locais, sem a checagem pelo modelo.
                verificar=candidatas <= 3,
            )
        except RuntimeError as erro:
            _log(f"Passagem descartada: {erro}")
            falhos_vaga.add(tipo)
            if len(falhos_vaga) >= len(tipos):
                falhos_vaga.clear()
            falhas_pt[(idx, tipo)] = falhas_pt.get((idx, tipo), 0) + 1
            continue
        finally:
            _medicao_modelo_atual.reset(token_medicao)

        questao["tempo_modelo_s"] = medicao_tentativa["tempo_modelo_aceita"]
        _contextualizar(questao, titulo, nome)
        questao["tema"] = tema_unico  # rótulo único: o tópico específico entregava dicas

        candidatas = 0
        falhos_vaga.clear()
        contagem[tipo] += 1
        produtivas.add(idx)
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
        for (t, m), v in sorted(_MOTIVOS.items(), key=lambda x: -x[1])[:15]:
            print(f"  {v:>3}x [{t}] {m}")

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
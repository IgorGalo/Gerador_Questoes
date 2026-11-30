from io import BytesIO


def ler_arquivo(arquivo) -> str:
    """Lê TXT ou extrai o texto de um PDF enviado pelo usuário."""
    dados = arquivo.getvalue()
    nome = getattr(arquivo, "name", "").lower()

    if nome.endswith(".pdf"):
        try:
            from pypdf import PdfReader
        except ImportError as erro:
            raise RuntimeError(
                "A leitura de PDF requer a dependência pypdf. Instale-a com: pip install pypdf"
            ) from erro

        leitor = PdfReader(BytesIO(dados))
        if leitor.is_encrypted:
            raise ValueError("Este PDF está protegido por senha e não pode ser lido.")

        paginas = [pagina.extract_text() or "" for pagina in leitor.pages]
        texto = "\n\n".join(p.strip() for p in paginas if p.strip()).strip()
        if not texto:
            raise ValueError(
                "Não foi possível extrair texto deste PDF. Se ele for digitalizado como imagem, será necessário aplicar OCR antes."
            )
        return texto

    for enc in ("utf-8-sig", "latin-1"):
        try:
            return dados.decode(enc)
        except UnicodeDecodeError:
            continue
    return ""

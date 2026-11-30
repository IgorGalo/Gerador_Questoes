def ler_arquivo(arquivo) -> str:
    """Lê o texto de um arquivo .txt enviado pelo usuário."""
    dados = arquivo.getvalue()

    for enc in ("utf-8-sig", "latin-1"):
        try:
            return dados.decode(enc)
        except UnicodeDecodeError:
            continue
    return ""

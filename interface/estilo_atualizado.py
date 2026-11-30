import streamlit as st


def aplicar_estilo_visual():
    st.markdown(
        """
        <style>
        /*
         * Cores vinculadas ao tema ativo do Streamlit.
         * Os valores mudam automaticamente quando a pessoa troca entre
         * System, Light e Dark no menu da aplicação.
         */
        :root {
            --ink: var(--text-color);
            --muted: color-mix(in srgb, var(--text-color) 67%, var(--background-color));
            --teal: var(--primary-color);
            --teal-dark: color-mix(in srgb, var(--primary-color) 76%, var(--text-color));
            --paper: var(--background-color);
            --surface: var(--secondary-background-color);
            --line: color-mix(in srgb, var(--text-color) 17%, var(--background-color));
            --line-strong: color-mix(in srgb, var(--primary-color) 38%, var(--line));
            --glow: color-mix(in srgb, var(--primary-color) 13%, transparent);
            --glass: color-mix(in srgb, var(--secondary-background-color) 82%, transparent);
        }

        /* FUNDO GERAL */
        .stApp {
            background:
                radial-gradient(ellipse at 82% 0%, color-mix(in srgb, var(--primary-color) 13%, transparent), transparent 38%),
                radial-gradient(ellipse at 0% 72%, color-mix(in srgb, var(--primary-color) 7%, transparent), transparent 42%),
                var(--paper);
            color: var(--ink);
        }

        [data-testid="stHeader"] {
            background: color-mix(in srgb, var(--background-color) 84%, transparent);
            backdrop-filter: blur(14px);
        }

        .main .block-container {
            max-width: 1120px;
            padding-top: 2.1rem;
            padding-bottom: 4rem;
        }

        /* BARRA LATERAL */
        [data-testid="stSidebar"] {
            background: linear-gradient(
                180deg,
                color-mix(in srgb, var(--secondary-background-color) 90%, var(--primary-color) 10%),
                var(--secondary-background-color)
            );
            border-right: 1px solid var(--line);
        }

        [data-testid="stSidebar"] > div:first-child {
            padding-top: 1.4rem;
        }

        [data-testid="stSidebar"] h2 {
            color: var(--teal-dark);
            font-size: 1rem;
            letter-spacing: .01em;
            margin-top: 1.1rem;
            padding: .5rem .7rem;
            border-left: 3px solid var(--teal);
            border-radius: 0 9px 9px 0;
            background: var(--glow);
        }

        /* TIPOGRAFIA E TÍTULOS */
        h1, h2, h3 {
            color: var(--ink);
            letter-spacing: -.025em;
        }

        h1 { font-weight: 800; }
        h2, h3 { font-weight: 700; }

        .main .stMarkdown h2 {
            display: inline-block;
            padding: .32rem .7rem;
            border-left: 3px solid var(--teal);
            border-radius: 0 10px 10px 0;
            background: color-mix(in srgb, var(--primary-color) 8%, transparent);
        }

        .main .stMarkdown h3 {
            color: var(--teal-dark);
        }

        /* CABEÇALHO PRINCIPAL */
        .hero {
            position: relative;
            overflow: hidden;
            padding: 2rem 2.2rem;
            margin: .25rem 0 1.6rem;
            border: 1px solid var(--line-strong);
            border-radius: 24px;
            background: linear-gradient(
                115deg,
                color-mix(in srgb, var(--secondary-background-color) 68%, var(--primary-color) 32%),
                color-mix(in srgb, var(--background-color) 78%, var(--secondary-background-color) 22%) 68%,
                color-mix(in srgb, var(--secondary-background-color) 91%, #d9b46e 9%) 100%
            );
            box-shadow:
                0 14px 38px color-mix(in srgb, var(--text-color) 9%, transparent),
                inset 0 1px 0 color-mix(in srgb, white 18%, transparent);
            backdrop-filter: blur(16px);
        }

        .hero:after {
            content: "✦";
            position: absolute;
            right: 2.2rem;
            top: .6rem;
            color: color-mix(in srgb, var(--primary-color) 17%, transparent);
            font-size: 8rem;
            line-height: 1;
            pointer-events: none;
        }

        .hero-eyebrow {
            color: var(--teal-dark);
            font-size: .74rem;
            font-weight: 800;
            letter-spacing: .14em;
            text-transform: uppercase;
            margin-bottom: .7rem;
        }

        .hero h1 {
            display: inline-block;
            position: relative;
            z-index: 1;
            width: fit-content;
            max-width: 100%;
            color: var(--ink);
            font-size: clamp(1.8rem, 4vw, 2.65rem);
            line-height: 1.15;
            margin: 0 0 .8rem;
            padding: .48rem .8rem;

            /* Moldura translúcida em volta do título, preservada nos dois temas. */
            border: 1px solid color-mix(in srgb, var(--primary-color) 48%, var(--line));
            border-radius: 15px;
            background: linear-gradient(
                110deg,
                color-mix(in srgb, var(--primary-color) 22%, var(--secondary-background-color) 78%),
                color-mix(in srgb, var(--primary-color) 13%, var(--secondary-background-color) 87%)
            );
            box-shadow:
                0 0 0 3px color-mix(in srgb, var(--primary-color) 7%, transparent),
                0 6px 20px color-mix(in srgb, var(--primary-color) 13%, transparent),
                inset 0 1px 0 color-mix(in srgb, white 14%, transparent);
            backdrop-filter: blur(10px);
            -webkit-backdrop-filter: blur(10px);
            transition: border-color .2s ease, box-shadow .2s ease, background .2s ease;
            box-decoration-break: clone;
            -webkit-box-decoration-break: clone;
        }

        .hero h1:hover {
            border-color: color-mix(in srgb, var(--primary-color) 65%, var(--line));
            box-shadow:
                0 0 0 4px color-mix(in srgb, var(--primary-color) 9%, transparent),
                0 8px 24px color-mix(in srgb, var(--primary-color) 17%, transparent),
                inset 0 1px 0 color-mix(in srgb, white 18%, transparent);
        }

        .hero p {
            color: var(--muted);
            font-size: 1.04rem;
            line-height: 1.7;
            margin: 0;
            max-width: 680px;
        }

        .hero-tags {
            display: flex;
            flex-wrap: wrap;
            gap: .55rem;
            margin-top: 1.2rem;
        }

        .hero-tags span {
            border: 1px solid color-mix(in srgb, var(--primary-color) 25%, var(--line));
            border-radius: 999px;
            background: color-mix(in srgb, var(--background-color) 82%, transparent);
            color: var(--teal-dark);
            font-size: .78rem;
            font-weight: 650;
            padding: .38rem .75rem;
            backdrop-filter: blur(8px);
            transition: .2s ease;
        }

        .hero-tags span:hover {
            border-color: var(--teal);
            background: color-mix(in srgb, var(--primary-color) 17%, transparent);
            transform: translateY(-2px);
        }

        /* CARTÕES E CONTAINERS */
        [data-testid="stVerticalBlockBorderWrapper"] {
            border: 1px solid var(--line-strong) !important;
            border-radius: 18px !important;
            background: var(--glass) !important;
            box-shadow:
                0 9px 26px color-mix(in srgb, var(--text-color) 8%, transparent),
                inset 0 1px 0 color-mix(in srgb, white 10%, transparent);
            backdrop-filter: blur(12px);
            transition: border-color .2s ease, box-shadow .2s ease;
        }

        [data-testid="stVerticalBlockBorderWrapper"]:hover {
            border-color: color-mix(in srgb, var(--primary-color) 55%, var(--line)) !important;
            box-shadow: 0 12px 30px color-mix(in srgb, var(--primary-color) 11%, transparent);
        }

        /* MÉTRICAS */
        [data-testid="stMetric"] {
            background: color-mix(in srgb, var(--secondary-background-color) 72%, var(--primary-color) 28%);
            border: 1px solid color-mix(in srgb, var(--primary-color) 36%, var(--line));
            border-radius: 17px;
            padding: 1rem 1.1rem;
            box-shadow: 0 6px 18px color-mix(in srgb, var(--text-color) 6%, transparent);
            transition: transform .2s ease, border-color .2s ease;
        }

        [data-testid="stMetric"]:hover {
            transform: translateY(-3px);
            border-color: var(--teal);
        }

        [data-testid="stMetricLabel"] { color: var(--muted); }
        [data-testid="stMetricValue"] {
            color: var(--teal-dark);
            font-weight: 800;
        }

        /* ABAS */
        [data-baseweb="tab-list"] {
            gap: .5rem;
            border-bottom: 1px solid var(--line);
            padding-bottom: .35rem;
        }

        button[data-baseweb="tab"] {
            border: 1px solid transparent;
            border-radius: 12px 12px 0 0;
            color: var(--muted);
            font-weight: 650;
            transition: .2s ease;
        }

        button[data-baseweb="tab"]:hover {
            color: var(--teal-dark);
            background: var(--glow);
            border-color: color-mix(in srgb, var(--primary-color) 23%, transparent);
        }

        button[data-baseweb="tab"][aria-selected="true"] {
            color: var(--teal-dark);
            background: color-mix(in srgb, var(--primary-color) 13%, transparent);
            border: 1px solid color-mix(in srgb, var(--primary-color) 36%, transparent);
            box-shadow: 0 3px 14px color-mix(in srgb, var(--text-color) 7%, transparent);
        }

        /* BOTÕES */
        .stButton > button {
            border-radius: 13px;
            border: 1px solid color-mix(in srgb, var(--primary-color) 42%, var(--line));
            background: color-mix(in srgb, var(--primary-color) 10%, var(--secondary-background-color));
            color: var(--teal-dark);
            font-weight: 700;
            padding: .55rem 1rem;
            box-shadow: 0 4px 12px color-mix(in srgb, var(--text-color) 6%, transparent);
            transition: background .2s ease, transform .2s ease, box-shadow .2s ease;
        }

        .stButton > button:hover {
            border-color: var(--teal);
            background: color-mix(in srgb, var(--primary-color) 20%, var(--secondary-background-color));
            color: var(--teal-dark);
            box-shadow: 0 7px 18px color-mix(in srgb, var(--primary-color) 18%, transparent);
            transform: translateY(-2px);
        }

        .stButton > button:active { transform: translateY(0); }

        .stButton > button[kind="primary"] {
            background: linear-gradient(135deg, var(--primary-color), color-mix(in srgb, var(--primary-color) 78%, var(--text-color)));
            border: 1px solid var(--teal);
            color: white;
            box-shadow: 0 5px 17px color-mix(in srgb, var(--primary-color) 27%, transparent);
        }

        .stButton > button[kind="primary"]:hover {
            background: var(--primary-color);
            border-color: color-mix(in srgb, var(--primary-color) 65%, var(--text-color));
            color: white;
            box-shadow: 0 8px 22px color-mix(in srgb, var(--primary-color) 32%, transparent);
        }

        /* CAMPOS DE TEXTO */
        .stTextInput input,
        .stTextArea textarea,
        .stNumberInput input {
            border: 1px solid color-mix(in srgb, var(--primary-color) 27%, var(--line));
            border-radius: 12px;
            background: color-mix(in srgb, var(--secondary-background-color) 82%, transparent);
            color: var(--ink);
            transition: border-color .2s ease, box-shadow .2s ease;
        }

        .stTextInput input:focus,
        .stTextArea textarea:focus,
        .stNumberInput input:focus {
            border-color: var(--teal);
            box-shadow: 0 0 0 3px color-mix(in srgb, var(--primary-color) 15%, transparent);
        }

        /* SELEÇÃO POR RADIO */
        div[role="radiogroup"] label {
            border: 1px solid color-mix(in srgb, var(--primary-color) 27%, var(--line));
            border-radius: 12px;
            background: color-mix(in srgb, var(--primary-color) 7%, var(--secondary-background-color));
            padding: .6rem .8rem;
            transition: border-color .2s ease, background .2s ease, transform .2s ease;
        }

        div[role="radiogroup"] label:hover {
            border-color: var(--primary-color);
            background: color-mix(in srgb, var(--primary-color) 15%, var(--secondary-background-color));
            transform: translateY(-1px);
        }

        div[role="radiogroup"] label:has(input:checked) {
            border-color: var(--primary-color);
            background: color-mix(in srgb, var(--primary-color) 19%, var(--secondary-background-color));
            box-shadow: 0 4px 13px color-mix(in srgb, var(--primary-color) 11%, transparent);
        }

        /* BARRA DE PROGRESSO */
        [data-testid="stProgressBar"] > div > div {
            background: linear-gradient(90deg, var(--primary-color), color-mix(in srgb, var(--primary-color) 55%, white));
            border-radius: 999px;
        }

        [data-testid="stProgressBar"] > div {
            border-radius: 999px;
            background: color-mix(in srgb, var(--primary-color) 11%, var(--secondary-background-color));
        }

        /* ALERTAS */
        [data-testid="stAlert"] {
            border: 1px solid color-mix(in srgb, var(--primary-color) 27%, var(--line));
            border-radius: 14px;
            background: color-mix(in srgb, var(--primary-color) 6%, var(--secondary-background-color));
            box-shadow: 0 5px 15px color-mix(in srgb, var(--text-color) 5%, transparent);
        }

        /* UPLOAD DE ARQUIVOS */
        [data-testid="stFileUploader"] section {
            border: 1px dashed color-mix(in srgb, var(--primary-color) 48%, var(--line));
            border-radius: 16px;
            background: color-mix(in srgb, var(--secondary-background-color) 76%, transparent);
            transition: border-color .2s ease, background .2s ease;
        }

        [data-testid="stFileUploader"] section:hover {
            border-color: var(--primary-color);
            background: color-mix(in srgb, var(--primary-color) 10%, var(--secondary-background-color));
        }

        /* ETIQUETAS DE TÓPICOS */
        .topic-pill {
            display: inline-flex;
            align-items: center;
            gap: .35rem;
            margin: .15rem 0 .5rem;
            padding: .35rem .75rem;
            border: 1px solid color-mix(in srgb, var(--primary-color) 38%, var(--line));
            border-radius: 999px;
            background: color-mix(in srgb, var(--primary-color) 11%, transparent);
            color: var(--teal-dark);
            font-size: .78rem;
            font-weight: 700;
            box-shadow: 0 3px 10px color-mix(in srgb, var(--text-color) 6%, transparent);
        }

        /* DIVISORES */
        hr {
            border-color: color-mix(in srgb, var(--primary-color) 22%, var(--line));
            opacity: .8;
        }

        /* RESPONSIVIDADE */
        @media (max-width: 700px) {
            .main .block-container { padding: 1rem 1rem 3rem; }
            .hero { padding: 1.4rem; border-radius: 18px; }
            .hero:after { right: .5rem; top: .25rem; font-size: 5rem; }
            .hero h1 { font-size: 1.8rem; }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def renderizar_cabecalho():
    st.markdown(
        """
        <section class="hero">
          <div class="hero-eyebrow">Seu espaço de aprendizagem</div>
          <h1>Estude com perguntas feitas para você</h1>
          <p>Transforme um texto ou PDF em uma prática guiada. Responda no seu ritmo e revise os temas que precisam de mais atenção.</p>
          <div class="hero-tags">
            <span>📄 Texto ou PDF</span>
            <span>🧠 Estudo guiado</span>
            <span>🎯 Simulado interativo</span>
          </div>
        </section>
        """,
        unsafe_allow_html=True,
    )

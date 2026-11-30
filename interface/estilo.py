import streamlit as st


def aplicar_estilo_visual():
    st.markdown(
        """
        <style>
        :root {
            color-scheme: dark;
            --ink: #e4efec;
            --muted: #a0b5b0;
            --teal: #42b8a5;
            --teal-dark: #83d3c3;
            --mint: #1b3838;
            --paper: #0b1518;
            --surface: #132327;
            --surface-raised: #192d31;
            --line: #294348;
            --sun: #d9b46e;
            --glass: rgba(20, 39, 43, .78);
            --glow: rgba(66, 184, 165, .13);
        }

        /* FUNDO GERAL */
        .stApp {
            background:
                radial-gradient(ellipse at 82% 0%, rgba(46, 139, 125, .19), transparent 36%),
                radial-gradient(ellipse at 0% 72%, rgba(31, 91, 91, .13), transparent 42%),
                var(--paper);
            color: var(--ink);
        }

        [data-testid="stHeader"] {
            background: rgba(11, 21, 24, .78);
            backdrop-filter: blur(14px);
        }

        .main .block-container {
            max-width: 1120px;
            padding-top: 2.1rem;
            padding-bottom: 4rem;
        }

        /* BARRA LATERAL */
        [data-testid="stSidebar"] {
            background: linear-gradient(180deg, #122327 0%, #101e22 100%);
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
            background: rgba(66, 184, 165, .09);
        }

        /* TIPOGRAFIA */
        h1, h2, h3 {
            color: var(--ink);
            letter-spacing: -.025em;
        }

        h1 { font-weight: 780; }
        h2, h3 { font-weight: 700; }

        /* CABEÇALHO PRINCIPAL */
        .hero {
            position: relative;
            overflow: hidden;
            padding: 2rem 2.2rem;
            margin: .25rem 0 1.6rem;
            border: 1px solid rgba(91, 190, 171, .27);
            border-radius: 24px;
            background:
                linear-gradient(115deg,
                    rgba(29, 69, 67, .94) 0%,
                    rgba(23, 49, 52, .96) 62%,
                    rgba(53, 48, 38, .82) 100%);
            box-shadow:
                0 14px 38px rgba(0, 0, 0, .24),
                inset 0 1px 0 rgba(224, 255, 247, .07);
            backdrop-filter: blur(16px);
        }

        .hero:after {
            content: "✦";
            position: absolute;
            right: 2.2rem;
            top: .6rem;
            color: rgba(112, 213, 192, .13);
            font-size: 8rem;
            line-height: 1;
            pointer-events: none;
        }

        .hero-eyebrow {
            color: #9adfd0;
            font-size: .74rem;
            font-weight: 800;
            letter-spacing: .14em;
            text-transform: uppercase;
            margin-bottom: .7rem;
        }

        .hero h1 {
            display: inline-block;
            width: fit-content;
            max-width: 100%;
            color: #f0faf7;
            font-size: clamp(1.8rem, 4vw, 2.65rem);
            line-height: 1.15;
            margin: 0 0 .8rem;
            padding: .42rem .72rem;
            border: 1px solid rgba(113, 208, 190, .25);
            border-radius: 15px;
            background: rgba(75, 169, 151, .12);
            box-shadow: 0 4px 18px rgba(0, 0, 0, .10);
            box-decoration-break: clone;
            -webkit-box-decoration-break: clone;
        }

        .hero p {
            color: #c0d2cd;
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
            border: 1px solid rgba(115, 204, 186, .22);
            border-radius: 999px;
            background: rgba(8, 24, 27, .32);
            color: #c7eee5;
            font-size: .78rem;
            font-weight: 650;
            padding: .38rem .75rem;
            backdrop-filter: blur(8px);
            transition: .2s ease;
        }

        .hero-tags span:hover {
            border-color: rgba(110, 218, 196, .55);
            background: rgba(66, 184, 165, .16);
            transform: translateY(-2px);
        }

        /* CARTÕES E CONTAINERS */
        [data-testid="stVerticalBlockBorderWrapper"] {
            border: 1px solid rgba(93, 151, 147, .25) !important;
            border-radius: 18px !important;
            background: rgba(20, 39, 43, .76) !important;
            box-shadow:
                0 9px 26px rgba(0, 0, 0, .17),
                inset 0 1px 0 rgba(224, 255, 247, .035);
            backdrop-filter: blur(12px);
            transition: border-color .2s ease, box-shadow .2s ease;
        }

        [data-testid="stVerticalBlockBorderWrapper"]:hover {
            border-color: rgba(83, 190, 170, .43) !important;
            box-shadow: 0 12px 30px rgba(0, 0, 0, .22);
        }

        /* MÉTRICAS */
        [data-testid="stMetric"] {
            background: rgba(37, 83, 79, .25);
            border: 1px solid rgba(86, 184, 165, .28);
            border-radius: 17px;
            padding: 1rem 1.1rem;
            box-shadow: 0 6px 18px rgba(0, 0, 0, .13);
            transition: transform .2s ease, border-color .2s ease;
        }

        [data-testid="stMetric"]:hover {
            transform: translateY(-3px);
            border-color: rgba(91, 207, 183, .58);
        }

        [data-testid="stMetricLabel"] { color: var(--muted); }
        [data-testid="stMetricValue"] {
            color: #91ddcd;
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
            color: #a4b9b4;
            font-weight: 650;
            transition: .2s ease;
        }

        button[data-baseweb="tab"]:hover {
            color: #d3eee7;
            background: rgba(66, 184, 165, .08);
            border-color: rgba(66, 184, 165, .20);
        }

        button[data-baseweb="tab"][aria-selected="true"] {
            color: #a2e6d8;
            background: rgba(66, 184, 165, .13);
            border: 1px solid rgba(91, 190, 171, .30);
            box-shadow: 0 3px 14px rgba(0, 0, 0, .12);
        }

        /* BOTÕES */
        .stButton > button {
            border-radius: 13px;
            border: 1px solid rgba(91, 190, 171, .32);
            background: rgba(52, 115, 105, .20);
            color: #bce9df;
            font-weight: 700;
            padding: .55rem 1rem;
            box-shadow: 0 4px 12px rgba(0, 0, 0, .12);
            transition: background .2s ease, transform .2s ease, box-shadow .2s ease;
        }

        .stButton > button:hover {
            border-color: rgba(105, 218, 194, .68);
            background: rgba(66, 184, 165, .25);
            color: #e5faf4;
            box-shadow: 0 7px 18px rgba(0, 0, 0, .20);
            transform: translateY(-2px);
        }

        .stButton > button:active { transform: translateY(0); }

        .stButton > button[kind="primary"] {
            background: linear-gradient(135deg, #258f80, #24776f);
            border: 1px solid #4ab8a5;
            color: #f4fffc;
            box-shadow: 0 5px 17px rgba(26, 137, 121, .25);
        }

        .stButton > button[kind="primary"]:hover {
            background: linear-gradient(135deg, #31a795, #27897e);
            border-color: #7addc9;
            color: white;
            box-shadow: 0 8px 22px rgba(35, 160, 141, .30);
        }

        /* CAMPOS DE TEXTO */
        .stTextInput input,
        .stTextArea textarea,
        .stNumberInput input {
            border: 1px solid rgba(91, 167, 157, .30);
            border-radius: 12px;
            background: rgba(12, 27, 31, .72);
            color: var(--ink);
            transition: border-color .2s ease, box-shadow .2s ease;
        }

        .stTextInput input:focus,
        .stTextArea textarea:focus,
        .stNumberInput input:focus {
            border-color: var(--teal);
            box-shadow: 0 0 0 3px rgba(66, 184, 165, .14);
        }

        /* SELEÇÃO POR RADIO */
        div[role="radiogroup"] label {
            border: 1px solid rgba(91, 167, 157, .25);
            border-radius: 12px;
            background: rgba(31, 62, 64, .42);
            padding: .6rem .8rem;
            transition: border-color .2s ease, background .2s ease, transform .2s ease;
        }

        div[role="radiogroup"] label:hover {
            border-color: rgba(91, 207, 183, .65);
            background: rgba(66, 184, 165, .13);
            transform: translateY(-1px);
        }

        div[role="radiogroup"] label:has(input:checked) {
            border-color: rgba(91, 207, 183, .70);
            background: rgba(66, 184, 165, .18);
            box-shadow: 0 4px 13px rgba(0, 0, 0, .13);
        }

        /* BARRA DE PROGRESSO */
        [data-testid="stProgressBar"] > div > div {
            background: linear-gradient(90deg, #258f80, #66cbb5);
            border-radius: 999px;
        }

        [data-testid="stProgressBar"] > div {
            border-radius: 999px;
            background: rgba(66, 184, 165, .12);
        }

        /* ALERTAS */
        [data-testid="stAlert"] {
            border: 1px solid rgba(91, 167, 157, .25);
            border-radius: 14px;
            background: rgba(25, 49, 52, .76);
            box-shadow: 0 5px 15px rgba(0, 0, 0, .12);
        }

        /* UPLOAD DE ARQUIVOS */
        [data-testid="stFileUploader"] section {
            border: 1px dashed rgba(105, 190, 174, .48);
            border-radius: 16px;
            background: rgba(18, 39, 43, .58);
            transition: border-color .2s ease, background .2s ease;
        }

        [data-testid="stFileUploader"] section:hover {
            border-color: #65cbb7;
            background: rgba(66, 184, 165, .10);
        }

        /* ETIQUETAS DE TÓPICOS */
        .topic-pill {
            display: inline-flex;
            align-items: center;
            gap: .35rem;
            margin: .15rem 0 .5rem;
            padding: .35rem .75rem;
            border: 1px solid rgba(91, 190, 171, .32);
            border-radius: 999px;
            background: rgba(66, 184, 165, .12);
            color: #aee8dc;
            font-size: .78rem;
            font-weight: 700;
            box-shadow: 0 3px 10px rgba(0, 0, 0, .10);
        }

        /* DIVISORES */
        hr {
            border-color: rgba(91, 167, 157, .24);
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

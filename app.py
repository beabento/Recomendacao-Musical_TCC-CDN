"""Interface Streamlit do recomendador musical (TCC II).

Como rodar:  streamlit run app.py
"""
from urllib.parse import quote_plus

import pandas as pd
import streamlit as st

from recomendador import FAMILIAS, Recomendador

st.set_page_config(page_title="Recomendador musical", page_icon=":material/graphic_eq:", layout="wide")
# Texto escuro nos botões verdes, para melhorar a leitura
st.markdown("<style>button[kind='primary']:enabled, button[kind='primary']:enabled p {color: #000000;}</style>",
            unsafe_allow_html=True)

try:
    from streamlit_searchbox import st_searchbox
except ImportError:          # sem a biblioteca, a busca usa um campo de texto + lista de opções
    st_searchbox = None


# ------------------------------------------------------------------ nomes em linguagem simples
FORMAS_DE_COMPARAR = {
    "Pelo som (recomendado)": "Atributos de som (9)",
    "Pelo perfil estatístico completo": "PCA (10 PCs)",
}
# Intensidade do espaço para músicas menos conhecidas: fração mínima de vagas reservadas (cota)
INTENSIDADES = {"Um pouco": 0.2, "Médio": 0.3, "Bastante": 0.5}

NOMES_GRUPOS = {0: "Calmas e acústicas", 1: "Com muita voz falada", 2: "Animadas e intensas"}

NOMES_FAMILIAS = {
    "oldrock": "Rock clássico e blues", "rock_alternative": "Rock alternativo e punk",
    "indie_pop": "Indie", "metal_heavy": "Metal e rock pesado", "electronic_dance": "Eletrônica",
    "house_music": "House", "techno_trance": "Techno e trance", "urban_black_music": "Jazz, soul, funk e hip-hop",
    "pop_mainstream": "Pop", "latin_music": "Música latina", "brazilian_music": "Música brasileira",
    "reggae_caribbean": "Reggae e ritmos caribenhos", "roots_acoustic": "Acústico, folk e country",
    "classical": "Clássica e piano", "asian_pop": "Pop asiático", "world_music": "Músicas do mundo",
    "european_language_music": "Em francês, alemão ou espanhol", "children_family": "Infantil",
    "ambient_relaxation": "Relaxamento e ambiente", "gospel": "Gospel", "guitar": "Violão e guitarra",
    "sad": "Músicas tristes", "comedy": "Comédia",
}

NOMES_ATRIBUTOS = {
    "danceability": "Dançante", "energy": "Energia", "loudness": "Volume (dB)", "speechiness": "Voz falada",
    "acousticness": "Acústico", "instrumentalness": "Instrumental", "liveness": "Jeito de ao vivo",
    "valence": "Clima positivo", "tempo": "Ritmo (batidas por min.)",
}


@st.cache_resource(show_spinner="Preparando o catálogo de músicas (pode levar uns 30 segundos)...")
def carregar():
    return Recomendador()


@st.cache_data(show_spinner="Comparando os filtros em 500 músicas...")
def efeito_dos_filtros():
    return carregar().avaliar_filtros()


rec = carregar()


def link_youtube(musica, artistas):
    return "https://www.youtube.com/results?search_query=" + quote_plus(f"{musica} {str(artistas).split(';')[0]}")


def nomes_das_familias(posicao):
    return ", ".join(NOMES_FAMILIAS.get(f, f) for f in rec.familias_da_obra(posicao)) or "não identificado"


def tabela_de_musicas(musicas):
    """Mostra uma lista de músicas com links para ouvir."""
    musicas = musicas.copy()
    musicas["youtube"] = [link_youtube(m, a) for m, a in zip(musicas["track_name"], musicas["artists"])]
    musicas["spotify"] = "https://open.spotify.com/track/" + musicas["track_id"]
    musicas["artists"] = musicas["artists"].str.replace(";", ", ")
    musicas["pouco_popular"] = musicas["pouco_popular"].map({True: "Sim", False: ""})
    st.dataframe(
        musicas[["track_name", "artists", "youtube", "spotify", "similaridade", "pouco_popular", "popularity", "track_genre"]],
        hide_index=True, width="stretch",
        column_config={
            "track_name": "Música",
            "artists": "Artista",
            "youtube": st.column_config.LinkColumn("YouTube", display_text="Ouvir"),
            "spotify": st.column_config.LinkColumn("Spotify", display_text="Ouvir"),
            "similaridade": st.column_config.ProgressColumn("Parecida", min_value=0.0, max_value=1.0, format="percent"),
            "pouco_popular": "Pouco conhecida",
            "popularity": st.column_config.NumberColumn("Popularidade", help="De 0 a 100"),
            "track_genre": "Gêneros",
        },
    )


# ================================================================== página 1: recomendar
def pagina_recomendar():
    with st.sidebar:
        st.header("Ajustes")
        manter_genero = st.checkbox("Ficar no mesmo universo de gênero", value=True,
                                    help="Ex.: quem escolhe um rock recebe músicas ligadas ao rock.")
        manter_grupo = st.checkbox("Ficar no mesmo grupo de sonoridade", value=True,
                                   help="Os grupos são: calmas e acústicas, com muita voz falada, animadas e intensas.")
        outro_artista = st.checkbox("Mostrar só outros artistas", value=True)
        sem_incomuns = st.checkbox("Esconder faixas fora do comum", value=True,
                                   help="Ruídos, falas, gravações muito longas e outras faixas bem diferentes do restante.")
        dar_espaco = st.checkbox("Dar espaço a músicas menos conhecidas", value=False,
                                 help="Reserva lugares na lista para músicas pouco populares que também combinam.")
        cota = 0.0
        if dar_espaco:
            # A caixa mostra que este controle pertence à opção marcada acima
            with st.container(border=True, key="espaco"):
                intensidade = st.select_slider("Quanto espaço?", list(INTENSIDADES), value="Médio")
                cota = INTENSIDADES[intensidade]
                # O percentual só aparece quando o mouse está sobre a caixa
                st.markdown(
                    "<style>.st-key-espaco .dica {visibility: hidden; font-size: 0.85rem; opacity: 0.75;}"
                    ".st-key-espaco:hover .dica, .st-key-espaco:focus-within .dica {visibility: visible;}</style>"
                    f"<div class='dica'>Pelo menos {cota:.0%} da lista com músicas pouco conhecidas</div>",
                    unsafe_allow_html=True)
        st.divider()
        n = st.slider("Quantas sugestões?", 5, 20, 10)
        with st.expander("Opções avançadas"):
            forma = st.radio("Como comparar as músicas", list(FORMAS_DE_COMPARAR),
                             help="Veja a página 'Nota técnica' para entender a diferença.")
    espaco = FORMAS_DE_COMPARAR[forma]

    st.title("Descubra músicas parecidas")
    st.write("Escolha uma música que você gosta. O sistema procura outras que **soam parecidas**.")

    semente = None
    if st_searchbox is not None:
        semente = st_searchbox(
            lambda termo: rec.buscar(termo, limite=20) if termo and len(termo) >= 2 else [],
            placeholder="Digite o nome da música ou do artista...",
            key="busca_musica",
            clear_on_submit=False,
        )
    else:
        termo = st.text_input("Digite o nome da música ou do artista e tecle Enter")
        opcoes = rec.buscar(termo, limite=30) if len(termo) >= 2 else []
        if termo and not opcoes:
            st.info("Nenhuma música encontrada.")
        if opcoes:
            semente = st.selectbox("Resultados", opcoes, format_func=lambda o: o[0])[1]

    if st.button("Recomendar", type="primary", disabled=semente is None):
        st.session_state["pedido"] = semente

    if semente is None:
        st.info("Digite pelo menos 2 letras e escolha uma das opções que aparecem.")
        return
    # Mantém o resultado na tela quando o usuário muda um ajuste
    if st.session_state.get("pedido") != semente:
        return

    obra = rec.raw.iloc[semente]
    st.divider()
    st.markdown(f"### {obra['track_name']}  \n**{str(obra['artists']).replace(';', ', ')}**")
    st.write(f"**Universo:** {nomes_das_familias(semente)}  |  "
             f"**Sonoridade:** {NOMES_GRUPOS[int(obra['cluster'])]}  |  "
             f"**Popularidade:** {int(obra['popularity'])} de 100")
    st.markdown(f"[Ouvir no YouTube]({link_youtube(obra['track_name'], obra['artists'])})  ·  "
                f"[Ouvir no Spotify](https://open.spotify.com/track/{obra['track_id']})")
    if rec.anomalo[semente]:
        st.warning("Esta faixa é **fora do comum** no catálogo (por exemplo, ruído, fala ou gravação muito longa). "
                   "As sugestões podem não combinar tão bem.")

    aba_musicas, aba_artistas, aba_bolha = st.tabs(
        ["Músicas parecidas", "Artistas que você pode gostar", "Fora da sua bolha"])

    with aba_musicas:
        musicas = rec.recomendar_musicas(semente, n, espaco, manter_genero, manter_grupo, cota,
                                         outro_artista, sem_incomuns)
        if musicas.empty:
            st.warning("Nada encontrado com esses ajustes. Tente desmarcar um deles na barra lateral.")
        else:
            tabela_de_musicas(musicas)
            if dar_espaco:
                st.caption("Pouco conhecida: está entre as músicas menos populares do catálogo. "
                           "Ela foi sugerida porque soa parecida; isso não é uma avaliação de qualidade.")

    with aba_artistas:
        artistas = rec.recomendar_artistas(semente, n, espaco, manter_genero, manter_grupo, sem_incomuns, cota)
        if artistas.empty:
            st.warning("Nenhum artista encontrado com esses ajustes.")
        else:
            # Na busca do YouTube vai só o primeiro nome de cada colaboração
            artistas["youtube"] = [link_youtube(f, a.split(", ")[0])
                                   for f, a in zip(artistas["exemplo"], artistas["artista"])]
            artistas["pouco_conhecido"] = artistas["pouco_conhecido"].map({True: "Sim", False: ""})
            st.dataframe(
                artistas[["artista", "exemplo", "youtube", "similaridade", "faixas_parecidas", "pouco_conhecido",
                          "generos"]],
                hide_index=True, width="stretch",
                column_config={
                    "artista": "Artista",
                    "exemplo": "Comece por esta música",
                    "youtube": st.column_config.LinkColumn("YouTube", display_text="Ouvir"),
                    "similaridade": st.column_config.ProgressColumn("Parecido", min_value=0.0, max_value=1.0, format="percent"),
                    "faixas_parecidas": "Músicas parecidas",
                    "pouco_conhecido": "Pouco conhecido",
                    "generos": "Gêneros",
                },
            )
            if dar_espaco:
                st.caption("Pouco conhecido: nenhuma música desse artista no catálogo está entre as mais populares.")

    with aba_bolha:
        st.info("Aqui o gênero é deixado de lado de propósito: são músicas que **soam** parecidas, mas vêm de "
                "**outros universos musicais**. Pode haver boas surpresas e também coisas que não têm nada a ver com você.")
        distantes = rec.recomendar_fora_da_bolha(semente, n, espaco, sem_incomuns, cota)
        if distantes.empty:
            st.warning("Nada encontrado fora do universo desta música.")
        else:
            tabela_de_musicas(distantes)
            if dar_espaco:
                st.caption("Pouco conhecida: está entre as músicas menos populares do catálogo.")


# ================================================================== página 2: como funciona
def pagina_como_funciona():
    st.title("Como funciona")
    st.markdown(f"""
O sistema **não sabe nada sobre você** e não usa histórico de escuta. Ele olha apenas para a música escolhida.

**1. Cada música vira uma ficha de números.** São 9 características do som, medidas pelo Spotify: quanto é
dançante, enérgica, acústica, instrumental, o volume, o ritmo, o quanto tem voz falada, o clima (mais alegre ou
mais triste) e se parece gravada ao vivo.

**2. Comparamos as fichas.** Músicas com fichas parecidas "apontam para o mesmo lado" e recebem uma nota alta.
Essa conta se chama *similaridade do cosseno*.

**3. Aplicamos cuidados**, para a sugestão fazer sentido:
- **Universo de gênero:** um rock não deve receber uma trilha de Bollywood só porque as duas são calmas.
- **Grupo de sonoridade:** a sugestão vem do mesmo grande grupo de som (veja a página *Grupos de sonoridade*).
- **Faixas fora do comum:** ruídos, falas e gravações muito longas ficam de fora.

**4. Opcional: espaço para músicas menos conhecidas.** Alguns lugares das três listas são
reservados para quem é pouco popular e também combina. Assim, não é preciso já ser famoso para ser descoberto.

**O que o sistema não faz**
- Não entende letra, idioma, história do artista nem o momento em que você está.
- Não garante que a música seja boa: só que ela soa parecida.
- Não sabe se uma música é lançamento. O catálogo não traz datas, então usamos a **baixa popularidade** como
  aproximação para "pouco conhecida".

O catálogo tem **{f"{len(rec.raw):,}".replace(",", ".")} músicas**.
""")


# ================================================================== página 3: grupos
def pagina_grupos():
    st.title("Grupos de sonoridade")
    st.write("O computador separou as músicas em 3 grupos olhando apenas para as suas características, "
             "sem ninguém dizer a qual grupo cada uma pertence.")
    medias, tamanhos, principais = rec.perfil_grupos()
    for coluna, grupo in zip(st.columns(3), medias.index):
        with coluna:
            st.subheader(NOMES_GRUPOS[int(grupo)])
            st.metric("Músicas no grupo", f"{tamanhos[grupo]:,}".replace(",", "."))
            st.caption(f"Gêneros mais comuns: {principais[grupo]}")

    st.subheader("O que diferencia os grupos")
    escala_0_1 = ["danceability", "energy", "speechiness", "acousticness", "instrumentalness", "liveness", "valence"]
    grafico = medias[escala_0_1].rename(columns=NOMES_ATRIBUTOS, index=NOMES_GRUPOS).T
    st.bar_chart(grafico, stack=False, y_label="Média (0 a 1)")
    tabela = medias.rename(columns=NOMES_ATRIBUTOS, index=NOMES_GRUPOS).T.round(2)
    st.dataframe(tabela, width="stretch")
    st.caption("Os nomes dos grupos foram dados a partir das médias acima.")


# ================================================================== página 4: nota técnica
def pagina_nota_tecnica():
    st.title("Nota técnica: como o sistema foi construído")
    st.markdown("""
### Etapas
1. **Dados:** *Spotify Tracks Dataset*, publicado por Maharshi Pandya (2022) no Kaggle
   ([acessar o dataset](https://www.kaggle.com/datasets/maharshipandya/-spotify-tracks-dataset)), com versões
   repetidas da mesma obra unificadas.
2. **Redução de dimensionalidade (PCA):** 16 variáveis resumidas em 10 componentes (81,1% da variância).
3. **Agrupamento (K-means):** 3 grupos sobre os 10 componentes (coeficiente de silhueta de 0,205, ou seja, grupos
   com bastante sobreposição). Um agrupamento hierárquico em amostra foi usado como conferência.
4. **Anomalias (Isolation Forest):** o 1% de faixas mais atípicas é marcado.
5. **Recomendação:** vizinhos mais próximos por similaridade do cosseno sobre 9 atributos de som padronizados.
6. **Filtros:** famílias de gênero (montadas manualmente), grupo do K-means, anomalias, duração de até 20 minutos
   e proporção de fala de até 0,66. Se a música escolhida já foge de um desses limites, ele não é aplicado a ela.
7. **Músicas menos conhecidas:** uma fração das vagas (cota de 20%, 30% ou 50%) é reservada às faixas pouco
   populares (as cerca de 25% menos populares), sempre entre as 100 mais parecidas. Na lista de artistas, a cota
   vale para artistas cuja música mais popular no catálogo não passa desse limite, entre os encontrados nas 300
   faixas mais parecidas. A lista "Fora da sua bolha" usa a mesma cota de faixas. Se não houver o suficiente,
   entram menos.

**Opção "perfil estatístico completo":** compara as músicas pelos 10 componentes do PCA, que incluem também
popularidade, tom e duração, e não só o som.

### Qual é o papel do agrupamento na recomendação?
O grupo do K-means funciona como um **filtro**: a sugestão precisa estar no mesmo grupo da música escolhida.
A tabela abaixo mede o efeito de cada filtro em 500 músicas sorteadas.
""")
    medidas = efeito_dos_filtros()
    st.dataframe(
        medidas, hide_index=True, width="stretch",
        column_config={
            "configuracao": "Configuração",
            "semelhanca": st.column_config.NumberColumn("Semelhança de som", format="%.3f"),
            "mesmo_genero": st.column_config.NumberColumn("Mesmo universo de gênero", format="percent"),
            "mesmo_grupo": st.column_config.NumberColumn("Mesmo grupo", format="percent"),
            "variedade": st.column_config.NumberColumn("Gêneros diferentes na lista", format="%.1f"),
        },
    )
    base, genero = medidas.iloc[0], medidas.iloc[2]
    virgula = lambda x: f"{x:.3f}".replace(".", ",")
    st.markdown(f"""
**Como ler a tabela**

- **"Ficar no mesmo grupo de sonoridade" muda pouco as sugestões.** Mesmo com essa opção desligada,
  {base['mesmo_grupo']:.0%} delas já vêm do mesmo grupo da música escolhida.
- **"Ficar no mesmo universo de gênero" muda bastante.**
    - **O que se ganha:** todas as sugestões passam a ter gênero em comum com a música escolhida (sem a opção,
      só {base['mesmo_genero']:.0%} têm).
    - **O que se perde:** a lista fica menos variada (de {base['variedade']:.0f} para {genero['variedade']:.0f} gêneros diferentes, em média) e um
      pouco menos parecida no som (a semelhança média cai de {virgula(base['semelhanca'])} para {virgula(genero['semelhanca'])}, numa escala
      em que 1 é o máximo).

Quando uma opção está ligada, o 100% correspondente é apenas a própria regra sendo cumprida; não indica que as
sugestões são melhores.

### Limitações
- Não há dados de usuários: a qualidade das sugestões ainda não foi avaliada com ouvintes.
- A semelhança é medida no mesmo espaço usado para buscar.
- As famílias de gênero são uma escolha da autora e poderiam ser agrupadas de outra forma.
- Popularidade baixa é só uma aproximação para "música nova ou sem histórico".
""")
    with st.expander("Ver as famílias de gênero"):
        st.dataframe(
            pd.DataFrame({"Família": [NOMES_FAMILIAS.get(f, f) for f in FAMILIAS],
                          "Gêneros do dataset": [", ".join(g) for g in FAMILIAS.values()]}),
            hide_index=True, width="stretch",
        )


# ================================================================== menu
pagina = st.navigation([
    st.Page(pagina_recomendar, title="Recomendar", icon=":material/music_note:", default=True),
    st.Page(pagina_como_funciona, title="Como funciona", icon=":material/help:", url_path="como-funciona"),
    st.Page(pagina_grupos, title="Grupos de sonoridade", icon=":material/category:", url_path="grupos"),
    st.Page(pagina_nota_tecnica, title="Nota técnica", icon=":material/bar_chart:", url_path="nota-tecnica"),
])
pagina.run()

st.divider()
st.caption("Este aplicativo é fruto do TCC realizado por Beatriz Gonçalves Bento (Béa Bento) 'Recomendação Musical Baseada Em Conteúdo Com Aprendizado Não Supervisionado: Um Estudo Com o Spotify Tracks Dataset', para a conclusão do curso de Bacharel em Ciência de Dados para Negócios pela Universidade Federal da Paraíba. João Pessoa, 2026.")

"""Lógica do recomendador musical (usada pelo app Streamlit).

Reúne, em funções, o que foi construído no notebook "TCC 2 - Parte 5 - Recomendação":
filtro de qualidade, famílias de gênero, busca por vizinhos (cosseno) e cota
para músicas pouco populares.
"""
import unicodedata
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler

PASTA = Path(__file__).parent

# Os 9 atributos de som usados para medir semelhança
COLUNAS_SOM = [
    "danceability", "energy", "loudness", "speechiness", "acousticness",
    "instrumentalness", "liveness", "valence", "tempo",
]

# Limites do filtro de qualidade (vindos da análise de anomalias, Parte 4)
DURACAO_MAX_MIN = 20
SPEECHINESS_MAX = 0.66

# Famílias de gênero agrupadas manualmente por semelhança conceitual
FAMILIAS = {
    "oldrock": ['rockabilly', 'rock-n-roll', 'blues', 'british', 'psych-rock', 'rock'],
    "rock_alternative": ['alt-rock', 'alternative', 'emo', 'garage', 'grunge', 'goth', 'punk', 'punk-rock', 'rock'],
    "indie_pop": ['indie', 'indie-pop', 'power-pop', 'synth-pop'],
    "metal_heavy": ['black-metal', 'death-metal', 'grindcore', 'hard-rock', 'heavy-metal', 'metal', 'metalcore', 'industrial', 'hardcore'],
    "electronic_dance": ['breakbeat', 'club', 'dance', 'drum-and-bass', 'dubstep', 'edm', 'electro', 'electronic', 'groove', 'idm', 'j-dance', 'party', 'trip-hop'],
    "house_music": ['chicago-house', 'deep-house', 'house', 'progressive-house'],
    "techno_trance": ['detroit-techno', 'hardstyle', 'minimal-techno', 'techno', 'trance'],
    "urban_black_music": ['jazz', 'hip-hop', 'r-n-b', 'soul', 'funk'],
    "pop_mainstream": ['pop', 'pop-film', 'dance', 'disco', 'happy', 'romance', 'show-tunes', 'swedish'],
    "latin_music": ['latin', 'latino', 'reggaeton', 'salsa', 'tango'],
    "brazilian_music": ['brazil', 'forro', 'mpb', 'pagode', 'samba', 'sertanejo'],
    "reggae_caribbean": ['dancehall', 'dub', 'reggae', 'ska'],
    "roots_acoustic": ['acoustic', 'bluegrass', 'blues', 'country', 'folk', 'honky-tonk', 'rockabilly', 'singer-songwriter', 'songwriter'],
    "classical": ['classical', 'opera', 'piano'],
    "asian_pop": ['anime', 'cantopop', 'j-idol', 'j-pop', 'j-rock', 'k-pop', 'mandopop'],
    "world_music": ['afrobeat', 'indian', 'iranian', 'malay', 'turkish', 'world-music'],
    "european_language_music": ['french', 'german', 'spanish'],
    "children_family": ['children', 'disney', 'kids'],
    "ambient_relaxation": ['ambient', 'chill', 'new-age', 'sleep', 'study'],
    "gospel": ['gospel'],
    "guitar": ['guitar'],
    "sad": ['sad'],
    "comedy": ['comedy'],
}

ESPACOS = ["Atributos de som (9)", "PCA (10 PCs)"]


def _sem_acento(texto):
    """Minúsculas e sem acentos, para a busca não depender da grafia."""
    texto = unicodedata.normalize("NFKD", str(texto))
    return "".join(c for c in texto if not unicodedata.combining(c)).lower()


class Recomendador:
    def __init__(self):
        # Carrega as duas tabelas (mesma ordem de linhas: cada linha = uma obra)
        pc = pd.read_csv(PASTA / "spotify_pca_clusters_sem_duplicados.csv")
        raw = pd.read_csv(PASTA / "spotify_raw_sem_duplicados.csv")
        assert len(pc) == len(raw), "Os arquivos precisam ter o mesmo número de linhas"
        raw["cluster"] = pc["cluster"].values
        self.raw = raw

        # Filtro de qualidade (cada limite separado, para a exceção da semente)
        self.duracao_ok = (raw["duration_ms"] <= DURACAO_MAX_MIN * 60_000).values
        self.fala_ok = (raw["speechiness"] <= SPEECHINESS_MAX).values
        self.cluster = raw["cluster"].values
        self.artistas = raw["artists"].values

        # Os dois espaços de atributos, normalizados (produto escalar = cosseno)
        x_pca = pc[[c for c in pc.columns if c.startswith("PC")]].values
        x_som = StandardScaler().fit_transform(raw[COLUNAS_SOM])
        self.vetores = {
            "PCA (10 PCs)": x_pca / np.linalg.norm(x_pca, axis=1, keepdims=True),
            "Atributos de som (9)": x_som / np.linalg.norm(x_som, axis=1, keepdims=True),
        }

        # Anomalias (Parte 4): Isolation Forest no espaço PCA, com a mesma configuração do notebook
        iso = IsolationForest(contamination=0.01, random_state=42, n_jobs=-1)
        self.anomalo = iso.fit_predict(x_pca) == -1
        # Escore de normalidade: quanto menor, mais atípica é a obra
        self.escore_anomalia = iso.decision_function(x_pca)

        # Matriz obra x família de gênero
        self.nomes_familias = list(FAMILIAS)
        familias_do_genero = {}
        for pos_familia, lista in enumerate(FAMILIAS.values()):
            for g in lista:
                familias_do_genero.setdefault(g, []).append(pos_familia)
        self.familia_obra = np.zeros((len(raw), len(FAMILIAS)), dtype=np.float32)
        for pos, generos in enumerate(raw["track_genre"].fillna("").str.split(", ")):
            for g in generos:
                for pos_familia in familias_do_genero.get(g, []):
                    self.familia_obra[pos, pos_familia] = 1
        self.tem_familia = self.familia_obra.sum(axis=1) > 0

        # Popularidade: percentil de cada obra e marcação de "pouco popular" (25% menos populares)
        self.limite_baixa_pop = raw["popularity"].quantile(0.25)
        self.baixa = (raw["popularity"] <= self.limite_baixa_pop).values

        # Artista pouco conhecido: nem a música mais popular dele no catálogo passa do limite
        por_artista = pd.DataFrame({"artista": raw["artists"].fillna("").str.split(";"),
                                    "popularidade": raw["popularity"]}).explode("artista")
        maxima = por_artista.groupby(por_artista["artista"].str.strip())["popularidade"].max()
        self.artistas_pouco_conhecidos = set(maxima[maxima <= self.limite_baixa_pop].index)

        # Texto para a busca (música + artista), sem acentos
        self.texto_busca = (raw["track_name"].fillna("") + " " + raw["artists"].fillna("")).map(_sem_acento)
        self.popularidade = raw["popularity"].values

    # ------------------------------------------------------------------ busca
    def buscar(self, termo, limite=20):
        """Procura obras cujo nome ou artista contenha todas as palavras digitadas.
        Devolve lista de (rótulo, posição), das mais populares para as menos."""
        palavras = _sem_acento(termo).split()
        if not palavras:
            return []
        ok = np.ones(len(self.texto_busca), dtype=bool)
        for p in palavras:
            ok &= self.texto_busca.str.contains(p, regex=False).values
        pos = np.flatnonzero(ok)
        pos = pos[np.argsort(-self.popularidade[pos], kind="stable")][:limite]
        return [(self.rotulo(i), int(i)) for i in pos]

    def rotulo(self, i):
        r = self.raw.iloc[i]
        return f"{r['track_name']} — {r['artists']}  ({r['track_genre']})"

    def familias_da_obra(self, i):
        return [n for n, ligado in zip(self.nomes_familias, self.familia_obra[i]) if ligado]

    # ------------------------------------------------------------- candidatos
    def candidatos(self, semente, espaco="Atributos de som (9)", k=100,
                   usar_familia=True, usar_cluster=True, excluir_mesmo_artista=False,
                   excluir_anomalias=False, fora_da_bolha=False):
        """As k obras elegíveis mais parecidas com a semente: (posições, similaridades)."""
        vetores = self.vetores[espaco]
        sim = vetores @ vetores[semente]
        ok = np.ones(len(sim), dtype=bool)
        ok[semente] = False
        # Cada filtro de qualidade só vale se a semente também o respeita
        if self.duracao_ok[semente]:
            ok &= self.duracao_ok
        if self.fala_ok[semente]:
            ok &= self.fala_ok
        # Filtro por anomalia: tira as obras atípicas, exceto se a própria semente for atípica
        if excluir_anomalias and not self.anomalo[semente]:
            ok &= ~self.anomalo
        if usar_cluster:
            ok &= self.cluster == self.cluster[semente]
        if usar_familia and self.tem_familia[semente]:
            ok &= (self.familia_obra @ self.familia_obra[semente]) > 0
        if excluir_mesmo_artista:
            ok &= self.artistas != self.artistas[semente]
        # "Fora da bolha": só obras sem nenhuma família de gênero em comum com a semente
        if fora_da_bolha:
            ok &= self.tem_familia & ((self.familia_obra @ self.familia_obra[semente]) == 0)
        pos = np.flatnonzero(ok)
        if len(pos) > k:
            pos = pos[np.argpartition(-sim[pos], k)[:k]]
        pos = pos[np.argsort(-sim[pos], kind="stable")]
        return pos, sim[pos]

    # ------------------------------------------------------------------- cota
    def escolher(self, idx_cand, sim_cand, n=10, cota=0.0):
        """Reserva uma fração das vagas (cota) para pouco populares, mantendo a ordem de semelhança."""
        idx_cand = np.asarray(idx_cand)
        sim_cand = np.asarray(sim_cand)
        vagas = int(np.ceil(cota * n))
        escolhidos = list(np.flatnonzero(self.baixa[idx_cand])[:vagas])
        for j in range(len(idx_cand)):
            if len(escolhidos) >= n:
                break
            if j not in escolhidos:
                escolhidos.append(j)
        posicoes = np.array(sorted(escolhidos[:n]), dtype=int)
        return idx_cand[posicoes], sim_cand[posicoes]

    # ------------------------------------------------------------- músicas
    def recomendar_musicas(self, semente, n=10, espaco="Atributos de som (9)", usar_familia=True,
                           usar_cluster=True, cota=0.0, excluir_mesmo_artista=False,
                           excluir_anomalias=False):
        idx, sim = self.candidatos(semente, espaco, 100, usar_familia, usar_cluster, excluir_mesmo_artista,
                                   excluir_anomalias)
        idx, sim = self.escolher(idx, sim, n, cota)
        tabela = self.raw.iloc[idx][["track_name", "artists", "track_genre", "popularity", "track_id"]].copy()
        tabela["similaridade"] = np.round(sim, 3)
        tabela["pouco_popular"] = self.baixa[idx]
        return tabela.reset_index(drop=True)

    # ------------------------------------------------------------- artistas
    def recomendar_artistas(self, semente, n=10, espaco="Atributos de som (9)", usar_familia=True,
                            usar_cluster=True, excluir_anomalias=False, cota=0.0):
        """Ranking de artistas a partir das 300 obras mais parecidas com a semente.
        Nota do artista = média das similaridades das (até 3) melhores faixas dele entre os candidatos.
        Colaboradores indicados pela mesma faixa aparecem juntos, numa linha só.
        A cota reserva vagas para artistas pouco conhecidos."""
        colunas = ["artista", "similaridade", "faixas_parecidas", "exemplo", "generos", "pouco_conhecido"]
        idx, sim = self.candidatos(semente, espaco, 300, usar_familia, usar_cluster,
                                   excluir_anomalias=excluir_anomalias)
        da_semente = {a.strip() for a in str(self.artistas[semente]).split(";")}
        linhas = []
        for i, s in zip(idx, sim):
            for artista in (a.strip() for a in str(self.artistas[i]).split(";")):
                if artista and artista not in da_semente:
                    linhas.append((artista, s, i, self.raw.iloc[i]["track_name"], self.raw.iloc[i]["track_genre"]))
        if not linhas:
            return pd.DataFrame(columns=colunas)
        df = pd.DataFrame(linhas, columns=["artista", "sim", "posicao", "faixa", "generos"])
        df = df.sort_values("sim", ascending=False, kind="stable")
        agrupado = df.groupby("artista", sort=False).agg(
            similaridade=("sim", lambda x: float(np.mean(x.head(3)))),
            faixas_parecidas=("sim", "size"),
            posicao=("posicao", "first"),
            exemplo=("faixa", "first"),
            generos=("generos", "first"),
        ).reset_index()
        agrupado["pouco_conhecido"] = agrupado["artista"].isin(self.artistas_pouco_conhecidos)
        agrupado = agrupado.sort_values(["similaridade", "faixas_parecidas"], ascending=False, kind="stable")
        # Junta numa linha os artistas cuja melhor faixa é a mesma (colaborações).
        # A linha só conta como pouco conhecida se todos os colaboradores forem.
        juntos = agrupado.groupby("posicao", sort=False).agg(
            artista=("artista", ", ".join),
            similaridade=("similaridade", "first"),
            faixas_parecidas=("faixas_parecidas", "max"),
            exemplo=("exemplo", "first"),
            generos=("generos", "first"),
            pouco_conhecido=("pouco_conhecido", "all"),
        ).reset_index(drop=True)
        # Cota: primeiro as vagas reservadas, depois as melhores restantes, mantendo a ordem
        vagas = int(np.ceil(cota * n))
        escolhidos = list(np.flatnonzero(juntos["pouco_conhecido"].values)[:vagas])
        for j in range(len(juntos)):
            if len(escolhidos) >= n:
                break
            if j not in escolhidos:
                escolhidos.append(j)
        tabela = juntos.iloc[sorted(escolhidos[:n])][colunas].reset_index(drop=True)
        tabela["similaridade"] = tabela["similaridade"].round(3)
        return tabela

    # ---------------------------------------------------------- fora da bolha
    def recomendar_fora_da_bolha(self, semente, n=10, espaco="Atributos de som (9)", excluir_anomalias=True,
                                 cota=0.0):
        """Músicas de som parecido, mas de outros universos de gênero (uma por artista)."""
        idx, sim = self.candidatos(semente, espaco, 300, usar_familia=False, usar_cluster=False,
                                   excluir_mesmo_artista=True, excluir_anomalias=excluir_anomalias,
                                   fora_da_bolha=True)
        # Mantém só a faixa mais parecida de cada artista, para variar mais
        vistos, escolhidos = set(), []
        for j, i in enumerate(idx):
            artista = str(self.artistas[i]).split(";")[0]
            if artista not in vistos:
                vistos.add(artista)
                escolhidos.append(j)
        # Entre uma faixa por artista, aplica a cota de pouco populares
        idx, sim = self.escolher(idx[escolhidos], sim[escolhidos], n, cota)
        tabela = self.raw.iloc[idx][["track_name", "artists", "track_genre", "popularity", "track_id"]].copy()
        tabela["similaridade"] = np.round(sim, 3)
        tabela["pouco_popular"] = self.baixa[idx]
        return tabela.reset_index(drop=True)

    # --------------------------------------------------- informações dos grupos
    def perfil_grupos(self):
        """Média de cada atributo de som por cluster e os gêneros mais frequentes."""
        medias = self.raw.groupby("cluster")[COLUNAS_SOM].mean()
        tamanhos = self.raw["cluster"].value_counts().sort_index()
        generos = self.raw[["cluster", "track_genre"]].assign(g=self.raw["track_genre"].str.split(", ")).explode("g")
        principais = generos.groupby("cluster")["g"].agg(lambda x: ", ".join(x.value_counts().head(8).index))
        return medias, tamanhos, principais

    # ------------------------------------------------------- efeito dos filtros
    def avaliar_filtros(self, n_sementes=500, n=10, semente_sorteio=42):
        """Compara as listas com e sem cada filtro, em músicas sorteadas (mesma amostra para todos)."""
        rng = np.random.default_rng(semente_sorteio)
        sementes = rng.choice(np.flatnonzero(self.duracao_ok & self.fala_ok), n_sementes, replace=False)
        juiz = self.vetores["Atributos de som (9)"]
        generos = self.raw["track_genre"].str.split(", ").values
        configuracoes = {
            "Só o som": (False, False),
            "Som + grupo de sonoridade": (False, True),
            "Som + universo de gênero": (True, False),
            "Som + gênero + grupo": (True, True),
        }
        linhas = []
        for nome, (usar_familia, usar_cluster) in configuracoes.items():
            medidas = []
            for s in sementes:
                idx, _ = self.candidatos(int(s), k=n, usar_familia=usar_familia, usar_cluster=usar_cluster)
                medidas.append((
                    (juiz[idx] @ juiz[s]).mean(),
                    ((self.familia_obra[idx] @ self.familia_obra[s]) > 0).mean(),
                    (self.cluster[idx] == self.cluster[s]).mean(),
                    len({g for i in idx for g in generos[i]}),
                ))
            sim, familia, grupo, variedade = np.mean(medidas, axis=0)
            linhas.append({"configuracao": nome, "semelhanca": sim, "mesmo_genero": familia,
                           "mesmo_grupo": grupo, "variedade": variedade})
        return pd.DataFrame(linhas)

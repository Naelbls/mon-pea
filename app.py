from portefeuille import calculer_positions_depuis_transactions, compter_ordres_annee
from graphiques import afficher_onglet_graphiques
from datetime import datetime
from urllib.parse import quote
from zoneinfo import ZoneInfo

import feedparser
import pandas as pd
import plotly.express as px
import streamlit as st
import yfinance as yf

st.set_page_config(page_title="Mon PEA - Cockpit", page_icon="📈", layout="wide")

# --- PARAMÈTRES UTILISATEUR ---
ORDRES_PASSES_2026 = 11
OBJECTIF_ORDRES_2026 = 12
CIBLE_ALLOCATION = {"États-Unis": 50.0, "Europe": 25.0, "Pays émergents": 18.0, "Autres développés": 7.0}

CANDIDATS_2027 = [
    "Tous les candidats (Campagne 2027)",
    "David Lisnard",
    "Marine Le Pen",
    "Jean-Luc Mélenchon",
    "Édouard Philippe",
    "Raphaël Glucksmann",
    "Bruno Retailleau",
    "Gabriel Attal",
    "Éric Zemmour",
    "Dominique de Villepin",
    "Xavier Bertrand",
    "Fabien Roussel",
    "Marine Tondelier",
    "Delphine Batho",
    "Nicolas Dupont-Aignan",
    "François Asselineau",
    "Florian Philippot",
    "Nathalie Arthaud",
    "Teddy Riner",
    "Bernard Cazeneuve",
    "François Ruffin",
    "Anasse Kazib",
    "Selma Labib",
    "Antoine Mikolajczak",
    "Natacha Polony",
    "Juan Branco",
]

MACRO_TICKERS = {
    "CAC 40": ("^FCHI", " pts"),
    "S&P 500": ("^GSPC", " pts"),
    "EUR / USD": ("EURUSD=X", ""),
    "Taux US 10 ans": ("^TNX", " %"),
    "VIX (Stress)": ("^VIX", ""),
}


def frais_ca(montant: float) -> float:
    if montant <= 0:
        return 0.0
    if montant <= 500:
        return montant * 0.0048
    if montant <= 1000:
        return montant * 0.0018
    return montant * 0.0012


def lire_cle_gemini() -> str:
    try:
        return st.secrets.get("GEMINI_API_KEY", "").strip()
    except Exception:
        return ""


@st.cache_data(ttl=300)
def recuperer_cours_et_drawdown(tickers: list[str]) -> dict:
    resultats = {}
    for t in tickers:
        try:
            hist = yf.Ticker(t).history(period="1y")
            if not hist.empty:
                dernier = float(hist["Close"].iloc[-1])
                prec = float(hist["Close"].iloc[-2]) if len(hist) >= 2 else dernier
                var_jour = ((dernier - prec) / prec * 100) if prec else 0.0
                plus_haut = float(hist["High"].max())
                drawdown = ((dernier - plus_haut) / plus_haut * 100) if plus_haut else 0.0
                resultats[t] = {
                    "cours": dernier,
                    "var_jour": var_jour,
                    "plus_haut": plus_haut,
                    "drawdown": drawdown,
                    "live": True,
                }
            else:
                resultats[t] = {"cours": None, "var_jour": 0.0, "plus_haut": None, "drawdown": 0.0, "live": False}
        except Exception:
            resultats[t] = {"cours": None, "var_jour": 0.0, "plus_haut": None, "drawdown": 0.0, "live": False}
    return resultats


@st.cache_data(ttl=600)
def recuperer_macro() -> dict:
    res = {}
    for nom, (ticker, unite) in MACRO_TICKERS.items():
        try:
            hist = yf.Ticker(ticker).history(period="5d")
            if not hist.empty:
                val = float(hist["Close"].iloc[-1])
                prec = float(hist["Close"].iloc[-2]) if len(hist) >= 2 else val
                var = ((val - prec) / prec * 100) if prec else 0.0
                res[nom] = {"val": val, "var": var, "unite": unite}
        except Exception:
            pass
    return res


@st.cache_data(ttl=1800)
def lire_google_news(requete: str, limite: int = 8) -> list[dict]:
    url = f"https://news.google.com/rss/search?q={quote(requete)}&hl=fr&gl=FR&ceid=FR:fr"
    feed = feedparser.parse(url)
    articles = []
    for entry in feed.entries[:limite]:
        source = entry.source.title if hasattr(entry, "source") and hasattr(entry.source, "title") else "Presse"
        articles.append({
            "titre": entry.get("title", ""),
            "lien": entry.get("link", ""),
            "date": entry.get("published", "")[:22],
            "source": source,
        })
    return articles


@st.cache_data(ttl=14400)
def generer_briefing_ia(api_key: str, resume_pea: str, titres_marches: list[str], titres_politique: list[str]) -> str:
    from google import genai

    client = genai.Client(api_key=api_key)
    prompt = f"""
Tu es un analyste financier et veilleur macro-politique pour un investisseur particulier français sur PEA (horizon long terme).
Voici l'état actuel de son PEA :
{resume_pea}

Derniers titres Marchés / Bourse / Macro :
{chr(10).join('- ' + t for t in titres_marches)}

Derniers titres Politique française & Présidentielle 2027 :
{chr(10).join('- ' + t for t in titres_politique)}

Produis un briefing concis, factuel et neutre en français, structuré exactement en 3 sections courtes :
1. **Impact Marchés sur ton PEA** (3 points max, en citant les lignes concernées : MSCI World, S&P 500, Émergents, Thales, STOXX 600 ; précise si c'est du Bruit, À suivre ou Important).
2. **Veille Présidentielle 2027 & Fiscalité** (3 points max sur les candidats, la trajectoire budgétaire/OAT ou la fiscalité de l'épargne/PEA).
3. **Pistes de réflexion pour le prochain ordre** (2 à 3 lignes pragmatiques sur le rééquilibrage et les replis éventuels, en rappelant qu'il ne s'agit pas d'un conseil financier réglementé).
"""
    erreurs = []
    for modele in ["gemini-3.8-flash", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite"]:
        try:
            reponse = client.models.generate_content(model=modele, contents=prompt)
            if reponse and reponse.text:
                return reponse.text
        except Exception as e:
            erreurs.append(f"- `{modele}` : {e}")

    # Si aucun n'a répondu, on demande à l'API la liste exacte des modèles accessibles sur ta clé
    try:
        dispos = [m.name for m in client.models.list() if "gemini" in m.name.lower()][:10]
        liste_dispos = "\n".join(f"- `{m}`" for m in dispos)
    except Exception as e:
        liste_dispos = f"(impossible de lister les modèles : {e})"

    return (
        "**Erreurs rencontrées :**\n"
        + "\n".join(erreurs)
        + "\n\n**Modèles accessibles avec ta clé :**\n"
        + liste_dispos
    )


def charger_donnees_pea() -> tuple[pd.DataFrame, dict]:
    df = calculer_positions_depuis_transactions()
    if df.empty:
        df = pd.read_csv("positions.csv")

    prix_live = recuperer_cours_et_drawdown(df["ticker"].tolist())
    df["cours"] = [
        prix_live[t]["cours"] if prix_live[t]["cours"] is not None else fallback
        for t, fallback in zip(df["ticker"], df["cours_secours"])
    ]
    df["var_jour_%"] = [prix_live[t]["var_jour"] for t in df["ticker"]]
    df["drawdown_%"] = [prix_live[t]["drawdown"] for t in df["ticker"]]
    df["source"] = ["Live" if prix_live[t]["live"] else "Secours" for t in df["ticker"]]
    df["valeur"] = df["quantite"] * df["cours"]
    df["investi"] = df["quantite"] * df["pru"]
    df["pv_eur"] = df["valeur"] - df["investi"]
    df["pv_%"] = df.apply(lambda r: (r["pv_eur"] / r["investi"] * 100) if r["investi"] > 0 else 0.0, axis=1)

    total_val = df["valeur"].sum()
    df["poids_%"] = (df["valeur"] / total_val * 100) if total_val > 0 else 0.0

    expo = {
        "États-Unis": (df["valeur"] * df["us"]).sum(),
        "Europe": (df["valeur"] * df["europe"]).sum(),
        "Pays émergents": (df["valeur"] * df["em"]).sum(),
        "Autres développés": (df["valeur"] * df["autres"]).sum(),
    }
    return df, expo


# --- EN-TÊTE ---
h1, h2 = st.columns([3, 1])
h1.title("📈 Cockpit PEA — Veille & Investissement")
if h2.button("🔄 Tout actualiser"):
    st.cache_data.clear()
    st.rerun()

tab_pea, tab_graph, tab_macro, tab_pol, tab_ia = st.tabs([
    "📊 Mon PEA & Ordres",
    "📈 Graphiques & Comparatifs",
    "🌍 Macro & Actus Marchés",
    "🇫🇷 Présidentielle 2027",
    "🤖 Copilote IA & Pistes",
])


# ==============================================================================
# ONGLET 1 : PORTEFEUILLE AUTO-REFRESH (TOUTES LES 5 MINUTES)
# ==============================================================================
@st.fragment(run_every="5m")
def afficher_onglet_pea():
    df, expo = charger_donnees_pea()
    total_val = df["valeur"].sum()
    total_inv = df["investi"].sum()
    total_pv = total_val - total_inv
    total_pv_pct = (total_pv / total_inv * 100) if total_inv > 0 else 0.0
    heure_paris = datetime.now(ZoneInfo("Europe/Paris")).strftime("%H:%M:%S")

    st.caption(f"⏱️ Mise à jour automatique toutes les 5 min — Dernier relevé : **{heure_paris}** (heure de Paris)")

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Valorisation PEA", f"{total_val:,.2f} €".replace(",", " "))
    c2.metric("Plus-value latente", f"{total_pv:+,.2f} €".replace(",", " "), f"{total_pv_pct:+.2f} %")
    c3.metric("Total investi (PRU)", f"{total_inv:,.2f} €".replace(",", " "))

    restant = max(0, OBJECTIF_ORDRES_2026 - ORDRES_PASSES_2026)
    c4.metric(
        "Quota ordres CA 2026",
        f"{ORDRES_PASSES_2026} / {OBJECTIF_ORDRES_2026}",
        f"{restant} restant(s)" if restant > 0 else "Objectif atteint",
        delta_color="inverse" if restant > 0 else "normal",
    )
    st.progress(min(ORDRES_PASSES_2026 / OBJECTIF_ORDRES_2026, 1.0))

    st.divider()
    col_g, col_d = st.columns([1.5, 1])

    with col_g:
        st.subheader("Mes lignes")
        aff = df[["nom", "ticker", "quantite", "cours", "var_jour_%", "valeur", "poids_%", "pv_%", "drawdown_%"]].copy()
        aff.columns = ["Ligne", "Ticker", "Qté", "Cours (€)", "Jour", "Valeur (€)", "Poids", "PV", "Écart haut 52s"]
        st.dataframe(
            aff.style.format({
                "Qté": "{:.0f}",
                "Cours (€)": "{:.2f}",
                "Jour": "{:+.2f}%",
                "Valeur (€)": "{:.2f}",
                "Poids": "{:.1f}%",
                "PV": "{:+.1f}%",
                "Écart haut 52s": "{:.1f}%",
            }),
            hide_index=True,
        )

    with col_d:
        st.subheader("Exposition réelle (par transparence)")
        df_expo = pd.DataFrame({"Zone": list(expo.keys()), "Montant": list(expo.values())})
        fig = px.pie(df_expo, names="Zone", values="Montant", hole=0.52)
        fig.update_traces(textposition="inside", textinfo="percent+label")
        fig.update_layout(showlegend=False, margin=dict(t=10, b=10, l=10, r=10), height=320)
        st.plotly_chart(fig)

    st.divider()
    st.subheader("🧮 Simulateur de prochain ordre (Invest Store Intégral)")
    s1, s2 = st.columns(2)
    ligne_choisie = s1.selectbox("Actif à acheter", df["nom"].tolist(), index=len(df) - 1)
    budget = s2.number_input("Budget visé (€)", min_value=20.0, max_value=5000.0, value=155.0, step=10.0)

    row = df[df["nom"] == ligne_choisie].iloc[0]
    cours_actif = float(row["cours"])
    nb_parts = int(budget // cours_actif) if cours_actif > 0 else 0
    montant_brut = nb_parts * cours_actif
    frais = frais_ca(montant_brut)
    net = montant_brut + frais

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Parts à acheter", f"{nb_parts} part(s)")
    m2.metric("Cours limite conseillé", f"{cours_actif + 0.02:.2f} €")
    m3.metric("Frais CA estimés", f"{frais:.2f} €", f"{(frais / montant_brut * 100):.2f} %" if montant_brut else "0 %")
    m4.metric("Total net débité", f"{net:.2f} €")

    if nb_parts > 0:
        nouveau_total = total_val + montant_brut
        n_us = (expo["États-Unis"] + montant_brut * row["us"]) / nouveau_total * 100
        n_eu = (expo["Europe"] + montant_brut * row["europe"]) / nouveau_total * 100
        n_em = (expo["Pays émergents"] + montant_brut * row["em"]) / nouveau_total * 100
        st.info(f"Après cet achat de **{nb_parts} × {row['ticker']}** : **US {n_us:.1f} %** · **Europe {n_eu:.1f} %** · **Émergents {n_em:.1f} %**")


with tab_pea:
    afficher_onglet_pea()

with tab_graph:
    afficher_onglet_graphiques()


# ==============================================================================
# ONGLET 2 : MACRO, RADAR DE REPLI & ACTUS BOURSE
# ==============================================================================
with tab_macro:
    st.subheader("Indicateurs macroéconomiques en direct")
    macro = recuperer_macro()
    if macro:
        cols = st.columns(len(macro))
        for col, (nom, d) in zip(cols, macro.items()):
            fmt = f"{d['val']:.4f}" if nom == "EUR / USD" else f"{d['val']:,.2f}".replace(",", " ")
            col.metric(nom, f"{fmt}{d['unite']}", f"{d['var']:+.2f} %")

    st.divider()
    df_m, _ = charger_donnees_pea()
    st.subheader("📉 Radar de repli (écart par rapport au plus haut sur 52 semaines)")
    fig_dd = px.bar(
        df_m,
        x="nom",
        y="drawdown_%",
        text=df_m["drawdown_%"].map(lambda x: f"{x:.1f} %"),
        labels={"nom": "Ligne PEA", "drawdown_%": "Repli depuis le pic 52 sem. (%)"},
    )
    fig_dd.update_layout(height=280, margin=dict(t=10, b=10, l=10, r=10))
    st.plotly_chart(fig_dd)

    st.divider()
    st.subheader("📰 Actualités Marchés & Tes Lignes")
    n1, n2 = st.columns(2)
    with n1:
        st.markdown("**Bourse, Banques centrales & Taux**")
        for art in lire_google_news('"CAC 40" OR "S&P 500" OR "Fed" OR "BCE" OR "OAT"', limite=7):
            st.markdown(f"- [{art['titre']}]({art['lien']})  \n  *{art['source']} — {art['date']}*")
    with n2:
        st.markdown("**Thales, Europe, ETF & Fiscalité PEA**")
        for art in lire_google_news('"Thales" bourse OR "STOXX" OR "PEA" fiscalité', limite=7):
            st.markdown(f"- [{art['titre']}]({art['lien']})  \n  *{art['source']} — {art['date']}*")


# ==============================================================================
# ONGLET 3 : VEILLE POLITIQUE — TOUS LES CANDIDATS PRÉSIDENTIELLE 2027
# ==============================================================================
with tab_pol:
    st.subheader("🇫🇷 Veille Présidentielle 2027 — Tous les candidats")

    p1, p2, p3 = st.columns([2, 1.5, 1.2])
    candidat_sel = p1.selectbox("Filtrer par candidat", CANDIDATS_2027)
    recherche_libre = p2.text_input("Ou taper un autre nom / thème", placeholder="ex: sondage, retraite, C3S...")
    filtre_eco = p3.checkbox("Focus Économie / Impôts / Marchés", value=False)

    if recherche_libre.strip():
        requete_pol = f'"{recherche_libre.strip()}" présidentielle 2027'
    elif candidat_sel == "Tous les candidats (Campagne 2027)":
        requete_pol = '"présidentielle 2027" candidats OR sondage OR programme France'
    else:
        requete_pol = f'"{candidat_sel}" présidentielle 2027'

    if filtre_eco:
        requete_pol += " (économie OR impôts OR budget OR dette OR retraite OR bourse)"

    col_actu, col_liste = st.columns([2, 1])

    with col_actu:
        st.markdown(f"**Dernières dépêches : {recherche_libre.strip() or candidat_sel}**")
        actus_pol = lire_google_news(requete_pol, limite=12)
        if actus_pol:
            for art in actus_pol:
                st.markdown(f"- [{art['titre']}]({art['lien']})  \n  *{art['source']} — {art['date']}*")
        else:
            st.info("Aucun article récent trouvé pour ce filtre (essaie en décochant le focus économie).")

    with col_liste:
        st.markdown("**Radar rapide (autres candidats)**")
        st.caption("Clique sur un candidat dans le menu de gauche pour ouvrir sa veille complète.")
        apercu_cands = ["David Lisnard", "Marine Le Pen", "Jean-Luc Mélenchon", "Édouard Philippe", "Raphaël Glucksmann", "Bruno Retailleau", "Gabriel Attal"]
        for c in apercu_cands:
            top = lire_google_news(f'"{c}" présidentielle 2027', limite=1)
            if top:
                st.markdown(f"**{c}** : [{top[0]['titre']}]({top[0]['lien']})")


# ==============================================================================
# ONGLET 4 : COPILOTE IA & PISTES D'INVESTISSEMENT
# ==============================================================================
with tab_ia:
    df_ia, expo_ia = charger_donnees_pea()
    total_ia = df_ia["valeur"].sum()

    st.subheader("🎯 Diagnostic chiffré automatique (sans IA)")
    lignes_diag = []
    for zone, cible in CIBLE_ALLOCATION.items():
        actuel = (expo_ia[zone] / total_ia * 100) if total_ia else 0.0
        ecart = actuel - cible
        lignes_diag.append({"Zone": zone, "Actuel (%)": actuel, "Cible (%)": cible, "Écart (pts)": ecart})
    df_diag = pd.DataFrame(lignes_diag)

    d1, d2 = st.columns([1.3, 1])
    with d1:
        st.dataframe(
            df_diag.style.format({"Actuel (%)": "{:.1f}%", "Cible (%)": "{:.1f}%", "Écart (pts)": "{:+.1f}"}),
            hide_index=True,
        )
    with d2:
        zone_en_retard = df_diag.sort_values("Écart (pts)").iloc[0]
        ligne_plus_repli = df_ia.sort_values("drawdown_%").iloc[0]
        st.success(f"**Zone la plus en retard sur ta cible :** {zone_en_retard['Zone']} ({zone_en_retard['Écart (pts)']:+.1f} pts)")
        st.info(f"**Actif le plus loin de son plus haut 52s :** {ligne_plus_repli['nom']} ({ligne_plus_repli['drawdown_%']:.1f} %)")
        if ORDRES_PASSES_2026 < OBJECTIF_ORDRES_2026:
            st.warning(f"**Rappel Crédit Agricole :** il reste **{OBJECTIF_ORDRES_2026 - ORDRES_PASSES_2026} ordre(s)** à exécuter avant fin décembre 2026.")

    st.divider()
    st.subheader("🤖 Briefing quotidien prémâché par Gemini")

    cle_api = lire_cle_gemini()
    if not cle_api:
        st.warning(
            "Le module IA attend ta clé gratuite **Google AI Studio** (`GEMINI_API_KEY`) dans les *Secrets* Streamlit "
            "(Settings → Secrets de ton app). Une fois ajoutée, ce bouton générera ton résumé Marchés + Politique 2027."
        )
    else:
        if st.button("✨ Générer / Actualiser le briefing du jour"):
            with st.spinner("Lecture des actualités Marchés & Présidentielle 2027 et analyse de ton PEA..."):
                resume_pea = "\n".join(
                    f"- {r['nom']} ({r['ticker']}): {r['valeur']:.0f} € ({r['poids_%']:.1f}%), jour {r['var_jour_%']:+.2f}%, écart haut 52s {r['drawdown_%']:.1f}%"
                    for _, r in df_ia.iterrows()
                )
                t_marches = [a["titre"] for a in lire_google_news('"CAC 40" OR "S&P 500" OR "Fed" OR "BCE" OR "Thales"', limite=10)]
                t_pol = [a["titre"] for a in lire_google_news('"présidentielle 2027" candidats OR économie OR OAT France', limite=10)]
                briefing = generer_briefing_ia(cle_api, resume_pea, t_marches, t_pol)
                st.markdown(briefing)
        else:
            st.caption("Clique sur le bouton ci-dessus pour lancer la synthèse (résultat mis en cache 4 heures pour économiser tes appels).")

import pandas as pd
import plotly.express as px
import streamlit as st
import yfinance as yf

st.set_page_config(page_title="Mon PEA - Cockpit", page_icon="📈", layout="wide")

# --- PARAMÈTRES CRÉDIT AGRICOLE (INVEST STORE INTÉGRAL) ---
ORDRES_PASSES_2026 = 11
OBJECTIF_ORDRES_2026 = 12


def frais_ca(montant: float) -> float:
    if montant <= 0:
        return 0.0
    if montant <= 500:
        return montant * 0.0048
    if montant <= 1000:
        return montant * 0.0018
    return montant * 0.0012


@st.cache_data(ttl=900)
def recuperer_cours(tickers: list[str]) -> dict:
    resultats = {}
    for t in tickers:
        try:
            hist = yf.Ticker(t).history(period="5d")
            if not hist.empty:
                dernier = float(hist["Close"].iloc[-1])
                prec = float(hist["Close"].iloc[-2]) if len(hist) >= 2 else dernier
                var_jour = ((dernier - prec) / prec * 100) if prec else 0.0
                resultats[t] = {"cours": dernier, "var_jour": var_jour, "live": True}
            else:
                resultats[t] = {"cours": None, "var_jour": 0.0, "live": False}
        except Exception:
            resultats[t] = {"cours": None, "var_jour": 0.0, "live": False}
    return resultats


# --- CHARGEMENT DU PORTEFEUILLE ---
df = pd.read_csv("positions.csv")
prix_live = recuperer_cours(df["ticker"].tolist())

df["cours"] = [
    prix_live[t]["cours"] if prix_live[t]["cours"] is not None else fallback
    for t, fallback in zip(df["ticker"], df["cours_secours"])
]
df["var_jour_%"] = [prix_live[t]["var_jour"] for t in df["ticker"]]
df["source"] = ["Live" if prix_live[t]["live"] else "Secours" for t in df["ticker"]]

df["valeur"] = df["quantite"] * df["cours"]
df["investi"] = df["quantite"] * df["pru"]
df["pv_eur"] = df["valeur"] - df["investi"]
df["pv_%"] = df.apply(lambda r: (r["pv_eur"] / r["investi"] * 100) if r["investi"] > 0 else 0.0, axis=1)

total_val = df["valeur"].sum()
total_inv = df["investi"].sum()
total_pv = total_val - total_inv
total_pv_pct = (total_pv / total_inv * 100) if total_inv > 0 else 0.0
df["poids_%"] = (df["valeur"] / total_val * 100) if total_val > 0 else 0.0

# --- EN-TÊTE & KPIs ---
st.title("📈 Cockpit PEA — V1")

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

# --- TABLEAU DES LIGNES & EXPOSITION PAR TRANSPARENCE ---
col_gauche, col_droite = st.columns([1.45, 1])

with col_gauche:
    st.subheader("Mes lignes")
    affichage = df[["nom", "ticker", "quantite", "cours", "var_jour_%", "valeur", "poids_%", "pv_%", "source"]].copy()
    affichage.columns = ["Ligne", "Ticker", "Qté", "Cours (€)", "Jour (%)", "Valeur (€)", "Poids (%)", "PV (%)", "Flux"]
    st.dataframe(
        affichage.style.format({
            "Qté": "{:.0f}",
            "Cours (€)": "{:.2f}",
            "Jour (%)": "{:+.2f}%",
            "Valeur (€)": "{:.2f}",
            "Poids (%)": "{:.1f}%",
            "PV (%)": "{:+.1f}%",
        }),
        hide_index=True,
    )

with col_droite:
    st.subheader("Exposition réelle (par transparence)")
    expo = {
        "États-Unis": (df["valeur"] * df["us"]).sum(),
        "Europe": (df["valeur"] * df["europe"]).sum(),
        "Pays émergents": (df["valeur"] * df["em"]).sum(),
        "Autres développés": (df["valeur"] * df["autres"]).sum(),
    }
    df_expo = pd.DataFrame({"Zone": list(expo.keys()), "Montant": list(expo.values())})
    fig = px.pie(df_expo, names="Zone", values="Montant", hole=0.52)
    fig.update_traces(textposition="inside", textinfo="percent+label")
    fig.update_layout(showlegend=False, margin=dict(t=10, b=10, l=10, r=10), height=320)
    st.plotly_chart(fig)

st.divider()

# --- SIMULATEUR DE PROCHAIN ORDRE CRÉDIT AGRICOLE ---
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
limite_conseillee = cours_actif + 0.02

m1, m2, m3, m4 = st.columns(4)
m1.metric("Parts à acheter", f"{nb_parts} part(s)")
m2.metric("Cours limite conseillé", f"{limite_conseillee:.2f} €")
m3.metric("Frais CA estimés", f"{frais:.2f} €", f"{(frais / montant_brut * 100):.2f} %" if montant_brut else "0 %")
m4.metric("Total net débité", f"{net:.2f} €")

if nb_parts > 0:
    nouveau_total = total_val + montant_brut
    nouvelle_europe = ((df["valeur"] * df["europe"]).sum() + montant_brut * row["europe"]) / nouveau_total * 100
    nouvel_us = ((df["valeur"] * df["us"]).sum() + montant_brut * row["us"]) / nouveau_total * 100
    nouvel_em = ((df["valeur"] * df["em"]).sum() + montant_brut * row["em"]) / nouveau_total * 100
    st.info(
        f"Après cet achat de **{nb_parts} × {row['ticker']}** : "
        f"**US {nouvel_us:.1f} %** · **Europe {nouvelle_europe:.1f} %** · **Émergents {nouvel_em:.1f} %**"
    )

if st.button("🔄 Forcer l'actualisation des cours"):
    st.cache_data.clear()
    st.rerun()

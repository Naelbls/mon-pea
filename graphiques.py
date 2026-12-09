import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
import yfinance as yf

PERIODES = {
    "1 mois": "1mo",
    "3 mois": "3mo",
    "6 mois": "6mo",
    "Depuis le 1er janv. (YTD)": "ytd",
    "1 an": "1y",
    "3 ans": "3y",
}

# Grands ETF éligibles PEA (références liquides avec historique long)
BENCHMARKS_PEA = {
    "MSCI World (CW8)": "CW8.PA",
    "S&P 500 (ESE)": "ESE.PA",
    "Nasdaq-100 (PUST)": "PUST.PA",
    "STOXX Europe 600 (ETZ)": "ETZ.PA",
    "Émergents (PAEEM)": "PAEEM.PA",
}

# Substitut historique pour les ETF très récents (ex: DCAM lancé en 2025) sur horizon > 1 an
PROXY_LONG_TERME = {
    "DCAM.PA": "CW8.PA",
    "WPEA.PA": "CW8.PA",
}

GROUPES_FR = {
    "Schneider Electric": "SU.PA",
    "Air Liquide": "AI.PA",
    "Thales": "HO.PA",
    "Safran": "SAF.PA",
    "TotalEnergies": "TTE.PA",
}

BANQUES = {
    "BNP Paribas (PEA)": "BNP.PA",
    "Crédit Agricole (PEA)": "ACA.PA",
    "Société Générale (PEA)": "GLE.PA",
    "ING Groep (PEA)": "INGA.AS",
    "UniCredit (PEA)": "UCG.MI",
    "HSBC (Hors PEA - Londres)": "HSBA.L",
}


@st.cache_data(ttl=1800)
def telecharger_historique(tickers: tuple[str, ...], periode: str) -> pd.DataFrame:
    """Télécharge et aligne les cours de clôture (en ignorant les fuseaux horaires)."""
    series = {}
    for t in dict.fromkeys(tickers):
        try:
            hist = yf.Ticker(t).history(period=periode)
            if not hist.empty and "Close" in hist:
                s = hist["Close"].copy()
                s.index = pd.to_datetime(s.index).tz_localize(None).normalize()
                s = s[~s.index.duplicated(keep="last")]
                series[t] = s
        except Exception:
            pass

    if not series:
        return pd.DataFrame()

    df = pd.DataFrame(series).sort_index()
    # Comble les jours fériés décalés entre Paris, Londres, Milan et Amsterdam
    df = df.ffill().bfill(limit=5).dropna(how="any")
    return df


def normaliser_perf_pct(df_prix: pd.DataFrame) -> pd.DataFrame:
    """Transforme des cours bruts en performance cumulée (%) à partir de 0 %."""
    return (df_prix / df_prix.iloc[0] - 1.0) * 100.0


def calculer_stats(df_prix: pd.DataFrame) -> pd.DataFrame:
    """Calcule performance, volatilité annualisée et écart au plus haut sur la période."""
    lignes = []
    for col in df_prix.columns:
        s = df_prix[col].dropna()
        if len(s) < 2:
            continue
        perf = (s.iloc[-1] / s.iloc[0] - 1.0) * 100.0
        vol = s.pct_change().std() * np.sqrt(252) * 100.0
        drawdown = (s.iloc[-1] / s.max() - 1.0) * 100.0
        lignes.append({
            "Actif": col,
            "Performance (%)": perf,
            "Volatilité / an (%)": vol,
            "Écart au pic (%)": drawdown,
        })
    return pd.DataFrame(lignes).sort_values("Performance (%)", ascending=False)


def tracer_courbes_perf(df_perf: pd.DataFrame, ligne_phare: str | None = None, ligne_pointillee: str | None = None):
    """Affiche un graphique Plotly propre avec mise en valeur optionnelle d'une courbe."""
    fig = go.Figure()
    for col in df_perf.columns:
        largeur = 3.5 if col == ligne_phare else 1.8
        style = "dot" if col == ligne_pointillee else "solid"
        fig.add_trace(
            go.Scatter(
                x=df_perf.index,
                y=df_perf[col],
                mode="lines",
                name=col,
                line=dict(width=largeur, dash=style),
                hovertemplate="%{y:+.2f} %<extra>%{fullData.name}</extra>",
            )
        )
    fig.add_hline(y=0, line_dash="dash", line_color="gray", opacity=0.45)
    fig.update_layout(
        yaxis_title="Performance cumulée (%)",
        hovermode="x unified",
        height=430,
        margin=dict(t=15, b=15, l=10, r=10),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0),
    )
    st.plotly_chart(fig)


def afficher_onglet_graphiques():
    st.subheader("📈 Comparatifs de performance & Valeurs phares")

    c_per, c_mode = st.columns([1.2, 2])
    label_periode = c_per.selectbox("Période d'analyse", list(PERIODES.keys()), index=4)
    periode = PERIODES[label_periode]
    mode_pea = c_mode.radio(
        "Comparaison PEA",
        ["Mon PEA vs Meilleur ETF PEA uniquement", "Mon PEA vs Tous les grands ETF PEA"],
        horizontal=True,
    )

    # ==========================================================================
    # 1. MON PEA VS MEILLEUR ETF ÉLIGIBLE PEA
    # ==========================================================================
    st.markdown("### 1. Mon PEA face aux meilleurs ETF éligibles PEA")

    df_pos = pd.read_csv("positions.csv")
    df_pos = df_pos[df_pos["quantite"] > 0].copy()

    # Calcul des poids actuels pour reconstituer l'évolution du portefeuille
    df_pos["val_ref"] = df_pos["quantite"] * df_pos["cours_secours"]
    poids_pea = {}
    proxy_utilise = False
    for _, r in df_pos.iterrows():
        t = str(r["ticker"])
        if periode == "3y" and t in PROXY_LONG_TERME:
            t = PROXY_LONG_TERME[t]
            proxy_utilise = True
        poids_pea[t] = poids_pea.get(t, 0.0) + float(r["val_ref"])

    total_ref = sum(poids_pea.values())
    poids_pea = {t: v / total_ref for t, v in poids_pea.items()} if total_ref else {}

    tous_tickers_1 = tuple(list(poids_pea.keys()) + list(BENCHMARKS_PEA.values()))
    hist_1 = telecharger_historique(tous_tickers_1, periode)

    if hist_1.empty:
        st.warning("Impossible de charger l'historique boursier pour le moment.")
    else:
        # Indice base 100 reconstruit à partir des poids actuels de ton PEA
        courbe_pea = pd.Series(0.0, index=hist_1.index)
        poids_dispo = 0.0
        for t, w in poids_pea.items():
            if t in hist_1.columns:
                courbe_pea += w * (hist_1[t] / hist_1[t].iloc[0])
                poids_dispo += w
        if poids_dispo > 0:
            courbe_pea = (courbe_pea / poids_dispo) * 100.0

        df_comp = pd.DataFrame({"⭐ Mon PEA (allocation actuelle)": courbe_pea})
        perfs_etf = {}
        for nom, ticker in BENCHMARKS_PEA.items():
            if ticker in hist_1.columns:
                df_comp[nom] = (hist_1[ticker] / hist_1[ticker].iloc[0]) * 100.0
                perfs_etf[nom] = (hist_1[ticker].iloc[-1] / hist_1[ticker].iloc[0] - 1.0) * 100.0

        meilleur_nom = max(perfs_etf, key=perfs_etf.get)
        meilleur_perf = perfs_etf[meilleur_nom]
        perf_pea = (courbe_pea.iloc[-1] / courbe_pea.iloc[0] - 1.0) * 100.0
        ecart = perf_pea - meilleur_perf

        k1, k2, k3 = st.columns(3)
        k1.metric(f"Mon PEA ({label_periode})", f"{perf_pea:+.2f} %")
        k2.metric(f"🏆 Meilleur ETF PEA ({label_periode})", meilleur_nom, f"{meilleur_perf:+.2f} %")
        k3.metric("Écart Mon PEA vs N°1", f"{ecart:+.2f} pts")

        df_perf_1 = normaliser_perf_pct(df_comp)
        if mode_pea == "Mon PEA vs Meilleur ETF PEA uniquement":
            cols_a_tracer = ["⭐ Mon PEA (allocation actuelle)", meilleur_nom]
            tracer_courbes_perf(df_perf_1[cols_a_tracer], ligne_phare="⭐ Mon PEA (allocation actuelle)")
        else:
            tracer_courbes_perf(df_perf_1, ligne_phare="⭐ Mon PEA (allocation actuelle)")

        note = "Courbe PEA simulée à composition actuelle (en attendant l'historique transactions.csv)."
        if proxy_utilise:
            note += " Sur 3 ans, DCAM est remplacé par son équivalent historique CW8 (même indice MSCI World)."
        st.caption(note)

    st.divider()

    # ==========================================================================
    # 2. GRANDS GROUPES FRANÇAIS (INDUSTRIE, ÉNERGIE, DÉFENSE)
    # ==========================================================================
    st.markdown("### 2. Grands groupes français (Schneider, Air Liquide, Thales, Safran, Total)")

    f1, f2 = st.columns([2.5, 1])
    sel_fr = f1.multiselect("Valeurs à comparer", list(GROUPES_FR.keys()), default=list(GROUPES_FR.keys()))
    ajout_cac = f2.checkbox("Afficher le CAC 40 en repère", value=True)

    if sel_fr:
        tickers_fr = [GROUPES_FR[n] for n in sel_fr] + (["^FCHI"] if ajout_cac else [])
        hist_fr = telecharger_historique(tuple(tickers_fr), periode)
        if not hist_fr.empty:
            renommage_fr = {GROUPES_FR[n]: n for n in sel_fr if GROUPES_FR[n] in hist_fr.columns}
            if ajout_cac and "^FCHI" in hist_fr.columns:
                renommage_fr["^FCHI"] = "CAC 40 (Repère)"
            df_fr = hist_fr[list(renommage_fr.keys())].rename(columns=renommage_fr)

            tracer_courbes_perf(
                normaliser_perf_pct(df_fr),
                ligne_phare="Thales" if "Thales" in df_fr.columns else None,
                ligne_pointillee="CAC 40 (Repère)" if ajout_cac else None,
            )
            st.dataframe(
                calculer_stats(df_fr).style.format({
                    "Performance (%)": "{:+.2f}%",
                    "Volatilité / an (%)": "{:.1f}%",
                    "Écart au pic (%)": "{:.1f}%",
                }),
                hide_index=True,
            )

    st.divider()

    # ==========================================================================
    # 3. GRANDES BANQUES EUROPÉENNES & INTERNATIONALES
    # ==========================================================================
    st.markdown("### 3. Grandes banques (BNP Paribas, HSBC, Crédit Agricole, UniCredit...)")

    sel_bq = st.multiselect("Banques à comparer", list(BANQUES.keys()), default=list(BANQUES.keys()))
    if sel_bq:
        tickers_bq = [BANQUES[n] for n in sel_bq]
        hist_bq = telecharger_historique(tuple(tickers_bq), periode)
        if not hist_bq.empty:
            renommage_bq = {BANQUES[n]: n for n in sel_bq if BANQUES[n] in hist_bq.columns}
            df_bq = hist_bq[list(renommage_bq.keys())].rename(columns=renommage_bq)

            tracer_courbes_perf(normaliser_perf_pct(df_bq))
            st.dataframe(
                calculer_stats(df_bq).style.format({
                    "Performance (%)": "{:+.2f}%",
                    "Volatilité / an (%)": "{:.1f}%",
                    "Écart au pic (%)": "{:.1f}%",
                }),
                hide_index=True,
            )
            st.caption("Performances calculées en devise locale (EUR pour la zone euro, GBP pour HSBC à Londres).")

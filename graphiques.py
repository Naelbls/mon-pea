import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
import yfinance as yf

from portefeuille import construire_historique_dca

PERIODES = {
    "1 mois": "1mo",
    "3 mois": "3mo",
    "6 mois": "6mo",
    "Depuis le 1er janv. (YTD)": "ytd",
    "1 an": "1y",
    "3 ans": "3y",
}

BENCHMARKS_PEA = {
    "MSCI World (CW8)": "CW8.PA",
    "S&P 500 (ESE)": "ESE.PA",
    "Nasdaq-100 (PUST)": "PUST.PA",
    "STOXX Europe 600 (ETZ)": "ETZ.PA",
    "Émergents (PAEEM)": "PAEEM.PA",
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
                if s.index.tz is not None:
                    s.index = s.index.tz_localize(None)
                s.index = pd.to_datetime(s.index).normalize()
                s = s[~s.index.duplicated(keep="last")]
                series[t] = s
        except Exception:
            pass

    if not series:
        return pd.DataFrame()
    return pd.DataFrame(series).sort_index().ffill().bfill(limit=5).dropna(how="any")


def normaliser_perf_pct(df_prix: pd.DataFrame) -> pd.DataFrame:
    return (df_prix / df_prix.iloc[0] - 1.0) * 100.0


def calculer_stats(df_prix: pd.DataFrame) -> pd.DataFrame:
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


def tracer_courbes(
    df_courbes: pd.DataFrame,
    titre_y: str,
    unite: str = "%",
    ligne_phare: str | None = None,
    ligne_pointillee: str | None = None,
    ligne_zero: bool = True,
):
    fig = go.Figure()
    for col in df_courbes.columns:
        largeur = 3.5 if col == ligne_phare else 1.8
        style = "dot" if col == ligne_pointillee else "solid"
        fmt_hover = "%{y:,.2f} €" if unite == "€" else "%{y:+.2f} %"
        fig.add_trace(
            go.Scatter(
                x=df_courbes.index,
                y=df_courbes[col],
                mode="lines",
                name=col,
                line=dict(width=largeur, dash=style),
                hovertemplate=f"{fmt_hover}<extra>%{{fullData.name}}</extra>",
            )
        )
    if ligne_zero:
        fig.add_hline(y=0, line_dash="dash", line_color="gray", opacity=0.45)
    fig.update_layout(
        yaxis_title=titre_y,
        hovermode="x unified",
        height=430,
        margin=dict(t=15, b=15, l=10, r=10),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0),
    )
    st.plotly_chart(fig)


def afficher_onglet_graphiques():
    st.subheader("📈 Performance réelle (DCA) & Comparatifs")

    # ==========================================================================
    # 1. MON PEA RÉEL VS MÊME DCA EN 100 % ETF ÉLIGIBLE PEA
    # ==========================================================================
    st.markdown("### 1. Mon PEA réel face au même DCA en 100 % ETF PEA")

    hist_dca = construire_historique_dca(BENCHMARKS_PEA)
    if hist_dca.empty:
        st.warning("Ajoute ton fichier `transactions.csv` à la racine du dépôt pour activer le suivi réel.")
    else:
        col_a, col_b = st.columns([1.4, 2])
        affichage_unite = col_a.radio("Affichage", ["En euros (€)", "Plus-value sur capital investi (%)"], horizontal=True)
        mode_bench = col_b.radio(
            "Courbes comparées",
            ["Mon PEA vs Meilleur ETF (même DCA)", "Mon PEA vs Tous les ETF PEA (même DCA)"],
            horizontal=True,
        )

        dernier = hist_dca.iloc[-1]
        cap_inv = float(dernier["Capital investi (€)"])
        val_pea = float(dernier["⭐ Mon PEA réel (€)"])
        pv_pea_eur = val_pea - cap_inv
        pv_pea_pct = (pv_pea_eur / cap_inv * 100.0) if cap_inv > 0 else 0.0

        cols_bench = [c for c in hist_dca.columns if c.startswith("Même DCA")]
        meilleur_col = max(cols_bench, key=lambda c: float(dernier[c]))
        val_meilleur = float(dernier[meilleur_col])
        pv_meilleur_pct = ((val_meilleur - cap_inv) / cap_inv * 100.0) if cap_inv > 0 else 0.0
        ecart_eur = val_pea - val_meilleur

        k1, k2, k3, k4 = st.columns(4)
        k1.metric("Capital investi réel", f"{cap_inv:,.2f} €".replace(",", " "))
        k2.metric("⭐ Mon PEA réel", f"{val_pea:,.2f} €".replace(",", " "), f"{pv_pea_eur:+.2f} € ({pv_pea_pct:+.1f} %)")
        k3.metric("🏆 Meilleur ETF (même DCA)", meilleur_col.replace("Même DCA · ", ""), f"{val_meilleur:,.2f} € ({pv_meilleur_pct:+.1f} %)".replace(",", " "))
        k4.metric("Écart Mon PEA vs N°1", f"{ecart_eur:+.2f} €".replace(",", " "))

        if affichage_unite == "En euros (€)":
            cols_base = ["⭐ Mon PEA réel (€)", "Capital investi (€)"]
            cols_traces = cols_base + ([meilleur_col] if mode_bench.startswith("Mon PEA vs Meilleur") else cols_bench)
            tracer_courbes(
                hist_dca[cols_traces],
                titre_y="Valorisation (€)",
                unite="€",
                ligne_phare="⭐ Mon PEA réel (€)",
                ligne_pointillee="Capital investi (€)",
                ligne_zero=False,
            )
        else:
            df_pct = pd.DataFrame(index=hist_dca.index)
            cap_serie = hist_dca["Capital investi (€)"].replace(0, np.nan)
            df_pct["⭐ Mon PEA réel"] = (hist_dca["⭐ Mon PEA réel (€)"] / cap_serie - 1.0) * 100.0
            liste_b = [meilleur_col] if mode_bench.startswith("Mon PEA vs Meilleur") else cols_bench
            for c in liste_b:
                df_pct[c] = (hist_dca[c] / cap_serie - 1.0) * 100.0
            tracer_courbes(
                df_pct.dropna(),
                titre_y="Plus-value sur capital investi (%)",
                unite="%",
                ligne_phare="⭐ Mon PEA réel",
            )

        st.caption(
            "Comparaison sans biais : chaque courbe ETF simule l'achat exact de tes montants réels aux mêmes dates "
            "et avec les mêmes frais que dans ton fichier transactions.csv."
        )

    st.divider()

    # ==========================================================================
    # 2. GRANDS GROUPES FRANÇAIS & BANQUES (SÉLECTEUR DE PÉRIODE COMMUN)
    # ==========================================================================
    label_periode = st.selectbox("Période pour les valeurs françaises & banques", list(PERIODES.keys()), index=4)
    periode = PERIODES[label_periode]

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

            tracer_courbes(
                normaliser_perf_pct(df_fr),
                titre_y="Performance cumulée (%)",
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

    st.markdown("### 3. Grandes banques (BNP Paribas, HSBC, Crédit Agricole, UniCredit...)")
    sel_bq = st.multiselect("Banques à comparer", list(BANQUES.keys()), default=list(BANQUES.keys()))
    if sel_bq:
        tickers_bq = [BANQUES[n] for n in sel_bq]
        hist_bq = telecharger_historique(tuple(tickers_bq), periode)
        if not hist_bq.empty:
            renommage_bq = {BANQUES[n]: n for n in sel_bq if BANQUES[n] in hist_bq.columns}
            df_bq = hist_bq[list(renommage_bq.keys())].rename(columns=renommage_bq)

            tracer_courbes(normaliser_perf_pct(df_bq), titre_y="Performance cumulée (%)")
            st.dataframe(
                calculer_stats(df_bq).style.format({
                    "Performance (%)": "{:+.2f}%",
                    "Volatilité / an (%)": "{:.1f}%",
                    "Écart au pic (%)": "{:.1f}%",
                }),
                hide_index=True,
            )
            st.caption("Performances calculées en devise locale (EUR pour la zone euro, GBP pour HSBC à Londres).")

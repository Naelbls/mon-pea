from datetime import datetime
from pathlib import Path

import pandas as pd
import streamlit as st
import yfinance as yf

# Métadonnées de tes actifs (répartition géographique par transparence)
# Pour ajouter une nouvelle action/ETF plus tard, ajoute juste une ligne ici.
ACTIFS_META = {
    "DCAM.PA": {"nom": "Amundi PEA MSCI World", "us": 0.71, "europe": 0.16, "em": 0.00, "autres": 0.13},
    "PAEEM.PA": {"nom": "Amundi PEA MSCI EM", "us": 0.00, "europe": 0.00, "em": 1.00, "autres": 0.00},
    "PSP5.PA": {"nom": "Amundi PEA S&P 500", "us": 1.00, "europe": 0.00, "em": 0.00, "autres": 0.00},
    "HO.PA": {"nom": "Thales", "us": 0.00, "europe": 1.00, "em": 0.00, "autres": 0.00},
    "ETZ.PA": {"nom": "BNP STOXX Europe 600", "us": 0.00, "europe": 1.00, "em": 0.00, "autres": 0.00},
}


def charger_transactions(chemin: str = "transactions.csv") -> pd.DataFrame:
    """Charge et nettoie le journal des ordres trié par date."""
    if not Path(chemin).exists():
        return pd.DataFrame()
    df = pd.read_csv(chemin)
    df["date"] = pd.to_datetime(df["date"]).dt.normalize()
    df["type"] = df["type"].str.strip().str.upper()
    df["ticker"] = df["ticker"].str.strip()
    df["quantite"] = df["quantite"].astype(float)
    df["prix_unitaire"] = df["prix_unitaire"].astype(float)
    df["frais"] = df["frais"].fillna(0.0).astype(float)
    return df.sort_values("date").reset_index(drop=True)


def compter_ordres_annee(annee: int | None = None) -> int:
    """Compte automatiquement les ordres exécutés sur l'année civile (quota Crédit Agricole)."""
    tx = charger_transactions()
    if tx.empty:
        return 0
    annee_cible = annee or datetime.now().year
    return int((tx["date"].dt.year == annee_cible).sum())


def calculer_positions_depuis_transactions() -> pd.DataFrame:
    """Reconstruit les quantités actuelles et le PRU exact (frais inclus) depuis transactions.csv."""
    tx = charger_transactions()
    if tx.empty:
        return pd.DataFrame()

    etat = {}
    for _, r in tx.iterrows():
        t = r["ticker"]
        if t not in etat:
            etat[t] = {"quantite": 0.0, "cout_total": 0.0, "dernier_prix": r["prix_unitaire"]}

        if r["type"] == "ACHAT":
            etat[t]["quantite"] += r["quantite"]
            etat[t]["cout_total"] += r["quantite"] * r["prix_unitaire"] + r["frais"]
            etat[t]["dernier_prix"] = r["prix_unitaire"]
        elif r["type"] == "VENTE" and etat[t]["quantite"] > 0:
            pru_courant = etat[t]["cout_total"] / etat[t]["quantite"]
            etat[t]["quantite"] = max(0.0, etat[t]["quantite"] - r["quantite"])
            etat[t]["cout_total"] = etat[t]["quantite"] * pru_courant

    lignes = []
    for t, vals in etat.items():
        qte = vals["quantite"]
        if qte <= 1e-9:
            continue
        meta = ACTIFS_META.get(t, {"nom": t, "us": 0.0, "europe": 1.0, "em": 0.0, "autres": 0.0})
        lignes.append({
            "nom": meta["nom"],
            "ticker": t,
            "quantite": qte,
            "pru": vals["cout_total"] / qte,
            "us": meta["us"],
            "europe": meta["europe"],
            "em": meta["em"],
            "autres": meta["autres"],
            "cours_secours": vals["dernier_prix"],
        })
    return pd.DataFrame(lignes)


@st.cache_data(ttl=1800)
def telecharger_cours_depuis(tickers: tuple[str, ...], date_debut: str) -> pd.DataFrame:
    """Télécharge l'historique quotidien aligné à partir de date_debut (sans fuseau horaire)."""
    start_str = (pd.to_datetime(date_debut) - pd.Timedelta(days=10)).strftime("%Y-%m-%d")
    series = {}
    for t in dict.fromkeys(tickers):
        try:
            hist = yf.Ticker(t).history(start=start_str)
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
    return pd.DataFrame(series).sort_index().ffill().bfill()


def construire_historique_dca(benchmarks: dict[str, str]) -> pd.DataFrame:
    """
    Reconstruit jour par jour :
    - 'Capital investi (€)' : cumul réel de tes apports nets (frais inclus)
    - '⭐ Mon PEA réel (€)' : valorisation historique réelle de tes positions
    - Pour chaque ETF benchmark : la valeur qu'aurait ton PEA en investissant
      EXACTEMENT les mêmes sommes aux mêmes dates dans cet ETF (même DCA).
    """
    tx = charger_transactions()
    if tx.empty:
        return pd.DataFrame()

    date_min = tx["date"].min()
    tickers_pea = list(tx["ticker"].unique())
    tous_tickers = tuple(tickers_pea + list(benchmarks.values()))
    prix = telecharger_cours_depuis(tous_tickers, date_min.strftime("%Y-%m-%d"))
    if prix.empty:
        return pd.DataFrame()

    # On démarre l'axe des dates au 1er ordre réel
    prix = prix[prix.index >= date_min].copy()
    if prix.empty:
        return pd.DataFrame()

    dates = prix.index
    qtes_jour = pd.DataFrame(0.0, index=dates, columns=tickers_pea)
    flux_cash = pd.Series(0.0, index=dates)
    parts_bench = {nom: pd.Series(0.0, index=dates) for nom in benchmarks}

    for _, r in tx.iterrows():
        # Aligne la date de l'ordre sur le 1er jour de Bourse disponible
        pos = dates.searchsorted(r["date"])
        d_eff = dates[min(pos, len(dates) - 1)]

        montant_brut = r["quantite"] * r["prix_unitaire"]
        signe = 1.0 if r["type"] == "ACHAT" else -1.0

        # 1. Ton PEA réel
        qtes_jour.loc[d_eff, r["ticker"]] += signe * r["quantite"]
        if r["type"] == "ACHAT":
            flux_cash.loc[d_eff] += montant_brut + r["frais"]
        else:
            flux_cash.loc[d_eff] -= max(0.0, montant_brut - r["frais"])

        # 2. Simulation "Même DCA" (même argent investi, mêmes dates, mêmes frais)
        for nom_b, ticker_b in benchmarks.items():
            if ticker_b in prix.columns and prix.loc[d_eff, ticker_b] > 0:
                parts_bench[nom_b].loc[d_eff] += signe * (montant_brut / prix.loc[d_eff, ticker_b])

    # Cumuls vectorisés
    resultat = pd.DataFrame(index=dates)
    resultat["Capital investi (€)"] = flux_cash.cumsum()

    qtes_cumulees = qtes_jour.cumsum()
    valeur_pea = pd.Series(0.0, index=dates)
    for t in tickers_pea:
        if t in prix.columns:
            valeur_pea += qtes_cumulees[t] * prix[t]
    resultat["⭐ Mon PEA réel (€)"] = valeur_pea

    for nom_b, ticker_b in benchmarks.items():
        if ticker_b in prix.columns:
            resultat[f"Même DCA · {nom_b}"] = parts_bench[nom_b].cumsum() * prix[ticker_b]

    return resultat

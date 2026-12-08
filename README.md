# 📈 Mon PEA — Cockpit & Veille

Mini-application web privée hébergée dans le cloud pour suivre un PEA, surveiller la macroéconomie, agréger l'actualité (marchés & présidentielle 2027) et générer des synthèses IA.

## 1. Architecture & Stack (100 % gratuit, zéro installation au bureau)
- **Code & données :** GitHub (dépôt **Privé**)
- **Hébergement :** Streamlit Community Cloud (connecté au dépôt GitHub)
- **Langage & librairies :** Python (`streamlit`, `pandas`, `plotly`, `yfinance`, `feedparser`, `google-genai`)
- **IA :** API Google Gemini (clé stockée dans les *Secrets* Streamlit, jamais dans le code)

## 2. Recette pour recréer une appli similaire de zéro
1. **Créer un dépôt GitHub en `Private`** avec un `README.md` (branche par défaut : `main`).
2. **Ajouter 3 fichiers socles :**
   - `requirements.txt` : liste des librairies Python à installer automatiquement.
   - Un fichier de données simple (`positions.csv` ou `.json`) séparé du code.
   - `app.py` : logique métier + interface utilisateur.
3. **Déployer sur `share.streamlit.io` :**
   - Format du dépôt : `pseudo-github/nom-du-projet`
   - Branche : `main` | Fichier principal : `app.py`
4. **Sécuriser les clés API :** créer une clé sur `aistudio.google.com` et la coller dans *Manage app → Settings → Secrets* (`GEMINI_API_KEY = "..."`). Ne jamais utiliser son mot de passe Google et ne jamais écrire une clé dans GitHub.
5. **Transformer en appli de bureau (Windows & Mac) :**
   - Chrome/Edge : `⋮` → *Enregistrer et partager* → *Installer la page en tant qu'application*.
   - Safari (Mac) : *Fichier* → *Ajouter au Dock*.

## 3. Pièges rencontrés & bons réflexes retenus
- **Édition sur GitHub :** toujours repasser par l'onglet `<> Code` (et non depuis l'historique d'un *Commit*, qui est en lecture seule).
- **Format CSV :** toujours utiliser un **point** pour les décimales (`51.45`) et jamais une virgule.
- **Auto-refresh sans tout recharger :** utiliser `@st.fragment(run_every="5m")` pour actualiser uniquement les données live.
- **Économiser les requêtes :** toujours mettre en cache les appels réseau/IA avec `@st.cache_data(ttl=...)`.

## 4. Journal des versions (Changelog)
- **V1 :** Suivi live des 5 lignes PEA (`yfinance`), répartition par transparence, compteur 12 ordres Crédit Agricole, simulateur de frais (0,48 % / 0,18 % / 0,12 %).
- **V2 / V3 :** Interface en 4 onglets, auto-refresh 5 min, bandeau macro + radar de repli 52 sem., veille Google News RSS (Marchés + Présidentielle 2027), diagnostic d'allocation et copilote IA Gemini.
- **V4 (à venir) :** Passage à un historique `transactions.csv` + courbe de performance dans le temps + sorties IA structurées (JSON).

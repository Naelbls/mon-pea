modeles_dispos = ["gemini-3.8-flash", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite"]
    modele_actif = modeles_dispos[0]

    for etape in range(1, max_etapes + 1):
        reponse = None
        for m in [modele_actif] + [x for x in modeles_dispos if x != modele_actif]:
            try:
                reponse = client.models.generate_content(
                    model=m,
                    contents=historique,
                    config=config,
                )
                modele_actif = m
                break
            except Exception as e:
                journal.append(f"⚠️ `{m}` indisponible ({type(e).__name__}), bascule sur le suivant...")

        if reponse is None:
            return "Tous les modèles Gemini sont temporairement saturés, réessaie dans 1 minute.", journal

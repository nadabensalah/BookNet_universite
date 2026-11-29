from bibliotheque import BIBLIOTHEQUE
from recherche import chercher


def separer(parametres):
    """'Le Petit Prince|Ahmed' -> ('Le Petit Prince', 'Ahmed')"""
    if "|" in parametres:
        titre, etudiant = parametres.rsplit("|", 1)
        return titre.strip(), (etudiant.strip() or "Anonyme")
    return parametres.strip(), "Anonyme"


def traiter_demande(demande):
    """Protocole BookNet :
       RECHERCHE:titre
       EMPRUNTER:titre|etudiant
       RETOURNER:titre|etudiant
       STOCK
       RESET
       MODE:LOCK  /  MODE:NOLOCK
    """

    demande = demande.strip()

    if demande == "STOCK":
        return BIBLIOTHEQUE.stock()

    if demande == "RESET":
        BIBLIOTHEQUE.reinitialiser()
        return "OK : stock reinitialise."

    if demande.startswith("MODE:"):
        mode = demande.split(":", 1)[1].strip().upper()
        if mode == "LOCK":
            BIBLIOTHEQUE.definir_mode(True)
            return "OK : mode AVEC verrou (Lock)."
        if mode == "NOLOCK":
            BIBLIOTHEQUE.definir_mode(False)
            return "OK : mode SANS verrou (race condition possible)."
        return "Erreur : mode inconnu (LOCK ou NOLOCK)."

    if demande.startswith("RECHERCHE:"):

        titre = demande.split(":", 1)[1].strip()

        if not titre:
            return "Erreur : veuillez saisir un titre."

        resultats = chercher(BIBLIOTHEQUE.livres, titre)

        if not resultats:
            return f"Aucun livre trouve pour : {titre}"

        reponse = f"{len(resultats)} resultat(s) pour : {titre}\n"

        for livre in resultats:
            dispo = livre["quantite_disponible"]
            total = livre["quantite_totale"]

            etat = f"Disponible ({dispo}/{total})" if dispo > 0 else "Indisponible"

            reponse += (
                f"\nTitre : {livre['titre']}"
                f"\nAuteur : {livre.get('auteur', 'Inconnu')}"
                f"\nDisponibilite : {etat}\n"
            )

        return reponse

    if demande.startswith("EMPRUNTER:"):
        titre, etudiant = separer(demande.split(":", 1)[1])
        if not titre:
            return "Erreur : veuillez saisir un titre."
        return BIBLIOTHEQUE.emprunter(titre, etudiant)

    if demande.startswith("RETOURNER:"):
        titre, etudiant = separer(demande.split(":", 1)[1])
        if not titre:
            return "Erreur : veuillez saisir un titre."
        return BIBLIOTHEQUE.retourner(titre, etudiant)

    return "Erreur : commande inconnue."

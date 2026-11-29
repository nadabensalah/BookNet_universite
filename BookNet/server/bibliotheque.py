import json
import os
import threading
import time

from journal import afficher
from recherche import normaliser, chercher

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FICHIER = os.path.join(BASE_DIR, "data", "livres_universite.json")

# Duree de la section critique : simule un acces lent au stock
# (base de donnees, disque...). C'est ce delai qui rend la
# "race condition" visible quand on desactive le verrou.
DELAI_SECTION_CRITIQUE = 0.4


class Bibliotheque:

    def __init__(self, chemin=FICHIER):
        self.chemin = chemin
        self.verrou = threading.Lock()   # exclusion mutuelle
        self.avec_verrou = True          # False = demo de la race condition
        self.nom = ""
        self.livres = []
        self.emprunts = []               # liste de (etudiant, id_livre)
        self.reinitialiser()

    # ------------------------------------------------------------
    def reinitialiser(self):
        with open(self.chemin, "r", encoding="utf-8") as f:
            data = json.load(f)

        self.nom = data.get("bibliotheque", "Bibliotheque")
        self.livres = data.get("livres", [])

        for livre in self.livres:
            livre["quantite_disponible"] = livre.get("quantite_totale", 1)

        self.emprunts = []

    def definir_mode(self, avec_verrou):
        self.avec_verrou = avec_verrou

    # ------------------------------------------------------------
    def trouver_un_livre(self, titre):
        """Retourne (livre, None) ou (None, message_d_erreur)."""
        trouves = chercher(self.livres, titre)

        if not trouves:
            return None, f"REFUS : aucun livre ne correspond a : {titre}"

        if len(trouves) > 1:
            exacts = [
                l for l in trouves
                if normaliser(l["titre"]) == normaliser(titre)
            ]
            if len(exacts) == 1:
                return exacts[0], None

            noms = ", ".join(l["titre"] for l in trouves)
            return None, f"Erreur : titre ambigu ({noms})"

        return trouves[0], None

    # ------------------------------------------------------------
    def emprunter(self, titre, etudiant):

        livre, erreur = self.trouver_un_livre(titre)
        if erreur:
            return erreur

        if self.avec_verrou:
            afficher(f"[verrou] {etudiant} attend l'acces a '{livre['titre']}'")

            with self.verrou:
                afficher(f"[verrou] {etudiant} ENTRE en section critique")
                reponse = self._emprunter(livre, etudiant)
                afficher(f"[verrou] {etudiant} QUITTE la section critique")

            return reponse

        # Mode SANS verrou : plusieurs threads peuvent lire le meme stock
        afficher(f"[sans verrou] {etudiant} accede a '{livre['titre']}'")
        return self._emprunter(livre, etudiant)

    def _emprunter(self, livre, etudiant):
        """SECTION CRITIQUE : lecture du stock, puis ecriture."""

        if (etudiant, livre["id"]) in self.emprunts:
            return f"REFUS : {etudiant} a deja emprunte {livre['titre']}."

        dispo = livre["quantite_disponible"]          # 1) lecture
        afficher(f"{etudiant} lit le stock de '{livre['titre']}' : {dispo}")

        time.sleep(DELAI_SECTION_CRITIQUE)            # traitement lent

        total = livre["quantite_totale"]

        if dispo > 0:
            livre["quantite_disponible"] = dispo - 1  # 2) ecriture
            self.emprunts.append((etudiant, livre["id"]))
            afficher(
                f"{etudiant} : emprunt ACCEPTE, stock ecrit = {dispo - 1}"
            )
            return (
                f"OK : {etudiant} a emprunte {livre['titre']}. "
                f"Exemplaires restants : {dispo - 1}/{total}"
            )

        afficher(f"{etudiant} : emprunt REFUSE (stock = 0)")
        return (
            f"REFUS : plus d'exemplaire disponible de "
            f"{livre['titre']} pour {etudiant}."
        )

    # ------------------------------------------------------------
    def retourner(self, titre, etudiant):

        livre, erreur = self.trouver_un_livre(titre)
        if erreur:
            return erreur

        with self.verrou:
            if (etudiant, livre["id"]) not in self.emprunts:
                return f"REFUS : {etudiant} n'a pas emprunte {livre['titre']}."

            self.emprunts.remove((etudiant, livre["id"]))
            livre["quantite_disponible"] = min(
                livre["quantite_disponible"] + 1, livre["quantite_totale"]
            )

            afficher(f"{etudiant} a retourne '{livre['titre']}'")
            return (
                f"OK : {etudiant} a retourne {livre['titre']}. "
                f"Exemplaires disponibles : "
                f"{livre['quantite_disponible']}/{livre['quantite_totale']}"
            )

    # ------------------------------------------------------------
    def stock(self):
        """Format machine : une ligne par livre (lu par l'interface)."""
        mode = "LOCK" if self.avec_verrou else "NOLOCK"
        lignes = [f"STOCK : mode={mode} emprunts={len(self.emprunts)}"]

        for l in self.livres:
            lignes.append(
                f"{l['id']}|{l['titre']}|{l.get('auteur', 'Inconnu')}|"
                f"{l['quantite_disponible']}|{l['quantite_totale']}"
            )

        return "\n".join(lignes)


# Instance unique, partagee par tous les threads du serveur
BIBLIOTHEQUE = Bibliotheque()

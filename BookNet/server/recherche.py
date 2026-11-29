import unicodedata


def normaliser(texte):
    """Minuscules + sans accents + espaces propres.
    Ex : "L'Etranger" et "L'Etranger" (avec accent) donnent la meme chaine."""
    texte = unicodedata.normalize("NFD", str(texte))
    texte = "".join(c for c in texte if unicodedata.category(c) != "Mn")
    return " ".join(texte.lower().split())


def chercher(livres, titre_recherche):
    """Retourne les livres dont le titre contient le texte recherche."""
    cherche = normaliser(titre_recherche)
    return [l for l in livres if cherche in normaliser(l.get("titre", ""))]

from datetime import datetime


def afficher(message):
    """Affiche un message horodate (visible dans le journal serveur)."""
    heure = datetime.now().strftime("%H:%M:%S.%f")[:-3]
    print(f"[{heure}] {message}", flush=True)

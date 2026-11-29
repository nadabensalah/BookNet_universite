import socket
import threading
import time

from gestion import traiter_demande
from journal import afficher

HOST = "127.0.0.1"
PORT = 5000

# Delai reseau/traitement simule pour les commandes "metier"
# (les commandes de controle STOCK / RESET / MODE sont immediates)
DELAI_TRAITEMENT = 1.0
COMMANDES_LENTES = ("RECHERCHE:", "EMPRUNTER:", "RETOURNER:")


def traiter_client(client_socket, adresse):

    afficher(f"Nouvelle connexion : {adresse}")

    try:
        while True:
            demande = client_socket.recv(1024).decode("utf-8")

            if not demande:
                break

            afficher(f"Demande de {adresse} : {demande}")

            if demande.startswith(COMMANDES_LENTES):
                time.sleep(DELAI_TRAITEMENT)

            try:
                reponse = traiter_demande(demande)
            except Exception as e:
                # Toujours repondre au client, meme en cas d'erreur
                afficher(f"Erreur de traitement : {e}")
                reponse = f"Erreur serveur : {e}"

            client_socket.sendall(reponse.encode("utf-8"))

            afficher(f"Reponse envoyee a {adresse}")

    except ConnectionError:
        afficher(f"Connexion interrompue : {adresse}")

    except Exception as e:
        afficher(f"Erreur : {e}")

    finally:
        client_socket.close()
        afficher(f"Client deconnecte : {adresse}")


serveur = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
serveur.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)

serveur.bind((HOST, PORT))
serveur.listen()

afficher("========== BOOKNET - BIBLIOTHEQUE UNIVERSITAIRE ==========")
afficher("Serveur demarre...")
afficher(f"Adresse : {HOST}:{PORT}")
afficher("En attente des etudiants...")

try:
    while True:

        client_socket, adresse = serveur.accept()

        thread = threading.Thread(
            target=traiter_client,
            args=(client_socket, adresse),
            daemon=True
        )

        thread.start()

except KeyboardInterrupt:
    afficher("Arret du serveur...")

finally:
    serveur.close()

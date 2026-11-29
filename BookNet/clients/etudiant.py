
import socket
import sys

HOST = "127.0.0.1"
PORT = 5000

nom = sys.argv[1] if len(sys.argv) > 1 else "Etudiant"
titre = sys.argv[2] if len(sys.argv) > 2 else "Le Petit Prince"

client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
client.settimeout(15)

try:
    client.connect((HOST, PORT))
    print(f"{nom} connecte au serveur BookNet")

    client.sendall(f"EMPRUNTER:{titre}|{nom}".encode("utf-8"))

    print("Reponse du serveur :", client.recv(4096).decode("utf-8"))

except ConnectionRefusedError:
    print("Erreur : le serveur n'est pas demarre.")

except socket.timeout:
    print("Erreur : delai d'attente depasse.")

finally:
    client.close()

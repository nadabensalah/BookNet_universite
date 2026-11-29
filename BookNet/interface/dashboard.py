import os
import json
import sys
import socket
import time
import subprocess
from pathlib import Path
from datetime import datetime

from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout,
    QHBoxLayout, QLabel, QPushButton, QFrame,
    QTableWidget, QTableWidgetItem,
    QHeaderView, QMessageBox, QProgressBar,
    QGraphicsDropShadowEffect, QAbstractItemView,
    QLineEdit, QComboBox, QSpinBox, QScrollArea
)
from PyQt6.QtCore import QThread, pyqtSignal, Qt, QTimer
from PyQt6.QtGui import QColor, QFont


# Chemin du projet BookNet (interface/ -> racine du projet)
ROOT = Path(__file__).resolve().parent.parent
HOST = "127.0.0.1"
PORT = 5000
FICHIER_LIVRES = ROOT / "data" / "livres_universite.json"

NOMS = [
    "Ahmed", "Sarra", "Youssef", "Nour", "Mehdi", "Ines", "Karim",
    "Salma", "Omar", "Lina", "Rami", "Yasmine", "Aymen", "Fatma", "Hamza"
]

# ==========================================
# PALETTE
# ==========================================

BLUE = "#2563EB"
BLUE_DARK = "#1D4ED8"
BLUE_LIGHT = "#DBEAFE"
BLUE_SOFT = "#EFF6FF"
GREEN = "#16A34A"
GREEN_LIGHT = "#DCFCE7"
RED = "#DC2626"
RED_LIGHT = "#FEE2E2"
ORANGE = "#D97706"
ORANGE_LIGHT = "#FEF3C7"
BG = "#F5F8FF"
TEXT = "#0F172A"
MUTED = "#64748B"
BORDER = "#E2E8F0"


def nom_etudiant(i):
    """Ahmed, Sarra, ... puis Ahmed2, Sarra2... si plus de 15 etudiants."""
    nom = NOMS[i % len(NOMS)]
    return nom if i < len(NOMS) else f"{nom}{i // len(NOMS) + 1}"


def charger_titres():
    """Titres proposes dans la liste deroulante (lus dans data/)."""
    try:
        with open(FICHIER_LIVRES, "r", encoding="utf-8") as f:
            data = json.load(f)
        return [l["titre"] for l in data.get("livres", [])]
    except Exception:
        return ["Le Petit Prince", "L'Etranger", "Les Miserables"]


# ==========================================
# CLIENT RESEAU
# ==========================================

def envoyer_requete(demande):
    """Envoie une demande au serveur BookNet.
    Retourne (reponse, statut, duree) avec statut = ok | refus | erreur."""

    debut = time.perf_counter()
    client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    client.settimeout(20)

    try:
        client.connect((HOST, PORT))
        client.sendall(demande.encode("utf-8"))

        reponse = client.recv(8192)
        duree = time.perf_counter() - debut

        # Lire la suite eventuelle (reponse longue en plusieurs paquets)
        client.settimeout(0.2)
        try:
            while True:
                morceau = client.recv(8192)
                if not morceau:
                    break
                reponse += morceau
        except socket.timeout:
            pass

        texte = reponse.decode("utf-8", errors="replace")

        if not texte:
            return "Aucune reponse du serveur", "erreur", duree
        if texte.startswith("REFUS"):
            return texte, "refus", duree
        if texte.startswith("Erreur"):
            return texte, "erreur", duree

        return texte, "ok", duree

    except Exception as e:
        return str(e), "erreur", time.perf_counter() - debut

    finally:
        client.close()


# ==========================================
# THREADS
# ==========================================

class ClientWorker(QThread):
    """Un etudiant = un thread = une connexion au serveur."""

    log_signal = pyqtSignal(str)
    result_signal = pyqtSignal(int, str, str, float)

    def __init__(self, row, etudiant, demande):
        super().__init__()
        self.row = row
        self.etudiant = etudiant
        self.demande = demande

    def run(self):
        self.log_signal.emit(f"{self.etudiant} : envoi de la demande")
        reponse, statut, duree = envoyer_requete(self.demande)

        if statut == "erreur":
            self.log_signal.emit(f"Erreur {self.etudiant} : {reponse}")
        else:
            self.log_signal.emit(
                f"{self.etudiant} : reponse recue en {duree:.2f} s"
            )

        self.result_signal.emit(self.row, reponse, statut, duree)


class ServerReader(QThread):
    """Lit la sortie du serveur en direct (journal serveur)."""

    line_signal = pyqtSignal(str)

    def __init__(self, process):
        super().__init__()
        self.process = process

    def run(self):
        try:
            for ligne in self.process.stdout:
                ligne = ligne.rstrip()
                if ligne:
                    self.line_signal.emit(ligne)
        except Exception:
            pass


# ==========================================
# INTERFACE PRINCIPALE
# ==========================================

class BookNetDashboard(QMainWindow):

    def __init__(self):
        super().__init__()

        self.setWindowTitle("BookNet - Bibliotheque universitaire")
        self.setMinimumSize(900, 560)

        # Taille adaptee a l'ecran (evite le contenu coupe ou superpose)
        ecran = QApplication.primaryScreen().availableGeometry()
        self.resize(
            min(1280, int(ecran.width() * 0.95)),
            min(900, int(ecran.height() * 0.92))
        )

        self.server_process = None
        self.server_reader = None
        self.workers = []

        self.journal = []
        self.server_output = []

        self.manuel = False
        self.total_clients = 0
        self.pending = 0
        self.accepted = 0
        self.refused = 0
        self.errors = 0
        self.stock_initial = 0
        self.stock_total = 0
        self.titre_sim = ""
        self.mode_sim = "LOCK"
        self.t_start = 0.0

        self.init_ui()
        self.update_buttons()

        # Surveille le serveur (s'il plante ou est ferme de l'exterieur)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.check_server_alive)
        self.timer.start(1000)

    # ======================================
    # CONSTRUCTION DE L'INTERFACE
    # ======================================

    def init_ui(self):

        # Le contenu est dans une zone defilante : si la fenetre est trop
        # petite (ecran a forte mise a l'echelle), on defile au lieu de
        # superposer les elements.
        central = QWidget()
        central.setObjectName("content")

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(central)
        self.setCentralWidget(scroll)

        main_layout = QVBoxLayout(central)
        main_layout.setContentsMargins(30, 22, 30, 22)
        main_layout.setSpacing(16)

        # ---------- EN-TETE ----------
        header = QHBoxLayout()

        title_box = QVBoxLayout()
        title_box.setSpacing(2)

        title = QLabel("BookNet")
        title.setObjectName("title")

        subtitle = QLabel(
            "Bibliotheque universitaire - emprunts concurrents "
            "par plusieurs etudiants"
        )
        subtitle.setObjectName("subtitle")

        title_box.addWidget(title)
        title_box.addWidget(subtitle)

        self.server_status = QLabel()
        self.set_badge("off")

        header.addLayout(title_box)
        header.addStretch()
        header.addWidget(
            self.server_status, alignment=Qt.AlignmentFlag.AlignVCenter
        )

        main_layout.addLayout(header)

        # ---------- STATISTIQUES ----------
        stats_layout = QHBoxLayout()
        stats_layout.setSpacing(16)

        self.stat_clients = self.create_stat_card("Etudiants", "0", BLUE)
        self.stat_success = self.create_stat_card("Emprunts acceptes", "0", GREEN)
        self.stat_refused = self.create_stat_card("Refuses", "0", ORANGE)
        self.stat_stock = self.create_stat_card("Stock restant", "-", BLUE_DARK)
        self.stat_total = self.create_stat_card("Temps total", "0.00 s", MUTED)

        for card in [
            self.stat_clients, self.stat_success, self.stat_refused,
            self.stat_stock, self.stat_total
        ]:
            stats_layout.addWidget(card)

        main_layout.addLayout(stats_layout)

        # ---------- COMMANDES (2 cartes cote a cote) ----------
        controls_row = QHBoxLayout()
        controls_row.setSpacing(16)

        # --- Carte 1 : serveur + simulation ---
        card_sim = QFrame()
        card_sim.setObjectName("card")
        self.add_shadow(card_sim)
        sim_layout = QVBoxLayout(card_sim)
        sim_layout.setContentsMargins(20, 16, 20, 16)
        sim_layout.setSpacing(10)

        sim_title = QLabel("1. Simulation : etudiants en concurrence")
        sim_title.setObjectName("section")
        sim_layout.addWidget(sim_title)

        server_row = QHBoxLayout()
        self.start_button = QPushButton("▶  Demarrer le serveur")
        self.start_button.clicked.connect(self.start_server)
        self.stop_button = QPushButton("■  Arreter")
        self.stop_button.setObjectName("secondary")
        self.stop_button.clicked.connect(self.stop_server)
        server_row.addWidget(self.start_button, stretch=2)
        server_row.addWidget(self.stop_button, stretch=1)
        sim_layout.addLayout(server_row)

        livre_row = QHBoxLayout()
        livre_row.setSpacing(10)
        lbl_livre = QLabel("Livre :")
        lbl_livre.setObjectName("hint")
        self.combo_livre = QComboBox()
        for titre in charger_titres():
            self.combo_livre.addItem(titre, titre)
        lbl_n = QLabel("Etudiants :")
        lbl_n.setObjectName("hint")
        self.spin_clients = QSpinBox()
        self.spin_clients.setRange(2, 30)
        self.spin_clients.setValue(8)
        livre_row.addWidget(lbl_livre)
        livre_row.addWidget(self.combo_livre, stretch=1)
        livre_row.addWidget(lbl_n)
        livre_row.addWidget(self.spin_clients)
        sim_layout.addLayout(livre_row)

        mode_row = QHBoxLayout()
        mode_row.setSpacing(10)
        lbl_mode = QLabel("Synchronisation :")
        lbl_mode.setObjectName("hint")
        self.combo_mode = QComboBox()
        self.combo_mode.addItem("Avec verrou (Lock) - correct", "LOCK")
        mode_row.addWidget(lbl_mode)
        mode_row.addWidget(self.combo_mode, stretch=1)
        sim_layout.addLayout(mode_row)

        self.simulation_button = QPushButton("Lancer la simulation")
        self.simulation_button.clicked.connect(self.start_simulation)
        sim_layout.addWidget(self.simulation_button)

        controls_row.addWidget(card_sim, stretch=1)

        # --- Carte 2 : operation manuelle ---
        card_search = QFrame()
        card_search.setObjectName("card")
        self.add_shadow(card_search)
        search_layout = QVBoxLayout(card_search)
        search_layout.setContentsMargins(20, 16, 20, 16)
        search_layout.setSpacing(10)

        search_title = QLabel("2. Un etudiant, une operation")
        search_title.setObjectName("section")
        search_layout.addWidget(search_title)

        self.name_input = QLineEdit()
        self.name_input.setPlaceholderText("Nom de l'etudiant (ex : Ahmed)")
        search_layout.addWidget(self.name_input)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText(
            "Titre du livre (ex : Le Petit Prince)"
        )
        self.search_input.returnPressed.connect(self.manual_emprunter)
        search_layout.addWidget(self.search_input)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        self.search_button = QPushButton("  Rechercher")
        self.search_button.setObjectName("secondary")
        self.search_button.clicked.connect(self.manual_rechercher)
        self.borrow_button = QPushButton("  Emprunter")
        self.borrow_button.clicked.connect(self.manual_emprunter)
        self.return_button = QPushButton(" Retourner")
        self.return_button.setObjectName("secondary")
        self.return_button.clicked.connect(self.manual_retourner)
        btn_row.addWidget(self.search_button)
        btn_row.addWidget(self.borrow_button)
        btn_row.addWidget(self.return_button)
        search_layout.addLayout(btn_row)

        hint = QLabel(
            "."
        )
        hint.setObjectName("hint")
        hint.setWordWrap(True)
        search_layout.addWidget(hint)

        controls_row.addWidget(card_search, stretch=1)

        main_layout.addLayout(controls_row)

        # ---------- PROGRESSION + VERDICT ----------
        progress_row = QHBoxLayout()
        progress_row.setSpacing(14)

        self.progress_label = QLabel("Aucune simulation en cours")
        self.progress_label.setObjectName("hint")
        self.progress = QProgressBar()
        self.progress.setRange(0, 5)
        self.progress.setValue(0)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(10)

        self.verdict_label = QLabel("")

        progress_row.addWidget(self.progress_label)
        progress_row.addWidget(self.progress, stretch=1)
        progress_row.addWidget(self.verdict_label)

        main_layout.addLayout(progress_row)

        # ---------- TABLEAU ----------
        table_card = QFrame()
        table_card.setObjectName("card")
        self.add_shadow(table_card)

        table_layout = QVBoxLayout(table_card)
        table_layout.setContentsMargins(20, 14, 20, 14)
        table_layout.setSpacing(8)

        table_title = QLabel("Demandes des etudiants")
        table_title.setObjectName("section")
        table_layout.addWidget(table_title)

        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels([
            "#", "Etudiant", "Demande", "Statut", "Reponse du serveur", "Temps"
        ])

        hv = self.table.horizontalHeader()
        hv.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        for col in (0, 1, 3, 5):
            hv.setSectionResizeMode(
                col, QHeaderView.ResizeMode.ResizeToContents
            )
        hv.setHighlightSections(False)

        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(38)
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers
        )
        self.table.setSelectionMode(
            QAbstractItemView.SelectionMode.NoSelection
        )
        self.table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.table.setMinimumHeight(190)

        table_layout.addWidget(self.table)
        main_layout.addWidget(table_card, stretch=3)

        # ---------- STOCK DES LIVRES ----------
        stock_card = QFrame()
        stock_card.setObjectName("card")
        self.add_shadow(stock_card)

        stock_layout = QVBoxLayout(stock_card)
        stock_layout.setContentsMargins(20, 14, 20, 14)
        stock_layout.setSpacing(8)

        stock_title = QLabel("Stock des livres")
        stock_title.setObjectName("section")
        stock_layout.addWidget(stock_title)

        self.stock_table = QTableWidget(0, 4)
        self.stock_table.setHorizontalHeaderLabels(
            ["Livre", "Auteur", "Disponibles", "Total"]
        )
        shv = self.stock_table.horizontalHeader()
        shv.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        shv.setHighlightSections(False)
        self.stock_table.verticalHeader().setVisible(False)
        self.stock_table.verticalHeader().setDefaultSectionSize(34)
        self.stock_table.setShowGrid(False)
        self.stock_table.setAlternatingRowColors(True)
        self.stock_table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers
        )
        self.stock_table.setSelectionMode(
            QAbstractItemView.SelectionMode.NoSelection
        )
        self.stock_table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.stock_table.setMinimumHeight(190)

        stock_layout.addWidget(self.stock_table)
        main_layout.addWidget(stock_card, stretch=2)

        self.apply_style()

    # ======================================
    # STYLE (QSS)
    # ======================================

    def apply_style(self):

        self.setStyleSheet(f"""
            QMainWindow, QWidget#content, QScrollArea {{
                background-color: {BG};
            }}

            QWidget {{
                font-family: "Segoe UI", "Inter", "Helvetica Neue", Arial;
                font-size: 13px;
                color: {TEXT};
            }}

            QLabel {{ background: transparent; }}

            QLabel#title {{
                font-size: 30px; font-weight: 800; color: {BLUE};
            }}
            QLabel#subtitle {{ color: {MUTED}; font-size: 13px; }}
            QLabel#section {{ font-size: 15px; font-weight: 700; }}
            QLabel#hint {{ color: {MUTED}; font-size: 12px; }}

            QFrame#card {{
                background-color: white;
                border: 1px solid {BORDER};
                border-radius: 14px;
            }}

            QPushButton {{
                background-color: {BLUE};
                color: white;
                border: none;
                border-radius: 10px;
                padding: 9px 16px;
                font-weight: 600;
                min-height: 20px;
            }}
            QPushButton:hover {{ background-color: {BLUE_DARK}; }}
            QPushButton:disabled {{
                background-color: #CBD5E1; color: #F8FAFC;
            }}

            QPushButton#secondary {{
                background-color: {BLUE_SOFT};
                color: {BLUE};
                border: 1px solid {BLUE_LIGHT};
            }}
            QPushButton#secondary:hover {{ background-color: {BLUE_LIGHT}; }}
            QPushButton#secondary:disabled {{
                background-color: #F1F5F9; color: #94A3B8;
                border: 1px solid {BORDER};
            }}

            QPushButton#ghost {{
                background: transparent; color: {MUTED};
                padding: 4px 10px; border-radius: 8px;
            }}
            QPushButton#ghost:hover {{
                background-color: {BLUE_SOFT}; color: {BLUE};
            }}

            QLineEdit, QSpinBox, QComboBox {{
                background-color: white;
                border: 1px solid #CBD5E1;
                border-radius: 8px;
                padding: 7px 10px;
                min-height: 20px;
            }}
            QLineEdit:focus, QSpinBox:focus, QComboBox:focus {{
                border: 1px solid {BLUE};
            }}
            QLineEdit:disabled, QSpinBox:disabled, QComboBox:disabled {{
                background-color: #F1F5F9; color: #94A3B8;
            }}
            QComboBox QAbstractItemView {{
                background: white;
                selection-background-color: {BLUE_LIGHT};
                selection-color: {TEXT};
                border: 1px solid {BORDER};
            }}

            QProgressBar {{
                background-color: {BLUE_LIGHT}; border: none;
                border-radius: 5px;
            }}
            QProgressBar::chunk {{
                background-color: {BLUE}; border-radius: 5px;
            }}

            QTableWidget {{
                background-color: white;
                alternate-background-color: {BLUE_SOFT};
                border: none;
                selection-background-color: {BLUE_LIGHT};
                selection-color: {TEXT};
            }}
            QTableWidget::item {{ padding: 6px 10px; border: none; }}

            QHeaderView::section {{
                background-color: {BLUE_SOFT};
                color: {BLUE};
                font-weight: 700;
                font-size: 12px;
                padding: 10px;
                border: none;
                border-bottom: 2px solid {BLUE_LIGHT};
            }}

            QScrollBar:vertical {{
                background: transparent; width: 10px; margin: 2px;
            }}
            QScrollBar::handle:vertical {{
                background: #CBD5E1; border-radius: 4px; min-height: 30px;
            }}
            QScrollBar::handle:vertical:hover {{ background: #94A3B8; }}
            QScrollBar::add-line:vertical,
            QScrollBar::sub-line:vertical {{ height: 0; }}

            QScrollBar:horizontal {{
                background: transparent; height: 10px; margin: 2px;
            }}
            QScrollBar::handle:horizontal {{
                background: #CBD5E1; border-radius: 4px; min-width: 30px;
            }}
            QScrollBar::add-line:horizontal,
            QScrollBar::sub-line:horizontal {{ width: 0; }}
        """)

    # ======================================
    # OUTILS D'INTERFACE
    # ======================================

    def add_shadow(self, widget):
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(24)
        shadow.setOffset(0, 4)
        shadow.setColor(QColor(37, 99, 235, 30))
        widget.setGraphicsEffect(shadow)

    def set_badge(self, state):
        if state == "on":
            self.server_status.setText("●  Serveur en ligne")
            fg, bg = GREEN, GREEN_LIGHT
        else:
            self.server_status.setText("●  Serveur arrete")
            fg, bg = RED, RED_LIGHT

        self.server_status.setStyleSheet(
            f"color:{fg};background-color:{bg};"
            "font-weight:700;font-size:13px;"
            "padding:8px 16px;border-radius:15px;"
        )

    def set_verdict(self, texte, ok=None):
        if ok is None:
            self.verdict_label.setText("")
            self.verdict_label.setStyleSheet("")
            return

        fg, bg = (GREEN, GREEN_LIGHT) if ok else (RED, RED_LIGHT)
        self.verdict_label.setText(texte)
        self.verdict_label.setStyleSheet(
            f"color:{fg};background-color:{bg};font-weight:700;"
            "font-size:13px;padding:6px 14px;border-radius:12px;"
        )

    def create_stat_card(self, titre, valeur, couleur):

        card = QFrame()
        card.setObjectName("card")
        card.setStyleSheet(
            f"QFrame#card{{background:white;border:1px solid {BORDER};"
            f"border-left:5px solid {couleur};border-radius:14px;}}"
        )
        self.add_shadow(card)

        layout = QVBoxLayout(card)
        layout.setContentsMargins(20, 14, 20, 14)
        layout.setSpacing(2)

        label = QLabel(titre.upper())
        label.setStyleSheet(
            f"color:{MUTED};font-weight:700;font-size:11px;"
            "letter-spacing:1px;"
        )

        value = QLabel(valeur)
        value.setStyleSheet(
            f"font-size:26px;font-weight:800;color:{couleur};"
        )

        layout.addWidget(label)
        layout.addWidget(value)
        card.value_label = value

        return card

    def update_buttons(self):
        server_on = (
            self.server_process is not None
            and self.server_process.poll() is None
        )
        busy = self.pending > 0
        ready = server_on and not busy

        self.start_button.setEnabled(not server_on)
        self.stop_button.setEnabled(ready)
        self.simulation_button.setEnabled(ready)
        for w in (self.search_button, self.borrow_button, self.return_button,
                  self.search_input, self.name_input):
            w.setEnabled(ready)
        for w in (self.spin_clients, self.combo_mode, self.combo_livre):
            w.setEnabled(not busy)

    # ======================================
    # JOURNAUX INTERNES (non affiches dans l'interface)
    # ======================================

    def add_log(self, message):
        """Garde les derniers evenements en memoire (pour le debogage)."""
        heure = datetime.now().strftime("%H:%M:%S")
        self.journal.append(f"[{heure}] {message}")
        del self.journal[:-200]

    def add_server_log(self, ligne):
        self.server_output.append(ligne)
        del self.server_output[:-200]

    # ======================================
    # CELLULES DU TABLEAU
    # ======================================

    def make_status_item(self, texte):

        item = QTableWidgetItem(texte)
        item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

        font = QFont()
        font.setBold(True)
        item.setFont(font)

        if texte in ("Accepte", "Rendu", "Succes"):
            fg, bg = GREEN, GREEN_LIGHT
        elif texte == "Refuse":
            fg, bg = ORANGE, ORANGE_LIGHT
        elif texte == "Erreur":
            fg, bg = RED, RED_LIGHT
        else:
            fg, bg = BLUE, BLUE_LIGHT

        item.setForeground(QColor(fg))
        item.setBackground(QColor(bg))
        return item

    # ======================================
    # STOCK (lu sur le serveur)
    # ======================================

    def refresh_stock(self):
        """Lit le stock sur le serveur, met a jour l'onglet Stock.
        Retourne {titre: (disponibles, total)} ou {} en cas d'echec."""

        reponse, statut, _ = envoyer_requete("STOCK")
        if statut == "erreur":
            return {}

        stock = {}
        lignes = reponse.strip().split("\n")[1:]
        self.stock_table.setRowCount(0)

        for ligne in lignes:
            parts = ligne.split("|")
            if len(parts) != 5:
                continue

            _, titre, auteur, dispo, total = parts
            dispo, total = int(dispo), int(total)
            stock[titre] = (dispo, total)

            r = self.stock_table.rowCount()
            self.stock_table.insertRow(r)
            self.stock_table.setItem(r, 0, QTableWidgetItem(titre))
            self.stock_table.setItem(r, 1, QTableWidgetItem(auteur))

            d = QTableWidgetItem(str(dispo))
            d.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            d.setForeground(QColor(GREEN if dispo > 0 else RED))
            font = QFont()
            font.setBold(True)
            d.setFont(font)
            self.stock_table.setItem(r, 2, d)

            t = QTableWidgetItem(str(total))
            t.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.stock_table.setItem(r, 3, t)

        return stock

    # ======================================
    # SERVEUR
    # ======================================

    def start_server(self):

        env = dict(os.environ)
        env["PYTHONUNBUFFERED"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"

        flags = 0
        if os.name == "nt":
            flags = subprocess.CREATE_NO_WINDOW

        try:
            self.server_process = subprocess.Popen(
                [sys.executable, str(ROOT / "server" / "main.py")],
                cwd=str(ROOT / "server"),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                env=env,
                creationflags=flags
            )
        except Exception as e:
            QMessageBox.critical(self, "Erreur", str(e))
            return

        self.server_reader = ServerReader(self.server_process)
        self.server_reader.line_signal.connect(self.add_server_log)
        self.server_reader.start()

        time.sleep(0.6)

        if self.server_process.poll() is not None:
            self.server_reader.wait(1000)
            cause = "\n".join(self.server_output[-6:])
            QMessageBox.warning(
                self,
                "Erreur serveur",
                "Le serveur n'a pas pu demarrer.\n"
                "Verifiez que le port 5000 n'est pas deja utilise "
                "(un ancien serveur tourne peut-etre encore).\n\n"
                + cause
            )
            self.server_process = None
            self.update_buttons()
            return

        self.set_badge("on")
        self.add_log("Serveur BookNet demarre.")
        self.refresh_stock()
        self.update_buttons()

    def stop_server(self):

        if self.pending > 0:
            QMessageBox.warning(
                self,
                "Simulation en cours",
                "Attendez la fin des operations avant d'arreter le serveur."
            )
            return

        if self.server_process:
            self.server_process.terminate()
            try:
                self.server_process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.server_process.kill()

            if self.server_reader:
                self.server_reader.wait(1500)

            self.server_process = None

        self.set_badge("off")
        self.add_log("Serveur BookNet arrete.")
        self.update_buttons()

    def check_server_alive(self):

        if (
            self.server_process is not None
            and self.server_process.poll() is not None
        ):
            self.server_process = None
            self.set_badge("off")
            self.add_log("Erreur : le serveur s'est arrete de maniere inattendue.")
            self.update_buttons()

    def server_ready(self):
        if not self.server_process or self.server_process.poll() is not None:
            QMessageBox.warning(
                self, "Attention", "Demarrez le serveur d'abord."
            )
            return False
        return True

    # ======================================
    # SIMULATION : N ETUDIANTS, MEME LIVRE
    # ======================================

    def start_simulation(self):

        if not self.server_ready():
            return

        titre = self.combo_livre.currentData()
        n = self.spin_clients.value()
        mode = self.combo_mode.currentData()

        # Preparation : mode de synchronisation + stock remis a zero
        _, st1, _ = envoyer_requete(f"MODE:{mode}")
        _, st2, _ = envoyer_requete("RESET")
        stock = self.refresh_stock()

        if st1 == "erreur" or st2 == "erreur" or titre not in stock:
            QMessageBox.warning(
                self, "Erreur",
                "Impossible de preparer la simulation (serveur injoignable)."
            )
            return

        self.titre_sim = titre
        self.mode_sim = mode
        self.stock_initial, self.stock_total = stock[titre]

        nom_mode = "AVEC verrou" if mode == "LOCK" else "SANS verrou"
        self.add_log(
            f"{n} etudiants veulent '{titre}' "
            f"({self.stock_initial} exemplaire(s)) - {nom_mode}."
        )

        demandes = [
            (nom_etudiant(i), f"EMPRUNTER:{titre}|{nom_etudiant(i)}")
            for i in range(n)
        ]
        self.lancer(demandes, manuel=False)

    # ======================================
    # OPERATIONS MANUELLES
    # ======================================

    def manual(self, verbe):

        if not self.server_ready():
            return

        titre = self.search_input.text().strip()
        etudiant = self.name_input.text().strip() or "Anonyme"

        if not titre:
            QMessageBox.information(
                self, "Livre", "Saisissez un titre de livre."
            )
            return

        if verbe == "RECHERCHE":
            demande = f"RECHERCHE:{titre}"
        else:
            demande = f"{verbe}:{titre}|{etudiant}"

        self.add_log(f"{etudiant} : {verbe.lower()} '{titre}'")
        self.lancer([(etudiant, demande)], manuel=True)

    def manual_rechercher(self):
        self.manual("RECHERCHE")

    def manual_emprunter(self):
        self.manual("EMPRUNTER")

    def manual_retourner(self):
        self.manual("RETOURNER")

    # ======================================
    # LANCEMENT DES THREADS CLIENTS
    # ======================================

    def lancer(self, demandes, manuel):

        self.manuel = manuel

        if not manuel:
            self.table.setRowCount(0)
            self.total_clients = len(demandes)
            self.accepted = 0
            self.refused = 0
            self.errors = 0
            self.set_verdict("", None)

            self.stat_clients.value_label.setText(str(self.total_clients))
            self.stat_success.value_label.setText("0")
            self.stat_refused.value_label.setText("0")
            self.stat_stock.value_label.setText(
                f"{self.stock_initial} / {self.stock_total}"
            )
            self.stat_total.value_label.setText("0.00 s")

            self.progress.setRange(0, self.total_clients)
            self.progress.setValue(0)
            self.progress_label.setText(
                f"En cours : 0 / {self.total_clients} traites"
            )

        self.pending = len(demandes)
        base = self.table.rowCount()
        self.workers = []

        for i, (etudiant, demande) in enumerate(demandes):
            row = base + i
            self.table.insertRow(row)

            num = QTableWidgetItem(str(row + 1))
            num.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

            verbe = demande.split(":", 1)[0]
            texte = demande.split(":", 1)[1].split("|")[0]

            cell = QTableWidgetItem(f"{verbe.capitalize()} : {texte}")
            cell.setData(Qt.ItemDataRole.UserRole, verbe)

            self.table.setItem(row, 0, num)
            self.table.setItem(row, 1, QTableWidgetItem(etudiant))
            self.table.setItem(row, 2, cell)
            self.table.setItem(row, 3, self.make_status_item("En attente"))
            self.table.setItem(row, 4, QTableWidgetItem("..."))
            self.table.setItem(row, 5, QTableWidgetItem("..."))

            w = ClientWorker(row, etudiant, demande)
            w.log_signal.connect(self.add_log)
            w.result_signal.connect(self.update_result)
            self.workers.append(w)

        self.table.scrollToBottom()
        self.t_start = time.perf_counter()
        self.update_buttons()

        # Tous les threads demarrent quasi en meme temps
        for w in self.workers:
            w.start()

    # ======================================
    # RESULTATS
    # ======================================

    def update_result(self, row, reponse, statut, duree):

        verbe = self.table.item(row, 2).data(Qt.ItemDataRole.UserRole)

        if statut == "ok":
            libelle = {"EMPRUNTER": "Accepte", "RETOURNER": "Rendu"}.get(
                verbe, "Succes"
            )
        elif statut == "refus":
            libelle = "Refuse"
        else:
            libelle = "Erreur"

        self.table.setItem(row, 3, self.make_status_item(libelle))

        resume = " | ".join(
            l.strip() for l in reponse.split("\n") if l.strip()
        )
        item = QTableWidgetItem(resume)
        item.setToolTip(reponse.strip())
        self.table.setItem(row, 4, item)

        temps = QTableWidgetItem(f"{duree:.2f} s")
        temps.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        self.table.setItem(row, 5, temps)

        self.pending -= 1

        if not self.manuel:
            if statut == "ok":
                self.accepted += 1
            elif statut == "refus":
                self.refused += 1
            else:
                self.errors += 1

            termine = self.total_clients - self.pending

            self.stat_success.value_label.setText(str(self.accepted))
            self.stat_refused.value_label.setText(str(self.refused))
            self.stat_total.value_label.setText(
                f"{time.perf_counter() - self.t_start:.2f} s"
            )
            self.progress.setValue(termine)
            self.progress_label.setText(
                f"En cours : {termine} / {self.total_clients} traites"
            )

        if self.pending == 0:
            self.operations_terminees()

    def operations_terminees(self):

        total = time.perf_counter() - self.t_start
        stock = self.refresh_stock()

        if self.manuel:
            self.add_log("Operation terminee.")
        else:
            self.stat_total.value_label.setText(f"{total:.2f} s")
            self.progress_label.setText("Termine")
            self.verifier_coherence(stock, total)

        for w in self.workers:
            w.wait(500)

        self.update_buttons()

    def verifier_coherence(self, stock, total):
        """Compare le nombre d'emprunts acceptes au nombre d'exemplaires."""

        final = stock.get(self.titre_sim, (None, None))[0]

        if final is not None:
            self.stat_stock.value_label.setText(
                f"{final} / {self.stock_total}"
            )

        self.add_log(
            f"Termine en {total:.2f} s : {self.accepted} emprunt(s) "
            f"accepte(s), {self.refused} refuse(s), {self.errors} erreur(s)."
        )

        if self.errors:
            self.set_verdict("⚠  Erreurs reseau : resultat non fiable", False)
            return

        attendu = min(self.stock_initial, self.total_clients)
        coherent = (
            self.accepted == attendu
            and final == self.stock_initial - self.accepted
        )

        if coherent:
            self.set_verdict(
                f"✔  Coherent : {self.accepted} emprunt(s) pour "
                f"{self.stock_initial} exemplaire(s)", True
            )
            self.add_log("Verdict : coherent, aucun exemplaire en trop.")
        else:
            self.set_verdict(
                f"✖  Incoherence : {self.accepted} emprunts acceptes "
                f"pour {self.stock_initial} exemplaire(s) !", False
            )
            self.add_log(
                "Verdict : INCOHERENCE - race condition detectee "
                "(plusieurs threads ont lu le meme stock)."
            )

    # ======================================
    # FERMETURE
    # ======================================

    def closeEvent(self, event):

        if self.pending > 0:
            QMessageBox.warning(
                self,
                "Operation en cours",
                "Attendez la fin de la simulation avant de fermer."
            )
            event.ignore()
            return

        self.timer.stop()

        if self.server_process:
            self.stop_server()

        event.accept()


# ==========================================
# EXECUTION
# ==========================================

if __name__ == "__main__":

    app = QApplication(sys.argv)
    app.setStyle("Fusion")

    window = BookNetDashboard()
    window.show()

    sys.exit(app.exec())
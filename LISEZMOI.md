# Greffier

Enregistre ou importe une réunion, la transcrit, distingue les voix et rédige le compte rendu.

- **Ouvrir** : icône Greffier sur le Bureau ou dans le menu Démarrer. **Quitter** : fermez la fenêtre. Un traitement en cours se termine avant l'arrêt.
- **Micro** : il se choisit et s'essaie sur l'écran « Nouvelle réunion ». Le choix est gardé pour la fois suivante.
- **Données** : `%LOCALAPPDATA%\Greffier\donnees` (audio, textes, voix mémorisées, réglages). Les clés API y sont en clair. Copiez ce dossier pour une sauvegarde.
- **En cas de problème** : `%LOCALAPPDATA%\Greffier\journal.txt`.
- **Désinstaller** : Paramètres de Windows, Applications. Ollama, installé à part pour la rédaction locale, se désinstalle au même endroit.

Une empreinte vocale n'est enregistrée que si « Mémoriser cette voix » est coché.

Composants : Python, sherpa-onnx (Apache 2.0), Parakeet TDT 0.6B v3 de NVIDIA (CC BY 4.0), pyannote segmentation 3.0 (MIT), CAM++ et ResNet34 de WeSpeaker, Cohere Transcribe (Apache 2.0, facultatif), FFmpeg via PyAV, Ollama (MIT), Gemma 4 de Google (Apache 2.0).

Réglages de séparation des voix et de transcription mesurés sur 3 réunions du corpus SUMM-RE (LINAGORA et Aix-Marseille Université, CC BY-SA 4.0).

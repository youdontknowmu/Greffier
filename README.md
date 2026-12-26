# Greffier

Application Windows qui enregistre ou importe une réunion, la transcrit, distingue et reconnaît les voix, puis rédige le compte rendu : sujets, décisions, actions, échéances, adhésions et rejets. Chaque point renvoie au passage audio qui le prouve.

La transcription et la reconnaissance des voix se font sur le PC. La rédaction aussi, avec Ollama, ou par l'API de Claude ou de Mistral si on le choisit.

## Installer

Téléchargez `Greffier-Installation.exe` dans la [dernière version](https://github.com/youdontknowmu/Greffier/releases/latest). Windows 10 ou 11, 64 bits, sans droits d'administrateur. L'installateur n'est pas signé : Windows peut demander « Informations complémentaires », puis « Exécuter quand même ».

Au premier démarrage, Greffier télécharge la transcription (0,5 Go) et demande où rédiger les comptes rendus. Sans internet, voyez « Installer sans internet » dans l'application.

## Qualité mesurée

Sur 3 réunions spontanées de 20 à 26 minutes, 3 ou 4 personnes, du corpus [SUMM-RE](https://huggingface.co/datasets/linagora/SUMM-RE). « Table » simule un micro unique dans une pièce.

| Cas | Voix trouvées | Paroles bien attribuées | Erreurs de transcription |
|---|---|---|---|
| Un micro par personne | 4 sur 4, 4 sur 4, 3 sur 3 | 95 à 99 % | 27 à 34 % |
| Micro de table | 5 pour 4, 3 pour 4, 3 sur 3 | 73 à 98 % | 40 à 47 % |

Erreurs mesurées sur 2 des 3 réunions, hors « euh » et « hum » : les annotations de la troisième sont inutilisables. Les seuils ont été réglés sur ces mêmes réunions, d'autres enregistrements peuvent donner moins bien.

## Vie privée

Prévenez les participants que vous enregistrez. Une empreinte vocale est une donnée biométrique : Greffier n'en garde une que si « Mémoriser cette voix » est coché, avec l'accord de la personne. **Ne déposez aucun enregistrement ni aucune transcription dans ce dépôt, il est public.**

## Construire

`./construire.sh` sous Linux (demande `makensis`). Le code est dans `app/`, le lanceur dans `Greffier.pyw`.

À chaque envoi sur `main`, GitHub construit l'installateur et l'essaie sur un vrai Windows. Pour publier une version : ouvrir une PR qui change `version.json` et ajoute les notes dans `releases/vX.Y.Z.md`. Sa fusion crée le tag et la version, une fois l'essai Windows réussi.

## Composants

[sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) (Apache 2.0), [Parakeet TDT 0.6B v3](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3) de NVIDIA (CC BY 4.0, converti en ONNX int8 par sherpa-onnx), [Cohere Transcribe](https://huggingface.co/CohereLabs/cohere-transcribe-03-2026) (Apache 2.0, facultatif), pyannote segmentation 3.0 (MIT), CAM++ et ResNet34 de WeSpeaker, FFmpeg via PyAV, Ollama (MIT).

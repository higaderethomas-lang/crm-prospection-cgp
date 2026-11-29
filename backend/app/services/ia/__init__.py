"""La porte unique des appels à un modèle d'IA, FACULTATIVE (clé `MISTRAL_API_KEY`).

Tout envoi part d'un seul point, `mistral_ocr.ClientMistral._envoyer` (Mistral
seul fournisseur ; `fabrique.client_modele` y passe). Là, et nulle part ailleurs, se posent :

- le plafond du jour (`plafond`) : au-delà, un appel automatique ne part plus ;
  un geste d'un utilisateur passe et le dit au journal ;
- le journal du coût (`journal`) : une ligne par appel payé, son appelant
  `fichier:fonction`, des compteurs, jamais un contenu ;
- la mémoire des lectures (`memoire`) : relire le même document ne repaie pas.

POURQUOI. Un traitement rejoué en boucle peut faire des milliers d'appels en un
jour et vider le compte du fournisseur. Des seuils qui préviennent n'arrêtent
pas une boucle : seule une coupe au point d'envoi le fait.
"""
